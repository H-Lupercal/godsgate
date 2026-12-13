from __future__ import annotations

import json

from .artifacts import ArtifactStore
from .jobs import MemoryJobStore


class WorkerRuntimeError(RuntimeError):
    """A hosted worker could not safely finalize its durable job."""


def complete_worker_job(
    *,
    job_id: str,
    operation: str,
    output: dict[str, object],
    jobs: MemoryJobStore,
    artifacts: ArtifactStore,
    max_output_bytes: int,
) -> dict[str, object]:
    job = jobs.get(job_id)
    if job.operation != operation or job.state.value != "running":
        raise WorkerRuntimeError("Worker job identity or lifecycle state did not match.")
    try:
        encoded = json.dumps(
            output,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        jobs.mark_failed(job_id, error_code="output_invalid")
        raise WorkerRuntimeError("Worker output was not finite JSON.") from exc
    if len(encoded) > max_output_bytes:
        jobs.mark_failed(job_id, error_code="output_size_exceeded")
        raise WorkerRuntimeError("Worker output exceeded its size ceiling.")
    artifact = artifacts.put(
        job_id=job_id,
        name="result.json",
        content=encoded,
        media_type="application/json",
        max_bytes=max_output_bytes,
    )
    completed = jobs.mark_succeeded(
        job_id,
        result_ref=artifact.ref,
        artifacts=(artifact.manifest,),
    )
    if completed.result_ref != artifact.ref:
        artifacts.delete(artifact.ref)
        raise WorkerRuntimeError("Another terminal result won the job completion race.")
    return output
