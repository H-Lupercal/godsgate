from __future__ import annotations

from dataclasses import dataclass
import importlib.metadata
import importlib.util
from pathlib import Path
from typing import Callable

from bioagent.config import StructurePredictionSettings
from bioagent.integrations.alphafold import validate_structure_text
from bioagent.integrations.local_models import LocalModelUnavailableError, gpu_available
from bioagent.integrations.model_service import ModelBlocker, ModelServiceRequestError
from bioagent.models import PredictedStructure


@dataclass
class EsmFoldLocalRunner:
    settings: StructurePredictionSettings
    model_factory: Callable[[], object] | None = None
    sdk_version: str = ""

    def readiness(self) -> tuple[bool, str | None]:
        if not self.settings.enabled:
            return False, ModelBlocker.DISABLED.value
        if not self.settings.license_accepted:
            return False, ModelBlocker.LICENSE_NOT_ACCEPTED.value
        weights = Path(str(self.settings.esmfold_weights_dir or ""))
        if not weights.is_dir():
            return False, ModelBlocker.WEIGHTS_MISSING.value
        if self.model_factory is None and importlib.util.find_spec("esm") is None:
            return False, ModelBlocker.SDK_MISSING.value
        if self.settings.needs_gpu and not gpu_available():
            return False, ModelBlocker.GPU_UNAVAILABLE.value
        return True, None

    def fold(self, sequence: str, query_id: str) -> PredictedStructure:
        ready, blocker = self.readiness()
        if not ready:
            raise LocalModelUnavailableError(
                f"Local ESMFold is unavailable ({blocker}).",
                blocker=str(blocker),
            )
        factory = self.model_factory or _production_model_factory(
            Path(self.settings.esmfold_weights_dir)
        )
        try:
            model = factory()
            model = model.eval()
            model = model.cuda() if self.settings.needs_gpu else model.cpu()
            structure_text = str(model.infer_pdb(sequence) or "")
        except (LocalModelUnavailableError, ModelServiceRequestError):
            raise
        except Exception as exc:
            raise ModelServiceRequestError(
                f"Local ESMFold inference failed: {exc}",
                blocker=ModelBlocker.OUTPUT_INVALID.value,
            ) from exc
        validate_structure_text(structure_text, "pdb")
        return PredictedStructure(
            query_id=query_id,
            structure_format="pdb",
            structure_text=structure_text,
            mean_plddt=_mean_pdb_b_factor(structure_text),
            model="ESMFold v1",
            model_version=self.sdk_version or _esm_version(),
            source_url="https://github.com/facebookresearch/esm",
        )


def _production_model_factory(weights_dir: Path) -> Callable[[], object]:
    def load() -> object:
        try:
            import esm  # type: ignore
            import torch  # type: ignore
        except ImportError as exc:
            raise LocalModelUnavailableError(
                "Local ESMFold requires the fair-esm[esmfold] and torch packages.",
                blocker=ModelBlocker.SDK_MISSING.value,
            ) from exc
        pretrained = getattr(esm, "pretrained", None)
        factory = getattr(pretrained, "esmfold_v1", None)
        if not callable(factory):
            raise LocalModelUnavailableError(
                "The installed esm package does not expose pretrained.esmfold_v1().",
                blocker=ModelBlocker.UNSUPPORTED_MODEL_VERSION.value,
            )
        torch.hub.set_dir(str(weights_dir))
        return factory()

    return load


def _mean_pdb_b_factor(text: str) -> float | None:
    values: list[float] = []
    for line in str(text or "").splitlines():
        if not line.startswith(("ATOM  ", "HETATM")):
            continue
        try:
            values.append(float(line[60:66]))
        except (ValueError, TypeError):
            continue
    return sum(values) / len(values) / 100.0 if values else None


def _esm_version() -> str:
    for distribution in ("fair-esm", "esm"):
        try:
            return importlib.metadata.version(distribution)
        except importlib.metadata.PackageNotFoundError:
            continue
    return "unknown"
