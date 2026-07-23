from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock

import pytest

from services.model_gateway.artifacts import ArtifactError, MemoryArtifactStore
from services.model_gateway.artifacts import VolumeArtifactStore
from services.model_gateway.jobs import (
    JobConflictError,
    JobError,
    JobState,
    MemoryJobStore,
)
from services.model_gateway.modal_app import ProviderMapping


class FakeProviderDict:
    def __init__(self) -> None:
        self.values: dict[str, dict[str, object]] = {}
        self.lock = Lock()

    def __getitem__(self, key: str) -> dict[str, object]:
        return dict(self.values[key])

    def __setitem__(self, key: str, value: dict[str, object]) -> None:
        self.values[key] = dict(value)

    def __delitem__(self, key: str) -> None:
        del self.values[key]

    def get(self, key: str, default=None):
        value = self.values.get(key)
        return dict(value) if value is not None else default

    def keys(self):
        return list(self.values)

    def put(self, key: str, value: dict[str, object], *, skip_if_exists: bool) -> bool:
        with self.lock:
            if skip_if_exists and key in self.values:
                return False
            self.values[key] = dict(value)
            return True


def test_job_store_survives_service_reconstruction_and_is_idempotent() -> None:
    backing: dict[str, dict[str, object]] = {}
    first = MemoryJobStore(backing=backing, clock=lambda: 100.0)

    created, is_new = first.create(
        request_id="req-1",
        operation="clean",
        model_version="1",
        contract_version="v1",
        input_sha256="a" * 64,
        timeout_seconds=60,
        retention_seconds=600,
    )
    second = MemoryJobStore(backing=backing, clock=lambda: 101.0)
    replayed, replay_is_new = second.create(
        request_id="req-1",
        operation="clean",
        model_version="1",
        contract_version="v1",
        input_sha256="a" * 64,
        timeout_seconds=60,
        retention_seconds=600,
    )

    assert is_new is True
    assert replay_is_new is False
    assert replayed.job_id == created.job_id
    assert second.get(created.job_id).state is JobState.QUEUED

    with pytest.raises(JobConflictError):
        second.create(
            request_id="req-1",
            operation="deepfri",
            model_version="1",
            contract_version="v1",
            input_sha256="b" * 64,
            timeout_seconds=60,
            retention_seconds=600,
        )


def test_job_lifecycle_timeout_failure_success_and_expiration() -> None:
    now = [100.0]
    store = MemoryJobStore(clock=lambda: now[0])
    job, _ = store.create(
        request_id="req-2",
        operation="clean",
        model_version="1",
        contract_version="v1",
        input_sha256="c" * 64,
        timeout_seconds=10,
        retention_seconds=20,
    )

    assert store.mark_running(job.job_id, external_ref="call-1").state is JobState.RUNNING
    now[0] = 111.0
    assert store.expire_timeouts() == 1
    assert store.get(job.job_id).state is JobState.FAILED
    assert store.get(job.job_id).error_code == "worker_timeout"

    successful, _ = store.create(
        request_id="req-3",
        operation="clean",
        model_version="1",
        contract_version="v1",
        input_sha256="d" * 64,
        timeout_seconds=10,
        retention_seconds=20,
    )
    store.mark_running(successful.job_id)
    store.mark_succeeded(
        successful.job_id,
        result_ref="jobs/result.json",
        artifacts=({"sha256": "e" * 64},),
    )
    assert store.get(successful.job_id).state is JobState.SUCCEEDED

    deleted: list[str] = []
    now[0] = 132.0
    assert store.delete_expired(delete_artifact=deleted.append) == 2
    assert deleted == ["jobs/result.json"]
    assert store.get(successful.job_id).state is JobState.EXPIRED


def test_artifacts_are_bounded_and_verified_on_read() -> None:
    backing: dict[str, bytes] = {}
    store = MemoryArtifactStore(backing=backing)
    content = b'{"predictions":[]}'

    artifact = store.put(
        job_id="job-1",
        name="result.json",
        content=content,
        media_type="application/json",
        max_bytes=100,
    )

    assert artifact.manifest["sha256"] == hashlib.sha256(content).hexdigest()
    assert store.read(artifact.ref, expected_sha256=artifact.manifest["sha256"]) == content
    with pytest.raises(ArtifactError, match="size ceiling"):
        store.put(
            job_id="job-1",
            name="large.bin",
            content=b"x" * 101,
            media_type="application/octet-stream",
            max_bytes=100,
        )

    backing[artifact.ref] = b"tampered"
    with pytest.raises(ArtifactError, match="digest"):
        store.read(artifact.ref, expected_sha256=artifact.manifest["sha256"])


def test_provider_copy_on_read_idempotency_is_atomic_and_restart_safe() -> None:
    remote = FakeProviderDict()

    def submit_once() -> tuple[str, bool]:
        store = MemoryJobStore(backing=ProviderMapping(remote))
        record, is_new = store.create(
            request_id="provider-req",
            operation="clean",
            model_version="1",
            contract_version="v1",
            input_sha256="f" * 64,
            timeout_seconds=60,
            retention_seconds=600,
        )
        return record.job_id, is_new

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _index: submit_once(), range(2)))

    assert results[0][0] == results[1][0]
    assert sorted(is_new for _, is_new in results) == [False, True]
    assert "request:provider-req" in remote.values


def test_job_metadata_has_a_serialized_size_ceiling() -> None:
    store = MemoryJobStore()
    job, _ = store.create(
        request_id="bounded",
        operation="clean",
        model_version="1",
        contract_version="v1",
        input_sha256="a" * 64,
        timeout_seconds=60,
        retention_seconds=600,
    )
    store.mark_running(job.job_id)

    with pytest.raises(JobError, match="metadata exceeds"):
        store.mark_succeeded(
            job.job_id,
            result_ref="jobs/result.json",
            artifacts=({"sha256": "a" * 64, "extra": "x" * 20_000},),
        )


def test_terminal_transition_claim_is_atomic_across_provider_instances() -> None:
    remote = FakeProviderDict()
    first = MemoryJobStore(backing=ProviderMapping(remote))
    job, _ = first.create(
        request_id="terminal-race",
        operation="clean",
        model_version="1",
        contract_version="v1",
        input_sha256="b" * 64,
        timeout_seconds=60,
        retention_seconds=600,
    )
    first.mark_running(job.job_id)

    def succeed():
        store = MemoryJobStore(backing=ProviderMapping(remote))
        try:
            return store.mark_succeeded(
                job.job_id,
                result_ref="jobs/result.json",
                artifacts=({"sha256": "c" * 64},),
            ).state
        except JobError:
            return store.get(job.job_id).state

    def fail():
        store = MemoryJobStore(backing=ProviderMapping(remote))
        return store.mark_failed(job.job_id, error_code="worker_timeout").state

    with ThreadPoolExecutor(max_workers=2) as pool:
        states = [pool.submit(succeed), pool.submit(fail)]
        observed = [future.result() for future in states]

    terminal = MemoryJobStore(backing=ProviderMapping(remote)).get(job.job_id)
    assert terminal.state in {JobState.SUCCEEDED, JobState.FAILED}
    assert all(state is terminal.state for state in observed)


def test_volume_delete_reloads_before_clearing_stale_artifact(tmp_path: Path) -> None:
    ref = "jobs/job-1/result.json"
    remote = {ref: b"sensitive-result"}
    events: list[str] = []
    target = tmp_path / ref

    def reload() -> None:
        events.append("reload")
        if ref in remote:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(remote[ref])

    def commit() -> None:
        events.append("commit")
        if not target.exists():
            remote.pop(ref, None)

    store = VolumeArtifactStore(tmp_path, commit=commit, reload=reload)
    store.delete(ref)

    assert remote == {}
    assert not target.exists()
    assert events[:2] == ["reload", "commit"]


def test_expiration_retains_request_claim_and_prevents_duplicate_reexecution() -> None:
    now = [100.0]
    backing: dict[str, dict[str, object]] = {}
    store = MemoryJobStore(backing=backing, clock=lambda: now[0])
    job, _ = store.create(
        request_id="expired-idempotency",
        operation="clean",
        model_version="1",
        contract_version="v1",
        input_sha256="d" * 64,
        timeout_seconds=60,
        retention_seconds=10,
    )
    store.mark_running(job.job_id)
    store.mark_failed(job.job_id, error_code="worker_failed")
    now[0] = 111.0
    assert store.delete_expired(delete_artifact=lambda _ref: None) == 1

    replay, is_new = MemoryJobStore(backing=backing, clock=lambda: now[0]).create(
        request_id="expired-idempotency",
        operation="clean",
        model_version="1",
        contract_version="v1",
        input_sha256="d" * 64,
        timeout_seconds=60,
        retention_seconds=10,
    )

    assert is_new is False
    assert replay.job_id == job.job_id
    assert replay.state is JobState.EXPIRED
