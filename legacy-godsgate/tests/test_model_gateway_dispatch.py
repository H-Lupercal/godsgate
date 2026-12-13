from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest

from services.model_gateway.artifacts import MemoryArtifactStore
from services.model_gateway.contracts import GatewayContractError, GatewayService
from services.model_gateway.dispatch import DispatchError, HostedDispatchService
from services.model_gateway.jobs import JobState, MemoryJobStore
from services.model_gateway.worker_catalog import (
    DeploymentManifest,
    SmokeReceipt,
    WorkerCatalog,
    WorkerDefinition,
)


def _definition() -> WorkerDefinition:
    return WorkerDefinition(
        operation="clean",
        contract_version="v1",
        deployment_name="godsgate-clean-v1",
        image_digest="sha256:image",
        model_digest="sha256:model",
        model_version="1",
        code_digest="sha256:code",
        timeout_seconds=60,
        max_input_bytes=128,
        max_output_bytes=256,
        requires_gpu=False,
        license_gate="clean-license-v1",
    )


def _ready_catalog() -> WorkerCatalog:
    definition = _definition()
    receipt = SmokeReceipt(
        operation="clean",
        contract_version="v1",
        image_digest=definition.image_digest,
        model_digest="sha256:model",
        passed=True,
        completed_at="2026-07-22T00:00:00Z",
    )
    manifest = DeploymentManifest(
        operation="clean",
        contract_version="v1",
        deployment_name=definition.deployment_name,
        image_digest=definition.image_digest,
        model_digest="sha256:model",
        model_version="1",
        code_digest="sha256:code",
        accepted_gates=("clean-license-v1",),
        smoke_receipt=receipt,
    )
    return WorkerCatalog([definition], manifests={"clean": manifest})


def test_catalog_readiness_requires_exact_manifest_and_smoke_match() -> None:
    definition = _definition()
    catalog = WorkerCatalog([definition])

    assert catalog.ready_operations() == set()
    assert catalog.blocker("clean") == "managed_endpoint_missing"
    assert _ready_catalog().ready_operations() == {"clean"}


@pytest.mark.parametrize(
    ("field", "wrong_value"),
    [
        ("contract_version", "v2"),
        ("deployment_name", "wrong-worker"),
        ("image_digest", "sha256:wrong-image"),
        ("model_digest", "sha256:wrong-model"),
        ("model_version", "999"),
        ("code_digest", "sha256:wrong-code"),
    ],
)
def test_catalog_rejects_each_manifest_mismatch(field: str, wrong_value: str) -> None:
    ready = _ready_catalog()
    definition = ready.definition("clean")
    manifest = ready.manifest("clean")
    assert manifest is not None
    mismatched = replace(manifest, **{field: wrong_value})

    catalog = WorkerCatalog([definition], manifests={"clean": mismatched})

    assert catalog.ready_operations() == set()


def test_dispatch_is_async_idempotent_and_keeps_payload_out_of_metadata() -> None:
    calls: list[dict[str, object]] = []
    jobs = MemoryJobStore()
    artifacts = MemoryArtifactStore()
    service = HostedDispatchService(
        catalog=_ready_catalog(),
        jobs=jobs,
        artifacts=artifacts,
        spawn=lambda **kwargs: calls.append(kwargs) or "call-1",
    )
    payload = {"sequence": "MKTAYIAK"}

    first = service.submit("clean", "req-1", payload)
    replay = service.submit("clean", "req-1", payload)

    assert first.job_id == replay.job_id
    assert len(calls) == 1
    assert jobs.get(first.job_id).state is JobState.RUNNING
    assert "MKTAYIAK" not in json.dumps(jobs.get(first.job_id).to_dict())

    service.complete(first.job_id, {"predictions": []})
    completed = jobs.get(first.job_id)
    assert completed.state is JobState.SUCCEEDED
    assert service.result(first.job_id)["output"] == {"predictions": []}


def test_dispatch_enforces_exact_worker_limits_and_failure_state() -> None:
    jobs = MemoryJobStore()
    service = HostedDispatchService(
        catalog=_ready_catalog(),
        jobs=jobs,
        artifacts=MemoryArtifactStore(),
        spawn=lambda **_kwargs: "call-1",
    )

    with pytest.raises(DispatchError, match="input size"):
        service.submit("clean", "large", {"sequence": "A" * 200})

    job = service.submit("clean", "req-fail", {"sequence": "MKT"})
    service.fail(job.job_id, error_code="worker_failed")
    assert jobs.get(job.job_id).state is JobState.FAILED

    other = service.submit("clean", "req-output", {"sequence": "MKT"})
    with pytest.raises(DispatchError, match="output size"):
        service.complete(other.job_id, {"value": "x" * 300})
    assert jobs.get(other.job_id).state is JobState.FAILED


def test_gateway_polling_survives_instance_restart_with_shared_stores() -> None:
    job_backing: dict[str, dict[str, object]] = {}
    artifact_backing: dict[str, bytes] = {}
    first_dispatcher = HostedDispatchService(
        catalog=_ready_catalog(),
        jobs=MemoryJobStore(backing=job_backing),
        artifacts=MemoryArtifactStore(backing=artifact_backing),
        spawn=lambda **_kwargs: "call-1",
    )
    first_gateway = GatewayService(
        operations={"clean": "1"},
        dispatch_service=first_dispatcher,
    )

    submitted = first_gateway.submit(
        {"operation": "clean", "request_id": "restart-1", "payload": {"sequence": "MKT"}}
    )

    second_dispatcher = HostedDispatchService(
        catalog=_ready_catalog(),
        jobs=MemoryJobStore(backing=job_backing),
        artifacts=MemoryArtifactStore(backing=artifact_backing),
        spawn=lambda **_kwargs: "call-2",
    )
    restarted_gateway = GatewayService(
        operations={"clean": "1"},
        dispatch_service=second_dispatcher,
    )
    assert restarted_gateway.status(str(submitted["job_id"]))["state"] == "running"

    second_dispatcher.complete(str(submitted["job_id"]), {"predictions": []})
    result = restarted_gateway.result(str(submitted["job_id"]))

    assert result["model_version"] == "1"
    assert result["output"] == {"predictions": []}

    result_ref = str(second_dispatcher.jobs.get(str(submitted["job_id"])).result_ref)
    artifact_backing[result_ref] = b"tampered"
    with pytest.raises(GatewayContractError, match="digest"):
        restarted_gateway.result(str(submitted["job_id"]))


def test_maintenance_cancels_timed_out_calls_and_deletes_expired_artifacts() -> None:
    now = [100.0]
    jobs = MemoryJobStore(clock=lambda: now[0])
    artifact_backing: dict[str, bytes] = {}
    cancelled: list[str] = []
    service = HostedDispatchService(
        catalog=_ready_catalog(),
        jobs=jobs,
        artifacts=MemoryArtifactStore(backing=artifact_backing),
        spawn=lambda **_kwargs: "call-timeout",
        cancel=cancelled.append,
        retention_seconds=20,
    )
    timed_out = service.submit("clean", "timeout", {"sequence": "MKT"})
    now[0] = 111.0
    completed = service.submit("clean", "complete", {"sequence": "MKT"})
    service.complete(completed.job_id, {"predictions": []})
    result_ref = jobs.get(completed.job_id).result_ref

    now[0] = 161.0
    summary = service.maintain()

    assert summary == {"timed_out": 1, "expired": 1}
    assert cancelled == ["call-timeout"]
    assert jobs.get(timed_out.job_id).state is JobState.FAILED
    assert jobs.get(completed.job_id).state is JobState.EXPIRED
    assert result_ref not in artifact_backing

    now[0] = 182.0
    assert service.maintain()["expired"] == 1
    assert jobs.get(timed_out.job_id).state is JobState.EXPIRED


def test_gateway_rejects_advertised_version_different_from_ready_worker() -> None:
    catalog = _ready_catalog()
    definition = replace(catalog.definition("clean"), model_version="2")
    manifest = catalog.manifest("clean")
    assert manifest is not None
    mismatched_catalog = WorkerCatalog(
        [definition],
        manifests={"clean": replace(manifest, model_version="2")},
    )
    dispatcher = HostedDispatchService(
        catalog=mismatched_catalog,
        jobs=MemoryJobStore(),
        artifacts=MemoryArtifactStore(),
        spawn=lambda **_kwargs: "call",
    )

    with pytest.raises(ValueError, match="advertised model version"):
        GatewayService(operations={"clean": "1"}, dispatch_service=dispatcher)


def test_fast_worker_completion_does_not_turn_success_into_spawn_failure() -> None:
    holder: dict[str, HostedDispatchService] = {}

    def spawn(**kwargs) -> str:
        holder["service"].complete(str(kwargs["job_id"]), {"predictions": []})
        return "fast-call"

    service = HostedDispatchService(
        catalog=_ready_catalog(),
        jobs=MemoryJobStore(),
        artifacts=MemoryArtifactStore(),
        spawn=spawn,
    )
    holder["service"] = service

    job = service.submit("clean", "fast", {"sequence": "MKT"})

    assert job.state is JobState.SUCCEEDED


def test_concurrent_completions_keep_only_winning_content_addressed_artifact() -> None:
    artifact_backing: dict[str, bytes] = {}
    service = HostedDispatchService(
        catalog=_ready_catalog(),
        jobs=MemoryJobStore(),
        artifacts=MemoryArtifactStore(backing=artifact_backing),
        spawn=lambda **_kwargs: "call",
    )
    job = service.submit("clean", "double-complete", {"sequence": "MKT"})

    with ThreadPoolExecutor(max_workers=2) as pool:
        completed = list(
            pool.map(
                lambda score: service.complete(
                    job.job_id,
                    {"predictions": [{"score": score}]},
                ),
                (0.1, 0.9),
            )
        )

    terminal = service.jobs.get(job.job_id)
    assert all(item.job_id == terminal.job_id for item in completed)
    assert len(artifact_backing) == 1
    assert service.result(job.job_id)["output"] in (
        {"predictions": [{"score": 0.1}]},
        {"predictions": [{"score": 0.9}]},
    )


def test_running_job_is_not_expired_while_completion_can_still_arrive() -> None:
    now = [100.0]
    jobs = MemoryJobStore(clock=lambda: now[0])
    service = HostedDispatchService(
        catalog=_ready_catalog(),
        jobs=jobs,
        artifacts=MemoryArtifactStore(),
        spawn=lambda **_kwargs: "call",
        retention_seconds=20,
    )
    job = service.submit("clean", "long-running", {"sequence": "MKT"})

    now[0] = 121.0
    assert jobs.delete_expired(delete_artifact=service.artifacts.delete) == 0
    assert jobs.get(job.job_id).state is JobState.RUNNING
    service.complete(job.job_id, {"predictions": []})
    assert jobs.get(job.job_id).expires_at == 141.0
