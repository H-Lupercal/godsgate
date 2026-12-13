from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path

from bioagent.config import LocalComplexSettings
from bioagent.execution_policy import require_hosted_gateway, require_model_enabled
from bioagent.integrations.modal_gateway import ModalGatewayClient
from bioagent.integrations.model_service import (
    CapabilityReadiness,
    ModelBlocker,
    ModelServiceNotFoundError,
    ModelServiceRequestError,
    readiness_ready,
)
from bioagent.models import ComplexPrediction


@dataclass
class LocalComplexClient:
    settings: LocalComplexSettings
    boltz_runner: object | None = None
    chai_runner: object | None = None
    gateway: ModalGatewayClient | None = None

    def available(self) -> bool:
        return readiness_ready(self.readiness())

    def readiness(
        self,
        backend: str | None = None,
    ) -> CapabilityReadiness | tuple[bool, str | None]:
        selected = str(backend or self.settings.backend or "boltz2").strip().lower()
        if not self.settings.enabled:
            return False, "disabled"
        if selected not in {"boltz2", "chai1"}:
            return False, ModelBlocker.UNSUPPORTED_MODEL_VERSION.value
        if self.gateway is None:
            return False, ModelBlocker.MANAGED_ENDPOINT_MISSING.value
        return self.gateway.operation_readiness(selected)

    def predict_complex(
        self,
        components: list[dict],
        predict_affinity: bool = True,
        query_id: str = "complex",
    ) -> ComplexPrediction:
        selected = str(self.settings.backend or "boltz2").strip().lower()
        require_model_enabled(self.settings.enabled, operation=selected)
        if selected not in {"boltz2", "chai1"}:
            raise ModelServiceRequestError(
                f"Unsupported hosted complex backend '{selected}'.",
                blocker=ModelBlocker.UNSUPPORTED_MODEL_VERSION.value,
            )
        gateway = require_hosted_gateway(selected, self.gateway)
        payload = gateway.execute(
            selected,
            {
                "components": [dict(item) for item in components],
                "predict_affinity": bool(predict_affinity),
                "query_id": query_id,
            },
        )
        return _prediction_from_payload(
            payload,
            structure_text=str(
                payload.get("structure_text") or payload.get("structure") or ""
            ),
            query_id=query_id,
            components=components,
            model="Boltz-2" if selected == "boltz2" else "Chai-1",
        )

def parse_local_complex_output(path: str | Path, *, query_id: str = "complex", components: list[dict] | None = None, model: str = "Boltz-2") -> ComplexPrediction:
    root = Path(path)
    if root.is_file():
        payload = _load_json(root)
        structure_text = str(payload.get("structure_text") or payload.get("structure") or "")
        return _prediction_from_payload(payload, structure_text=structure_text, query_id=query_id, components=components, model=model)
    payload: dict[str, object] = {}
    for candidate in list(root.glob("*.json")):
        payload.update(_load_json(candidate))
    structure_files = list(root.glob("*.cif")) + list(root.glob("*.mmcif")) + list(root.glob("*.pdb"))
    if not structure_files:
        raise ModelServiceNotFoundError(f"{model} produced no structure file.")
    structure_file = structure_files[0]
    structure_text = structure_file.read_text(encoding="utf-8")
    payload.setdefault("structure_format", "pdb" if structure_file.suffix.lower() == ".pdb" else "mmcif")
    return _prediction_from_payload(payload, structure_text=structure_text, query_id=query_id, components=components, model=model)


def _prediction_from_payload(
    payload: dict,
    *,
    structure_text: str,
    query_id: str,
    components: list[dict] | None,
    model: str,
) -> ComplexPrediction:
    if not structure_text:
        raise ModelServiceNotFoundError(f"{model} produced no structure text.")
    confidence = _to_float(payload.get("mean_confidence") or payload.get("confidence") or payload.get("mean_plddt"))
    if confidence is not None and confidence > 1.0:
        confidence = confidence / 100.0
    return ComplexPrediction(
        query_id=query_id,
        structure_format=str(payload.get("structure_format") or payload.get("format") or "mmcif"),
        structure_text=structure_text,
        mean_confidence=confidence,
        affinity_pred_value=_to_float(payload.get("affinity_pred_value")),
        affinity_probability_binary=_to_float(payload.get("affinity_probability_binary")),
        components=[dict(item) for item in list(components or [])],
        model=str(payload.get("model") or model),
        model_version=str(payload.get("model_version") or ""),
        source_url=str(payload.get("source_url") or ""),
    )


def _load_json(path: Path) -> dict:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return dict(payload) if isinstance(payload, dict) else {}


def _to_float(value: object) -> float | None:
    try:
        if value in (None, ""):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None
