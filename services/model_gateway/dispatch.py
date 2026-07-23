from __future__ import annotations

import hashlib
import json
from typing import Callable

from .artifacts import ArtifactError, ArtifactStore
from .jobs import JobRecord, MemoryJobStore
from .worker_catalog import WorkerCatalog


DEFAULT_RETENTION_SECONDS = 7 * 24 * 60 * 60


class DispatchError(ValueError):
    """A hosted operation cannot be accepted or completed safely."""

    def __init__(self, message: str, *, blocker: str = "provider_unavailable") -> None:
        super().__init__(message)
        self.blocker = blocker


Spawn = Callable[..., str]


class HostedDispatchService:
    """Durable job coordinator; model packages live only in spawned workers."""

    def __init__(
        self,
        *,
        catalog: WorkerCatalog,
        jobs: MemoryJobStore,
        artifacts: ArtifactStore,
        spawn: Spawn,
        cancel: Callable[[str], None] | None = None,
        retention_seconds: int = DEFAULT_RETENTION_SECONDS,
    ) -> None:
        self.catalog = catalog
        self.jobs = jobs
        self.artifacts = artifacts
        self._spawn = spawn
        self._cancel = cancel
        self._retention_seconds = int(retention_seconds)

    def submit(
        self,
        operation: str,
        request_id: str,
        payload: dict[str, object],
    ) -> JobRecord:
        operation_name = str(operation).strip().lower()
        if operation_name not in self.catalog.ready_operations():
            raise DispatchError(
                f"Hosted worker '{operation_name}' is not deployed and ready.",
                blocker="managed_endpoint_missing",
            )
        definition = self.catalog.definition(operation_name)
        encoded = _canonical_bytes(payload)
        if len(encoded) > definition.max_input_bytes:
            raise DispatchError(
                f"Hosted worker '{operation_name}' input size exceeds its ceiling.",
                blocker="output_invalid",
            )
        job, is_new = self.jobs.create(
            request_id=str(request_id),
            operation=operation_name,
            model_version=_model_version(self.catalog, operation_name),
            contract_version=definition.contract_version,
            input_sha256=hashlib.sha256(encoded).hexdigest(),
            timeout_seconds=definition.timeout_seconds,
            retention_seconds=self._retention_seconds,
        )
        if not is_new:
            return job
        self.jobs.mark_running(job.job_id)
        try:
            external_ref = self._spawn(
                job_id=job.job_id,
                deployment_name=definition.deployment_name,
                operation=operation_name,
                payload=dict(payload),
            )
            current = self.jobs.get(job.job_id)
            if current.state.value == "running":
                return self.jobs.set_external_ref(job.job_id, external_ref)
            return current
        except Exception as exc:
            current = self.jobs.get(job.job_id)
            if current.state.value in {"succeeded", "failed", "expired"}:
                return current
            self.jobs.mark_failed(job.job_id, error_code="worker_spawn_failed")
            raise DispatchError(
                f"Hosted worker '{operation_name}' could not be spawned."
            ) from exc

    def complete(self, job_id: str, output: dict[str, object]) -> JobRecord:
        job = self.jobs.get(job_id)
        definition = self.catalog.definition(job.operation)
        encoded = _canonical_bytes(output)
        if len(encoded) > definition.max_output_bytes:
            self.jobs.mark_failed(job.job_id, error_code="output_size_exceeded")
            raise DispatchError(
                f"Hosted worker '{job.operation}' output size exceeds its ceiling."
            )
        try:
            artifact = self.artifacts.put(
                job_id=job.job_id,
                name="result.json",
                content=encoded,
                media_type="application/json",
                max_bytes=definition.max_output_bytes,
            )
        except ArtifactError as exc:
            self.jobs.mark_failed(job.job_id, error_code="artifact_invalid")
            raise DispatchError(str(exc)) from exc
        try:
            completed = self.jobs.mark_succeeded(
                job.job_id,
                result_ref=artifact.ref,
                artifacts=(artifact.manifest,),
            )
        except Exception as exc:
            current = self.jobs.get(job.job_id)
            if current.result_ref != artifact.ref:
                self.artifacts.delete(artifact.ref)
            if current.state.value == "succeeded":
                return current
            raise DispatchError(
                f"Hosted worker '{job.operation}' completed after its job was terminal."
            ) from exc
        if completed.state.value != "succeeded" or completed.result_ref != artifact.ref:
            self.artifacts.delete(artifact.ref)
        if completed.state.value != "succeeded":
            raise DispatchError(
                f"Hosted worker '{job.operation}' completed after its job was terminal."
            )
        return completed

    def fail(self, job_id: str, *, error_code: str) -> JobRecord:
        return self.jobs.mark_failed(job_id, error_code=error_code)

    def result(self, job_id: str) -> dict[str, object]:
        job = self.jobs.get(job_id)
        if not job.result_ref or not job.artifacts:
            raise DispatchError(f"Job '{job_id}' has no completed result.")
        digest = str(job.artifacts[0].get("sha256") or "")
        encoded = self.artifacts.read(job.result_ref, expected_sha256=digest)
        output = json.loads(encoded.decode("utf-8"))
        if not isinstance(output, dict):
            raise DispatchError("Hosted result artifact was not a JSON object.")
        return {
            "job_id": job.job_id,
            "request_id": job.request_id,
            "operation": job.operation,
            "model_version": job.model_version,
            "contract_version": job.contract_version,
            "input_sha256": job.input_sha256,
            "output": output,
            "artifacts": [dict(item) for item in job.artifacts],
        }

    def maintain(self) -> dict[str, int]:
        timed_out = self.jobs.expire_timeouts(cancel_external=self._cancel)
        expired = self.jobs.delete_expired(delete_artifact=self.artifacts.delete)
        return {"timed_out": timed_out, "expired": expired}


def _canonical_bytes(value: object) -> bytes:
    try:
        return json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise DispatchError("Hosted worker payload must be finite JSON data.") from exc


def _model_version(catalog: WorkerCatalog, operation: str) -> str:
    manifest = catalog.manifest(operation)
    if manifest is None:
        raise DispatchError(f"Hosted worker '{operation}' has no deployment manifest.")
    return manifest.model_version
