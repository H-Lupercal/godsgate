from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
import shutil
import tempfile

from bioagent.config import StructurePredictionSettings
from bioagent.integrations.alphafold import validate_structure_text
from bioagent.integrations.local_models import LocalModelUnavailableError, gpu_available
from bioagent.integrations.model_service import ModelBlocker, ModelServiceRequestError
from bioagent.integrations.process_runner import run_model_process
from bioagent.models import PredictedStructure


@dataclass
class ColabFoldLocalRunner:
    settings: StructurePredictionSettings

    def readiness(self) -> tuple[bool, str | None]:
        if not self.settings.enabled:
            return False, ModelBlocker.DISABLED.value
        if not self.settings.license_accepted:
            return False, ModelBlocker.LICENSE_NOT_ACCEPTED.value
        if not _executable_available(self.settings.colabfold_bin):
            return False, ModelBlocker.BINARY_MISSING.value
        if str(self.settings.colabfold_msa_mode or "").lower() != "single_sequence":
            return False, ModelBlocker.UNSUPPORTED_MODEL_VERSION.value
        if self.settings.needs_gpu and not gpu_available():
            return False, ModelBlocker.GPU_UNAVAILABLE.value
        return True, None

    def fold(self, sequence: str, query_id: str) -> PredictedStructure:
        ready, blocker = self.readiness()
        if not ready:
            raise LocalModelUnavailableError(
                f"ColabFold is unavailable ({blocker}).",
                blocker=str(blocker),
            )
        with tempfile.TemporaryDirectory(prefix="bioagent-colabfold-") as tempdir:
            root = Path(tempdir)
            fasta = root / "query.fasta"
            out_dir = root / "out"
            safe_id = re.sub(r"[^A-Za-z0-9_.-]+", "_", query_id).strip("_") or "query"
            fasta.write_text(f">{safe_id}\n{sequence}\n", encoding="utf-8")
            command = [
                self.settings.colabfold_bin,
                str(fasta),
                str(out_dir),
                "--model-type",
                str(self.settings.colabfold_model_type),
                "--msa-mode",
                "single_sequence",
            ]
            run_model_process(
                command,
                cwd=root,
                timeout_seconds=self.settings.timeout_seconds,
            )
            return parse_colabfold_output(
                out_dir,
                query_id=query_id,
                model_type=self.settings.colabfold_model_type,
            )


def parse_colabfold_output(
    path: str | Path,
    *,
    query_id: str,
    model_type: str,
) -> PredictedStructure:
    root = Path(path)
    structures = sorted(root.glob("*_relaxed_rank_001_*.pdb"))
    if not structures:
        structures = sorted(root.glob("*_unrelaxed_rank_001_*.pdb"))
    if len(structures) != 1:
        raise ModelServiceRequestError(
            "ColabFold did not produce exactly one rank-001 PDB structure.",
            blocker=ModelBlocker.OUTPUT_MISSING.value,
        )
    structure_text = structures[0].read_text(encoding="utf-8")
    validate_structure_text(structure_text, "pdb")
    score_files = sorted(root.glob("*_scores_rank_001_*.json"))
    mean_plddt = None
    if len(score_files) == 1:
        try:
            payload = json.loads(score_files[0].read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ModelServiceRequestError(
                "ColabFold rank-001 score artifact was invalid JSON.",
                blocker=ModelBlocker.OUTPUT_INVALID.value,
            ) from exc
        scores = payload.get("plddt") if isinstance(payload, dict) else None
        if isinstance(scores, list):
            numeric = [_finite_float(item) for item in scores]
            present = [item for item in numeric if item is not None]
            if present:
                mean_plddt = sum(present) / len(present) / 100.0
    return PredictedStructure(
        query_id=query_id,
        structure_format="pdb",
        structure_text=structure_text,
        mean_plddt=mean_plddt,
        model="ColabFold",
        model_version=str(model_type),
        source_url="https://github.com/sokrypton/ColabFold",
    )


def _executable_available(value: str) -> bool:
    path = Path(str(value or ""))
    return (path.is_file() and path.stat().st_mode & 0o111 != 0) or bool(shutil.which(str(value or "")))


def _finite_float(value: object) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None
