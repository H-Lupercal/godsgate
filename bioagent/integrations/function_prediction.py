from __future__ import annotations

from dataclasses import dataclass
import csv
import io
import json
from pathlib import Path
import subprocess
import tempfile
from typing import Any

from bioagent.config import FunctionPredictionSettings
from bioagent.integrations.local_models import LocalModelUnavailableError, gpu_available, paths_present
from bioagent.integrations.model_service import ModelServiceNotFoundError, ModelServiceRequestError
from bioagent.models import EnzymeFunctionPrediction
from bioagent.utils import normalize_sequence


@dataclass
class FunctionPredictionClient:
    settings: FunctionPredictionSettings

    def available(self) -> bool:
        ready, _ = self.readiness()
        return ready

    def readiness(self) -> tuple[bool, str | None]:
        if not self.settings.enabled:
            return False, "disabled"
        if not self.settings.license_accepted:
            return False, "function_model_license_not_accepted"
        backend = self._backend()
        if backend == "clean":
            if not paths_present(self.settings.clean_repo_path):
                return False, "function_backend_not_installed"
            if not paths_present(self.settings.clean_weights_path):
                return False, "function_model_weights_missing"
        elif backend == "deepfri":
            if not paths_present(self.settings.deepfri_model_dir):
                return False, "function_model_weights_missing"
        else:
            return False, "function_backend_not_installed"
        if self.settings.needs_gpu and not gpu_available():
            return False, "gpu_unavailable"
        return True, None

    def predict_function(self, sequence: str, sequence_id: str = "query") -> EnzymeFunctionPrediction:
        normalized = _validate_protein_sequence(sequence)
        self._ensure()
        output = self._run_backend(normalized, sequence_id)
        prediction = parse_function_prediction_output(
            output,
            sequence_id=sequence_id,
            model="DeepFRI" if self._backend() == "deepfri" else "CLEAN",
            max_predictions=self.settings.max_ec_predictions,
        )
        if prediction.top_score is None:
            raise ModelServiceNotFoundError("Function predictor returned no scored EC/GO prediction.")
        return prediction

    def _ensure(self) -> None:
        ready, blocker = self.readiness()
        if ready:
            return
        message = {
            "disabled": "Function prediction is disabled.",
            "function_model_license_not_accepted": "Function prediction requires accepting the verified backend license in function_prediction.license_accepted.",
            "function_backend_not_installed": "Function prediction backend repository/module is not installed or configured.",
            "function_model_weights_missing": "Function prediction weights/model files are missing.",
            "gpu_unavailable": "Function prediction backend requires a GPU, but none was detected.",
        }.get(str(blocker), "Function prediction is unavailable.")
        raise LocalModelUnavailableError(message, blocker=str(blocker or "function_backend_not_installed"))

    def _backend(self) -> str:
        return str(self.settings.backend or "clean").strip().lower()

    def _run_backend(self, sequence: str, sequence_id: str) -> str:
        backend = self._backend()
        with tempfile.TemporaryDirectory(prefix="bioagent-function-prediction-") as tempdir:
            fasta = Path(tempdir) / "query.fasta"
            fasta.write_text(f">{sequence_id}\n{sequence}\n", encoding="utf-8")
            if backend == "clean":
                repo = Path(self.settings.clean_repo_path)
                command = ["python3", str(repo / "predict.py"), "--fasta", str(fasta), "--weights", self.settings.clean_weights_path]
            elif backend == "deepfri":
                command = ["python3", "-m", "deepfri", "--fasta", str(fasta), "--model-dir", self.settings.deepfri_model_dir]
            else:
                raise LocalModelUnavailableError(f"Unsupported function backend '{backend}'.", blocker="function_backend_not_installed")
            try:
                result = subprocess.run(
                    command,
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=self.settings.timeout_seconds,
                )
            except FileNotFoundError as exc:
                raise LocalModelUnavailableError("Function prediction backend command is not installed.", blocker="function_backend_not_installed") from exc
            except subprocess.SubprocessError as exc:
                raise ModelServiceRequestError(f"Function prediction backend failed: {exc}") from exc
            return result.stdout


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
