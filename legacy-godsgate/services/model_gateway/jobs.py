from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
import json
import re
from threading import RLock
import time
from typing import Callable, MutableMapping
from uuid import uuid4


class JobError(ValueError):
    """A hosted job operation violates its lifecycle contract."""


class JobConflictError(JobError):
    """A request identifier was reused for a different immutable request."""


class JobState(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    EXPIRED = "expired"


MAX_JOB_METADATA_BYTES = 16 * 1024


@dataclass(frozen=True)
class JobRecord:
    job_id: str
    request_id: str
    operation: str
    model_version: str
    contract_version: str
    input_sha256: str
    state: JobState
    created_at: float
    updated_at: float
    timeout_at: float
    expires_at: float
    retention_seconds: int
    external_ref: str = ""
    result_ref: str = ""
    artifacts: tuple[dict[str, object], ...] = field(default_factory=tuple)
    error_code: str | None = None

    def to_dict(self) -> dict[str, object]:
        payload = asdict(self)
        payload["state"] = self.state.value
        payload["artifacts"] = [dict(item) for item in self.artifacts]
        return payload


class MemoryJobStore:
    """Provider-neutral durable metadata store with restart-safe fake backing."""

    _REQUEST_PREFIX = "request:"
    _TERMINAL_PREFIX = "terminal:"

    def __init__(
        self,
        *,
        backing: MutableMapping[str, dict[str, object]] | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._backing = backing if backing is not None else {}
        self._clock = clock
        self._lock = RLock()

    def create(
        self,
        *,
        request_id: str,
        operation: str,
        model_version: str,
        contract_version: str,
        input_sha256: str,
        timeout_seconds: int,
        retention_seconds: int,
    ) -> tuple[JobRecord, bool]:
        request_key = _bounded_identifier(request_id, field="request_id")
        fingerprint = "|".join(
            (str(operation), str(model_version), str(contract_version), str(input_sha256))
        )
        index_key = self._REQUEST_PREFIX + request_key
        existing = self._backing.get(index_key)
        if isinstance(existing, dict):
            if existing.get("fingerprint") != fingerprint:
                raise JobConflictError(
                    f"request_id '{request_key}' was reused for a different request."
                )
            return self.get(str(existing["job_id"])), False

        now = float(self._clock())
        record = JobRecord(
            job_id=str(uuid4()),
            request_id=request_key,
            operation=str(operation),
            model_version=str(model_version),
            contract_version=str(contract_version),
            input_sha256=str(input_sha256),
            state=JobState.QUEUED,
            created_at=now,
            updated_at=now,
            timeout_at=now + max(int(timeout_seconds), 1),
            expires_at=now + max(int(retention_seconds), 1),
            retention_seconds=max(int(retention_seconds), 1),
        )
        self._write(record)
        claim = {"job_id": record.job_id, "fingerprint": fingerprint}
        if not self._put_if_absent(index_key, claim):
            self._backing.pop(record.job_id, None)
            winner = self._backing.get(index_key)
            if not isinstance(winner, dict):
                raise JobError("Durable request claim disappeared during submission.")
            if winner.get("fingerprint") != fingerprint:
                raise JobConflictError(
                    f"request_id '{request_key}' was reused for a different request."
                )
            return self.get(str(winner["job_id"])), False
        return record, True

    def get(self, job_id: str) -> JobRecord:
        terminal = self._backing.get(self._TERMINAL_PREFIX + str(job_id))
        if isinstance(terminal, dict):
            return _record_from_dict(terminal)
        raw = self._backing.get(str(job_id))
        if not isinstance(raw, dict):
            raise JobError(f"Unknown job '{job_id}'.")
        return _record_from_dict(raw)

    def mark_running(self, job_id: str, *, external_ref: str = "") -> JobRecord:
        job = self.get(job_id)
        self._require_state(job, {JobState.QUEUED})
        return self._replace(
            job,
            state=JobState.RUNNING,
            external_ref=str(external_ref or ""),
        )

    def mark_succeeded(
        self,
        job_id: str,
        *,
        result_ref: str,
        artifacts: tuple[dict[str, object], ...],
    ) -> JobRecord:
        job = self.get(job_id)
        self._require_state(job, {JobState.RUNNING})
        completed = self._updated(
            job,
            state=JobState.SUCCEEDED,
            result_ref=str(result_ref),
            artifacts=tuple(dict(item) for item in artifacts),
            error_code=None,
            expires_at=float(self._clock()) + job.retention_seconds,
        )
        return self._claim_terminal(completed)

    def set_external_ref(self, job_id: str, external_ref: str) -> JobRecord:
        job = self.get(job_id)
        self._require_state(job, {JobState.RUNNING})
        return self._replace(job, external_ref=str(external_ref or ""))

    def mark_failed(self, job_id: str, *, error_code: str) -> JobRecord:
        job = self.get(job_id)
        if job.state in {JobState.SUCCEEDED, JobState.FAILED, JobState.EXPIRED}:
            return job
        self._require_state(job, {JobState.QUEUED, JobState.RUNNING})
        failed = self._updated(
            job,
            state=JobState.FAILED,
            error_code=str(error_code or "worker_failed")[:128],
            expires_at=float(self._clock()) + job.retention_seconds,
        )
        return self._claim_terminal(failed)

    def expire_timeouts(
        self,
        *,
        cancel_external: Callable[[str], None] | None = None,
    ) -> int:
        now = float(self._clock())
        changed = 0
        for job in self._records():
            if job.state in {JobState.QUEUED, JobState.RUNNING} and now > job.timeout_at:
                terminal = self.mark_failed(job.job_id, error_code="worker_timeout")
                if terminal.error_code != "worker_timeout":
                    continue
                if terminal.external_ref and cancel_external is not None:
                    try:
                        cancel_external(terminal.external_ref)
                    except Exception:
                        pass
                changed += 1
        return changed

    def delete_expired(self, *, delete_artifact: Callable[[str], None]) -> int:
        now = float(self._clock())
        changed = 0
        for job in self._records():
            if job.state not in {JobState.SUCCEEDED, JobState.FAILED}:
                continue
            if now <= job.expires_at:
                continue
            if job.result_ref:
                delete_artifact(job.result_ref)
            expired = self._updated(
                job,
                state=JobState.EXPIRED,
                result_ref="",
                artifacts=(),
            )
            self._backing[self._TERMINAL_PREFIX + job.job_id] = expired.to_dict()
            changed += 1
        return changed

    def _records(self) -> list[JobRecord]:
        return [
            self.get(key)
            for key, value in list(self._backing.items())
            if not key.startswith(
                (self._REQUEST_PREFIX, self._TERMINAL_PREFIX)
            )
            and isinstance(value, dict)
        ]

    def _replace(self, job: JobRecord, **changes: object) -> JobRecord:
        record = self._updated(job, **changes)
        self._write(record)
        return record

    def _updated(self, job: JobRecord, **changes: object) -> JobRecord:
        payload = job.to_dict()
        payload.update(changes)
        payload["updated_at"] = float(self._clock())
        return _record_from_dict(payload)

    def _claim_terminal(self, record: JobRecord) -> JobRecord:
        self._validate_metadata(record)
        key = self._TERMINAL_PREFIX + record.job_id
        if self._put_if_absent(key, record.to_dict()):
            self._backing[record.job_id] = record.to_dict()
            return record
        return self.get(record.job_id)

    def _write(self, job: JobRecord) -> None:
        self._validate_metadata(job)
        self._backing[job.job_id] = job.to_dict()

    @staticmethod
    def _validate_metadata(job: JobRecord) -> None:
        payload = job.to_dict()
        encoded = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
        if len(encoded) > MAX_JOB_METADATA_BYTES:
            raise JobError(
                f"Job metadata exceeds the {MAX_JOB_METADATA_BYTES}-byte size ceiling."
            )

    def _put_if_absent(self, key: str, value: dict[str, object]) -> bool:
        provider_method = getattr(self._backing, "put_if_absent", None)
        if callable(provider_method):
            return bool(provider_method(key, value))
        with self._lock:
            if key in self._backing:
                return False
            self._backing[key] = dict(value)
            return True

    @staticmethod
    def _require_state(job: JobRecord, allowed: set[JobState]) -> None:
        if job.state not in allowed:
            raise JobError(
                f"Job '{job.job_id}' cannot transition from state '{job.state.value}'."
            )


def _record_from_dict(value: dict[str, object]) -> JobRecord:
    state_value = value["state"]
    return JobRecord(
        job_id=str(value["job_id"]),
        request_id=str(value["request_id"]),
        operation=str(value["operation"]),
        model_version=str(value["model_version"]),
        contract_version=str(value["contract_version"]),
        input_sha256=str(value["input_sha256"]),
        state=state_value if isinstance(state_value, JobState) else JobState(str(state_value)),
        created_at=float(value["created_at"]),
        updated_at=float(value["updated_at"]),
        timeout_at=float(value["timeout_at"]),
        expires_at=float(value["expires_at"]),
        retention_seconds=int(value["retention_seconds"]),
        external_ref=str(value.get("external_ref") or ""),
        result_ref=str(value.get("result_ref") or ""),
        artifacts=tuple(dict(item) for item in value.get("artifacts", ()) if isinstance(item, dict)),
        error_code=str(value["error_code"]) if value.get("error_code") else None,
    )


def _bounded_identifier(value: object, *, field: str) -> str:
    normalized = re.sub(
        r"[^A-Za-z0-9_.-]+",
        "-",
        str(value or "").strip(),
    ).strip("-")
    if not normalized:
        raise JobError(f"{field} is required.")
    return normalized[:128]
