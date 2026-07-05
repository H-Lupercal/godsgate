from __future__ import annotations

from dataclasses import dataclass
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from bioagent.config import LocalComplexSettings
from bioagent.integrations.local_models import LocalModelUnavailableError, gpu_available, paths_present
from bioagent.integrations.model_service import ModelServiceNotFoundError, ModelServiceRequestError
from bioagent.models import ComplexPrediction


@dataclass
class LocalComplexClient:
    settings: LocalComplexSettings

    def available(self) -> bool:
        ready, _ = self.readiness()
        return ready

    def readiness(self, backend: str | None = None) -> tuple[bool, str | None]:
        selected = str(backend or self.settings.backend or "boltz2").strip().lower()
        if not self.settings.enabled:
            return False, "disabled"
        if selected == "boltz2":
            if not shutil.which(self.settings.boltz2_bin):
                return False, "backend_not_installed"
            if not paths_present(self.settings.boltz2_weights_dir):
                return False, "weights_missing"
            if not self.settings.boltz2_license_accepted:
                return False, "license_not_accepted"
        elif selected == "chai1":
            if not _module_available("chai_lab"):
                return False, "backend_not_installed"
            if not paths_present(self.settings.chai1_weights_dir):
                return False, "weights_missing"
            if not self.settings.chai1_license_accepted:
                return False, "license_not_accepted"
        else:
            return False, "unsupported_backend"
        needs_gpu = self.settings.needs_gpu and str(self.settings.accelerator or "gpu").lower() == "gpu"
        if needs_gpu and not gpu_available():
            return False, "gpu_unavailable"
        return True, None

    def predict_complex(
        self,
        components: list[dict],
        predict_affinity: bool = True,
        query_id: str = "complex",
    ) -> ComplexPrediction:
        selected = str(self.settings.backend or "boltz2").strip().lower()
        self._ensure(selected)
        if selected == "boltz2":
            return self._run_boltz2(components, predict_affinity=predict_affinity, query_id=query_id)
        if selected == "chai1":
            return self._run_chai1(components, predict_affinity=predict_affinity, query_id=query_id)
        raise LocalModelUnavailableError(f"Unsupported local complex backend '{selected}'.", blocker="unsupported_backend")

    def _ensure(self, backend: str) -> None:
        ready, blocker = self.readiness(backend)
        if ready:
            return
        raise LocalModelUnavailableError(
            f"Local complex prediction backend '{backend}' is unavailable ({blocker}).",
            blocker=str(blocker or "weights_missing"),
        )

    def _run_boltz2(self, components: list[dict], *, predict_affinity: bool, query_id: str) -> ComplexPrediction:
        with tempfile.TemporaryDirectory(prefix="bioagent-boltz2-") as tempdir:
            root = Path(tempdir)
            spec = root / "input.json"
            out = root / "out"
            spec.write_text(json.dumps({"components": components, "predict_affinity": predict_affinity}), encoding="utf-8")
            command = [self.settings.boltz2_bin, "predict", str(spec), "--out_dir", str(out)]
            try:
                subprocess.run(command, check=True, capture_output=True, text=True, timeout=self.settings.timeout_seconds)
            except subprocess.SubprocessError as exc:
                raise ModelServiceRequestError(f"Boltz-2 local prediction failed: {exc}") from exc
            return parse_local_complex_output(out, query_id=query_id, components=components, model="Boltz-2")

    def _run_chai1(self, components: list[dict], *, predict_affinity: bool, query_id: str) -> ComplexPrediction:
        try:
            import chai_lab  # type: ignore  # noqa: F401
        except Exception as exc:
            raise LocalModelUnavailableError("chai_lab is not installed.", blocker="backend_not_installed") from exc
        raise ModelServiceRequestError(
            "Chai-1 local inference requires the verified chai_lab invocation. "
            "Configure a backend-specific runner before enabling this path."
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


def _module_available(name: str) -> bool:
    if name in sys.modules:
        return True
    return importlib.util.find_spec(name) is not None


def _to_float(value: object) -> float | None:
    try:
        if value in (None, ""):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None
