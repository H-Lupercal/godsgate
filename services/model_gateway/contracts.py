from __future__ import annotations

import hashlib
import json
import re
from typing import Callable, Collection, Mapping

from .artifacts import ArtifactError, MemoryArtifactStore
from .dispatch import DispatchError, HostedDispatchService
from .jobs import JobError, MemoryJobStore
from .worker_catalog import (
    DeploymentManifest,
    SmokeReceipt,
    WorkerCatalog,
    WorkerDefinition,
)


CONTRACT_VERSION = "v1"
DEFAULT_MAX_REQUEST_BYTES = 1_048_576


class GatewayContractError(ValueError):
    """A request violates the public model-gateway contract."""

    def __init__(self, message: str, *, blocker: str = "response_schema_changed") -> None:
        super().__init__(message)
        self.blocker = blocker


Dispatch = Callable[[str, dict[str, object]], dict[str, object]]


class GatewayService:
    """Provider-neutral API core backed by durable jobs and artifact storage.

    Biological payloads pass directly to the hosted spawn adapter. Persistent
    status records contain only hashes, lifecycle state, and artifact references.
    The ``dispatch`` argument is a synchronous compatibility adapter for unit
    tests; production supplies an asynchronous ``dispatch_service``.
    """

    def __init__(
        self,
        *,
        operations: Mapping[str, str],
        dispatch: Dispatch | None = None,
        max_request_bytes: int = DEFAULT_MAX_REQUEST_BYTES,
        ready_operations: Collection[str] | None = None,
        dispatch_service: HostedDispatchService | None = None,
    ) -> None:
        self._operations = {str(key): str(value) for key, value in operations.items()}
        self._max_request_bytes = int(max_request_bytes)
        if dispatch_service is not None:
            self._dispatch_service = dispatch_service
            self._catalog = dispatch_service.catalog
        else:
            if dispatch is None:
                raise ValueError("dispatch or dispatch_service is required.")
            selected = (
                set(self._operations)
                if ready_operations is None
                else {str(item) for item in ready_operations if str(item) in self._operations}
            )
            catalog = _compatibility_catalog(
                self._operations,
                selected,
                max_request_bytes=self._max_request_bytes,
            )
            holder: dict[str, HostedDispatchService] = {}

            def spawn(**kwargs: object) -> str:
                operation = str(kwargs["operation"])
                payload = kwargs["payload"]
                if not isinstance(payload, dict):
                    raise GatewayContractError("payload must be a JSON object.")
                output = dispatch(operation, dict(payload))
                if not isinstance(output, dict):
                    raise GatewayContractError("Worker output must be a JSON object.")
                holder["service"].complete(str(kwargs["job_id"]), output)
                return "inline-test-adapter"

            self._dispatch_service = HostedDispatchService(
                catalog=catalog,
                jobs=MemoryJobStore(),
                artifacts=MemoryArtifactStore(),
                spawn=spawn,
            )
            holder["service"] = self._dispatch_service
            self._catalog = catalog
        self._validate_catalog_versions()

    def health(self) -> dict[str, object]:
        return {
            "status": "ready" if self._catalog.ready_operations() else "blocked",
            "contract_version": CONTRACT_VERSION,
        }

    def metadata(self) -> dict[str, object]:
        return {
            "contract_version": CONTRACT_VERSION,
            "inference_location": "hosted",
            "operations": dict(sorted(self._operations.items())),
            "operation_readiness": {
                operation: operation in self._catalog.ready_operations()
                for operation in sorted(self._operations)
            },
        }

    def submit(self, envelope: dict[str, object]) -> dict[str, object]:
        canonical = _canonical_bytes(envelope)
        if len(canonical) > self._max_request_bytes:
            raise GatewayContractError(
                f"Request exceeds the {self._max_request_bytes}-byte size ceiling."
            )
        operation = str(envelope.get("operation") or "").strip().lower()
        if operation not in self._operations:
            raise GatewayContractError(
                f"Operation '{operation}' is not registered.",
                blocker="unsupported_model_version",
            )
        payload = envelope.get("payload")
        if not isinstance(payload, dict):
            raise GatewayContractError("payload must be a JSON object.")
        request_id = _safe_id(envelope.get("request_id"), fallback=hashlib.sha256(canonical).hexdigest())
        try:
            job = self._dispatch_service.submit(operation, request_id, dict(payload))
        except (ArtifactError, DispatchError, JobError) as exc:
            raise GatewayContractError(
                str(exc),
                blocker=str(getattr(exc, "blocker", "response_schema_changed")),
            ) from exc
        return {
            "job_id": job.job_id,
            "request_id": request_id,
            "operation": operation,
            "state": job.state.value,
            "input_sha256": job.input_sha256,
        }

    def status(self, job_id: str) -> dict[str, object]:
        self._dispatch_service.maintain()
        try:
            job = self._dispatch_service.jobs.get(job_id)
        except JobError as exc:
            raise GatewayContractError(str(exc)) from exc
        return {
            "job_id": job.job_id,
            "request_id": job.request_id,
            "operation": job.operation,
            "model_version": job.model_version,
            "contract_version": job.contract_version,
            "input_sha256": job.input_sha256,
            "state": job.state.value,
            "error_code": job.error_code,
        }

    def result(self, job_id: str) -> dict[str, object]:
        self._dispatch_service.maintain()
        try:
            return self._dispatch_service.result(job_id)
        except (ArtifactError, DispatchError, JobError) as exc:
            raise GatewayContractError(
                str(exc),
                blocker=(
                    "output_invalid"
                    if isinstance(exc, ArtifactError)
                    else str(getattr(exc, "blocker", "response_schema_changed"))
                ),
            ) from exc

    def _validate_catalog_versions(self) -> None:
        for operation in self._catalog.ready_operations():
            manifest = self._catalog.manifest(operation)
            advertised = self._operations.get(operation)
            if manifest is None or advertised != manifest.model_version:
                raise ValueError(
                    f"Ready worker '{operation}' does not match the advertised model version."
                )


def artifact_manifest(name: str, content: bytes, media_type: str) -> dict[str, object]:
    value = bytes(content)
    return {
        "name": str(name),
        "media_type": str(media_type),
        "size_bytes": len(value),
        "sha256": hashlib.sha256(value).hexdigest(),
    }


def _canonical_bytes(value: object) -> bytes:
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise GatewayContractError("Request must be finite JSON data.") from exc


def _safe_id(value: object, *, fallback: str) -> str:
    normalized = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(value or "").strip()).strip("-")
    return (normalized or fallback)[:128]


def _compatibility_catalog(
    operations: Mapping[str, str],
    ready_operations: set[str],
    *,
    max_request_bytes: int,
) -> WorkerCatalog:
    definitions: list[WorkerDefinition] = []
    manifests: dict[str, DeploymentManifest] = {}
    for operation, model_version in operations.items():
        digest = "sha256:" + hashlib.sha256(operation.encode("utf-8")).hexdigest()
        definition = WorkerDefinition(
            operation=operation,
            contract_version=CONTRACT_VERSION,
            deployment_name=f"test-{operation}",
            image_digest=digest,
            model_digest=digest,
            model_version=model_version,
            code_digest=digest,
            timeout_seconds=60,
            max_input_bytes=max_request_bytes,
            max_output_bytes=DEFAULT_MAX_REQUEST_BYTES,
            requires_gpu=False,
        )
        definitions.append(definition)
        if operation not in ready_operations:
            continue
        manifests[operation] = DeploymentManifest(
            operation=operation,
            contract_version=CONTRACT_VERSION,
            deployment_name=definition.deployment_name,
            image_digest=digest,
            model_digest=digest,
            model_version=model_version,
            code_digest=digest,
            accepted_gates=(),
            smoke_receipt=SmokeReceipt(
                operation=operation,
                contract_version=CONTRACT_VERSION,
                image_digest=digest,
                model_digest=digest,
                passed=True,
                completed_at="test-only",
            ),
        )
    return WorkerCatalog(definitions, manifests=manifests)
