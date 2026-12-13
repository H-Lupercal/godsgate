from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
import shutil
import tempfile

import yaml

from bioagent.config import LocalComplexSettings
from bioagent.integrations.alphafold import validate_structure_text
from bioagent.integrations.local_models import LocalModelUnavailableError, gpu_available
from bioagent.integrations.model_service import ModelBlocker, ModelServiceRequestError
from bioagent.integrations.process_runner import run_model_process
from bioagent.models import ComplexPrediction


@dataclass
class BoltzLocalRunner:
    settings: LocalComplexSettings

    def readiness(self) -> tuple[bool, str | None]:
        if not self.settings.enabled:
            return False, ModelBlocker.DISABLED.value
        if not self.settings.boltz2_license_accepted:
            return False, ModelBlocker.LICENSE_NOT_ACCEPTED.value
        if not _executable_available(self.settings.boltz2_bin):
            return False, ModelBlocker.BINARY_MISSING.value
        if not Path(str(self.settings.boltz2_weights_dir or "")).is_dir():
            return False, ModelBlocker.WEIGHTS_MISSING.value
        if self.settings.needs_gpu and str(self.settings.accelerator).lower() == "gpu" and not gpu_available():
            return False, ModelBlocker.GPU_UNAVAILABLE.value
        return True, None

    def predict(
        self,
        components: list[dict],
        *,
        predict_affinity: bool,
        query_id: str,
    ) -> ComplexPrediction:
        ready, blocker = self.readiness()
        if not ready:
            raise LocalModelUnavailableError(
                f"Boltz-2 is unavailable ({blocker}).", blocker=str(blocker)
            )
        payload = build_boltz_input(components, predict_affinity=predict_affinity)
        with tempfile.TemporaryDirectory(prefix="bioagent-boltz2-") as tempdir:
            root = Path(tempdir)
            spec = root / "input.yaml"
            out = root / "out"
            spec.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
            command = [
                self.settings.boltz2_bin,
                "predict",
                str(spec),
                "--out_dir",
                str(out),
                "--cache",
                self.settings.boltz2_weights_dir,
                "--accelerator",
                str(self.settings.accelerator).lower(),
                "--output_format",
                "mmcif",
                "--override",
            ]
            run_model_process(
                command,
                cwd=root,
                timeout_seconds=self.settings.timeout_seconds,
            )
            return parse_boltz_output(
                out,
                query_id=query_id,
                components=components,
            )


def build_boltz_input(components: list[dict], *, predict_affinity: bool) -> dict:
    if not components:
        raise ValueError("Boltz-2 requires at least one molecular component.")
    sequences: list[dict] = []
    ligand_ids: list[str] = []
    seen: set[str] = set()
    for raw in components:
        item = dict(raw)
        allowed = {"id", "type", "molecule_type", "sequence", "smiles", "ccd", "msa"}
        extra = set(item) - allowed
        if extra:
            raise ValueError("Unsupported Boltz-2 component fields: " + ", ".join(sorted(extra)))
        component_id = str(item.get("id") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9]+", component_id) or component_id in seen:
            raise ValueError("Boltz-2 component IDs must be unique alphanumeric values.")
        seen.add(component_id)
        kind = str(item.get("type") or item.get("molecule_type") or "protein").lower()
        if kind in {"protein", "dna", "rna"}:
            sequence = str(item.get("sequence") or "").strip().upper()
            if not sequence:
                raise ValueError(f"Boltz-2 {kind} component requires a sequence.")
            entity: dict[str, object] = {"id": component_id, "sequence": sequence}
            if kind == "protein":
                entity["msa"] = str(item.get("msa") or "empty")
            sequences.append({kind: entity})
            continue
        if kind != "ligand":
            raise ValueError(f"Unsupported Boltz-2 component type '{kind}'.")
        smiles = str(item.get("smiles") or "").strip()
        ccd = str(item.get("ccd") or "").strip().upper()
        if bool(smiles) == bool(ccd):
            raise ValueError("Boltz-2 ligand requires exactly one of SMILES or CCD.")
        ligand = {"id": component_id, "smiles" if smiles else "ccd": smiles or ccd}
        sequences.append({"ligand": ligand})
        ligand_ids.append(component_id)
    payload: dict[str, object] = {"version": 1, "sequences": sequences}
    if predict_affinity:
        if not ligand_ids:
            raise ValueError("Boltz-2 affinity prediction requires a ligand.")
        payload["properties"] = [
            {"affinity": {"binder": ligand_id}} for ligand_id in ligand_ids
        ]
    return payload


def parse_boltz_output(
    path: str | Path,
    *,
    query_id: str,
    components: list[dict],
) -> ComplexPrediction:
    root = Path(path)
    ranked: list[tuple[float, Path]] = []
    structures = list(root.rglob("*_model_*.cif"))
    for confidence_path in root.rglob("confidence_*_model_*.json"):
        payload = _load_json(confidence_path)
        score = _finite_float(payload.get("confidence_score"))
        match = re.search(r"model_(\d+)", confidence_path.name)
        if score is None or match is None:
            continue
        model_index = match.group(1)
        structure = next(
            (item for item in structures if f"model_{model_index}" in item.name),
            None,
        )
        if structure is not None:
            ranked.append((score, structure))
    if not ranked:
        raise ModelServiceRequestError(
            "Boltz-2 produced no ranked structure/confidence pair.",
            blocker=ModelBlocker.OUTPUT_MISSING.value,
        )
    confidence, structure_path = max(ranked, key=lambda item: item[0])
    structure_text = structure_path.read_text(encoding="utf-8")
    validate_structure_text(structure_text, "mmcif")
    affinity: dict = {}
    affinity_files = sorted(root.rglob("affinity_*.json"))
    if affinity_files:
        affinity = _load_json(affinity_files[0])
    return ComplexPrediction(
        query_id=query_id,
        structure_format="mmcif",
        structure_text=structure_text,
        mean_confidence=confidence,
        affinity_pred_value=_finite_float(affinity.get("affinity_pred_value")),
        affinity_probability_binary=_finite_float(
            affinity.get("affinity_probability_binary")
        ),
        components=[dict(item) for item in components],
        model="Boltz-2",
        source_url="https://github.com/jwohlwend/boltz",
    )


def _load_json(path: Path) -> dict:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return dict(payload) if isinstance(payload, dict) else {}


def _executable_available(value: str) -> bool:
    path = Path(str(value or ""))
    return (path.is_file() and path.stat().st_mode & 0o111 != 0) or bool(shutil.which(str(value or "")))


def _finite_float(value: object) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None
