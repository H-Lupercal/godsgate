from __future__ import annotations

from dataclasses import dataclass
import csv
import io
import json
from typing import Any

from bioagent.config import FunctionPredictionSettings
from bioagent.execution_policy import (
    require_hosted_gateway,
    require_model_enabled,
    require_model_license,
)
from bioagent.integrations.model_service import (
    CapabilityReadiness,
    ModelBlocker,
    ModelServiceNotFoundError,
    ModelServiceRequestError,
    readiness_ready,
)
from bioagent.integrations.modal_gateway import ModalGatewayClient
from bioagent.models import EnzymeFunctionPrediction
from bioagent.utils import normalize_sequence


@dataclass
class FunctionPredictionClient:
    settings: FunctionPredictionSettings
    deepfri_runner: object | None = None
    gateway: ModalGatewayClient | None = None

    def available(self) -> bool:
        return readiness_ready(self.readiness())

    def readiness(self) -> CapabilityReadiness | tuple[bool, str | None]:
        if not self.settings.enabled:
            return False, "disabled"
        if not self.settings.license_accepted:
            return False, ModelBlocker.LICENSE_NOT_ACCEPTED.value
        backend = self._backend()
        if backend not in {"clean", "deepfri"}:
            return False, ModelBlocker.UNSUPPORTED_MODEL_VERSION.value
        if self.gateway is None:
            return False, ModelBlocker.MANAGED_ENDPOINT_MISSING.value
        return self.gateway.operation_readiness(backend)

    def predict_function(self, sequence: str, sequence_id: str = "query") -> EnzymeFunctionPrediction:
        backend = self._backend()
        require_model_enabled(self.settings.enabled, operation=backend)
        require_model_license(self.settings.license_accepted, operation=backend)
        normalized = _validate_protein_sequence(sequence)
        if backend not in {"clean", "deepfri"}:
            raise ModelServiceRequestError(
                f"Unsupported hosted function backend '{backend}'.",
                blocker=ModelBlocker.UNSUPPORTED_MODEL_VERSION.value,
            )
        gateway = require_hosted_gateway(backend, self.gateway)
        payload = gateway.execute(
            backend,
            {"sequence": normalized, "sequence_id": sequence_id},
        )
        return parse_function_prediction_output(
            json.dumps(payload),
            sequence_id=sequence_id,
            model="CLEAN" if backend == "clean" else "DeepFRI",
            max_predictions=self.settings.max_ec_predictions,
        )

    def _backend(self) -> str:
        return str(self.settings.backend or "clean").strip().lower()

def parse_function_prediction_output(
    text: str,
    *,
    sequence_id: str = "query",
    model: str = "CLEAN",
    max_predictions: int = 5,
) -> EnzymeFunctionPrediction:
    payload = _json_payload(text)
    if payload:
        predictions = list(payload.get("predictions", []) or [])
        if not predictions and ("ec_numbers" in payload or "go_terms" in payload):
            scores = {str(key): float(value) for key, value in dict(payload.get("scores") or {}).items() if _to_float(value) is not None}
            return EnzymeFunctionPrediction(
                sequence_id=sequence_id,
                ec_numbers=[str(item) for item in list(payload.get("ec_numbers", []) or [])][:max_predictions],
                go_terms=[str(item) for item in list(payload.get("go_terms", []) or [])][:max_predictions],
                scores=scores,
                top_score=max(scores.values()) if scores else _to_float(payload.get("top_score")),
                model=str(payload.get("model") or model),
                model_version=str(payload.get("model_version") or ""),
                source_url=str(payload.get("source_url") or ""),
            )
        rows = [dict(item) for item in predictions if isinstance(item, dict)]
    else:
        rows = _tabular_rows(text)
    scored: list[tuple[str, float, str]] = []
    for row in rows:
        label = str(_first(row, "ec_number", "ec", "go_term", "go", "term", "label") or "").strip()
        score = _to_float(_first(row, "score", "confidence", "probability", "model_score"))
        if not label or score is None:
            continue
        kind = "go" if label.upper().startswith("GO:") else "ec"
        scored.append((label, float(score), kind))
    scored.sort(key=lambda item: item[1], reverse=True)
    limited = scored[:max_predictions]
    ec_numbers = [label for label, _, kind in limited if kind == "ec"]
    go_terms = [label for label, _, kind in limited if kind == "go"]
    scores = {label: score for label, score, _ in limited}
    if not scores:
        raise ModelServiceNotFoundError("Function predictor returned no parseable scored predictions.")
    return EnzymeFunctionPrediction(
        sequence_id=sequence_id,
        ec_numbers=ec_numbers,
        go_terms=go_terms,
        scores=scores,
        top_score=max(scores.values()) if scores else None,
        model=model,
    )


def _validate_protein_sequence(sequence: str) -> str:
    normalized = normalize_sequence(sequence)
    if not normalized:
        raise ValueError("protein sequence is required.")
    if any(char not in "ABCDEFGHIKLMNPQRSTVWXYZJUO*" for char in normalized):
        raise ValueError("protein sequence contains unsupported characters.")
    return normalized


def _json_payload(text: str) -> dict[str, Any]:
    try:
        payload = json.loads(str(text or "").strip())
    except Exception:
        return {}
    return dict(payload) if isinstance(payload, dict) else {}


def _tabular_rows(text: str) -> list[dict[str, str]]:
    content = "\n".join(line for line in str(text or "").splitlines() if line.strip() and not line.startswith("#"))
    if not content:
        return []
    dialect = "excel-tab" if "\t" in content.splitlines()[0] else "excel"
    try:
        return [dict(row) for row in csv.DictReader(io.StringIO(content), dialect=dialect)]
    except Exception:
        return []


def _first(payload: dict[str, Any], *names: str) -> Any:
    lowered = {str(key).lower(): value for key, value in payload.items()}
    for name in names:
        if name in payload:
            return payload[name]
        if name.lower() in lowered:
            return lowered[name.lower()]
    return None


def _to_float(value: Any) -> float | None:
    try:
        if value in (None, ""):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None
