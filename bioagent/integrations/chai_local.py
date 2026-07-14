from __future__ import annotations

from dataclasses import dataclass
import importlib.metadata
import importlib.util
import math
import os
from pathlib import Path
import re
import tempfile
from typing import Callable

from bioagent.config import LocalComplexSettings
from bioagent.integrations.alphafold import validate_structure_text
from bioagent.integrations.local_models import LocalModelUnavailableError, gpu_available
from bioagent.integrations.model_service import ModelBlocker, ModelServiceRequestError
from bioagent.models import ComplexPrediction


@dataclass
class ChaiLocalRunner:
    settings: LocalComplexSettings
    inference_fn: Callable[..., object] | None = None
    sdk_version: str = ""

    def readiness(self) -> tuple[bool, str | None]:
        if not self.settings.enabled:
            return False, ModelBlocker.DISABLED.value
        if not self.settings.chai1_license_accepted:
            return False, ModelBlocker.LICENSE_NOT_ACCEPTED.value
        if not Path(str(self.settings.chai1_weights_dir or "")).is_dir():
            return False, ModelBlocker.WEIGHTS_MISSING.value
        if self.inference_fn is None and importlib.util.find_spec("chai_lab") is None:
            return False, ModelBlocker.SDK_MISSING.value
        if self.settings.needs_gpu and not gpu_available():
            return False, ModelBlocker.GPU_UNAVAILABLE.value
        return True, None

    def predict(
        self,
        components: list[dict],
        *,
        predict_affinity: bool,
        query_id: str,
    ) -> ComplexPrediction:
        if predict_affinity:
            raise ModelServiceRequestError(
                "Chai-1 does not expose the Boltz-2 affinity outputs promised by this operation.",
                blocker=ModelBlocker.UNSUPPORTED_MODEL_VERSION.value,
            )
        ready, blocker = self.readiness()
        if not ready:
            raise LocalModelUnavailableError(
                f"Chai-1 is unavailable ({blocker}).", blocker=str(blocker)
            )
        fasta_text = build_chai_fasta(components)
        inference = self.inference_fn or _production_inference()
        with tempfile.TemporaryDirectory(prefix="bioagent-chai1-") as tempdir:
            root = Path(tempdir)
            fasta = root / "input.fasta"
            out = root / "out"
            out.mkdir()
            fasta.write_text(fasta_text, encoding="utf-8")
            old_downloads = os.environ.get("CHAI_DOWNLOADS_DIR")
            os.environ["CHAI_DOWNLOADS_DIR"] = self.settings.chai1_weights_dir
            try:
                candidates = inference(
                    fasta_file=fasta,
                    output_dir=out,
                    num_trunk_recycles=3,
                    num_diffn_timesteps=200,
                    seed=42,
                    device="cuda:0",
                    use_esm_embeddings=True,
                )
            except Exception as exc:
                raise ModelServiceRequestError(f"Chai-1 inference failed: {exc}") from exc
            finally:
                if old_downloads is None:
                    os.environ.pop("CHAI_DOWNLOADS_DIR", None)
                else:
                    os.environ["CHAI_DOWNLOADS_DIR"] = old_downloads
            cif_paths = list(getattr(candidates, "cif_paths", []) or [])
            ranking_data = list(getattr(candidates, "ranking_data", []) or [])
            if not cif_paths or len(cif_paths) != len(ranking_data):
                raise ModelServiceRequestError(
                    "Chai-1 returned malformed candidate ranking data.",
                    blocker=ModelBlocker.OUTPUT_INVALID.value,
                )
            scores = [_aggregate_score(item) for item in ranking_data]
            if any(score is None for score in scores):
                raise ModelServiceRequestError(
                    "Chai-1 candidate ranking contained a non-finite score.",
                    blocker=ModelBlocker.OUTPUT_INVALID.value,
                )
            best_index = max(range(len(scores)), key=lambda index: float(scores[index]))
            structure_text = Path(cif_paths[best_index]).read_text(encoding="utf-8")
            validate_structure_text(structure_text, "mmcif")
            return ComplexPrediction(
                query_id=query_id,
                structure_format="mmcif",
                structure_text=structure_text,
                mean_confidence=float(scores[best_index]),
                affinity_pred_value=None,
                affinity_probability_binary=None,
                components=[dict(item) for item in components],
                model="Chai-1",
                model_version=self.sdk_version or _chai_version(),
                source_url="https://github.com/chaidiscovery/chai-lab",
            )


def build_chai_fasta(components: list[dict]) -> str:
    if not components:
        raise ValueError("Chai-1 requires at least one molecular component.")
    lines: list[str] = []
    for raw in components:
        item = dict(raw)
        allowed = {"id", "type", "molecule_type", "sequence", "smiles"}
        if set(item) - allowed:
            raise ValueError("Chai-1 component contains unsupported fields.")
        component_id = str(item.get("id") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", component_id):
            raise ValueError("Chai-1 component requires a safe unique name.")
        kind = str(item.get("type") or item.get("molecule_type") or "protein").lower()
        if kind in {"protein", "rna", "dna"}:
            value = str(item.get("sequence") or "").strip().upper()
        elif kind == "ligand":
            value = str(item.get("smiles") or "").strip()
        else:
            raise ValueError(f"Unsupported Chai-1 component type '{kind}'.")
        if not value:
            raise ValueError(f"Chai-1 {kind} component is missing its value.")
        lines.extend((f">{kind}|name={component_id}", value))
    return "\n".join(lines) + "\n"


def _production_inference() -> Callable[..., object]:
    try:
        from chai_lab.chai1 import run_inference  # type: ignore
    except ImportError as exc:
        raise LocalModelUnavailableError(
            "Chai-1 requires the chai_lab package.",
            blocker=ModelBlocker.SDK_MISSING.value,
        ) from exc
    return run_inference


def _aggregate_score(value: object) -> float | None:
    raw = getattr(value, "aggregate_score", None)
    item = getattr(raw, "item", None)
    try:
        score = float(item() if callable(item) else raw)
    except (TypeError, ValueError):
        return None
    return score if math.isfinite(score) else None


def _chai_version() -> str:
    try:
        return importlib.metadata.version("chai_lab")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"
