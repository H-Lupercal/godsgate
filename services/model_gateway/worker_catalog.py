from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping


@dataclass(frozen=True)
class WorkerDefinition:
    operation: str
    contract_version: str
    deployment_name: str
    image_digest: str
    model_digest: str
    model_version: str
    code_digest: str
    timeout_seconds: int
    max_input_bytes: int
    max_output_bytes: int
    requires_gpu: bool
    license_gate: str | None = None
    safety_gate: str | None = None


@dataclass(frozen=True)
class SmokeReceipt:
    operation: str
    contract_version: str
    image_digest: str
    model_digest: str
    passed: bool
    completed_at: str

    @classmethod
    def from_dict(cls, value: Mapping[str, object]) -> "SmokeReceipt":
        return cls(
            operation=str(value.get("operation") or ""),
            contract_version=str(value.get("contract_version") or ""),
            image_digest=str(value.get("image_digest") or ""),
            model_digest=str(value.get("model_digest") or ""),
            passed=value.get("passed") is True,
            completed_at=str(value.get("completed_at") or ""),
        )


@dataclass(frozen=True)
class DeploymentManifest:
    operation: str
    contract_version: str
    deployment_name: str
    image_digest: str
    model_digest: str
    model_version: str
    code_digest: str
    accepted_gates: tuple[str, ...]
    smoke_receipt: SmokeReceipt

    @classmethod
    def from_dict(cls, value: Mapping[str, object]) -> "DeploymentManifest":
        receipt = value.get("smoke_receipt")
        if not isinstance(receipt, Mapping):
            receipt = {}
        return cls(
            operation=str(value.get("operation") or ""),
            contract_version=str(value.get("contract_version") or ""),
            deployment_name=str(value.get("deployment_name") or ""),
            image_digest=str(value.get("image_digest") or ""),
            model_digest=str(value.get("model_digest") or ""),
            model_version=str(value.get("model_version") or ""),
            code_digest=str(value.get("code_digest") or ""),
            accepted_gates=tuple(
                str(item) for item in value.get("accepted_gates", ()) if str(item)
            ),
            smoke_receipt=SmokeReceipt.from_dict(receipt),
        )


class WorkerCatalog:
    """Static worker definitions combined with live deployment evidence."""

    def __init__(
        self,
        definitions: Iterable[WorkerDefinition],
        *,
        manifests: Mapping[str, DeploymentManifest] | None = None,
    ) -> None:
        self._definitions = {
            definition.operation: definition for definition in definitions
        }
        self._manifests = dict(manifests or {})

    def definition(self, operation: str) -> WorkerDefinition:
        try:
            return self._definitions[str(operation)]
        except KeyError as exc:
            raise KeyError(f"Unknown hosted worker '{operation}'.") from exc

    def definitions(self) -> dict[str, WorkerDefinition]:
        return dict(self._definitions)

    def manifest(self, operation: str) -> DeploymentManifest | None:
        return self._manifests.get(str(operation))

    def ready_operations(self) -> set[str]:
        return {
            operation
            for operation, definition in self._definitions.items()
            if self._manifest_matches(definition, self._manifests.get(operation))
        }

    def blocker(self, operation: str) -> str | None:
        return None if str(operation) in self.ready_operations() else "managed_endpoint_missing"

    @staticmethod
    def _manifest_matches(
        definition: WorkerDefinition,
        manifest: DeploymentManifest | None,
    ) -> bool:
        if manifest is None:
            return False
        receipt = manifest.smoke_receipt
        required_gates = {
            gate
            for gate in (definition.license_gate, definition.safety_gate)
            if gate
        }
        return bool(
            manifest.operation == definition.operation
            and manifest.contract_version == definition.contract_version
            and manifest.deployment_name == definition.deployment_name
            and manifest.image_digest == definition.image_digest
            and manifest.model_digest == definition.model_digest
            and manifest.model_version == definition.model_version
            and manifest.code_digest == definition.code_digest
            and required_gates.issubset(set(manifest.accepted_gates))
            and receipt.passed
            and receipt.completed_at
            and receipt.operation == definition.operation
            and receipt.contract_version == definition.contract_version
            and receipt.image_digest == definition.image_digest
            and receipt.model_digest == manifest.model_digest
        )
