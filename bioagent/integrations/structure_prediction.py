from __future__ import annotations

from dataclasses import dataclass
import json
import warnings

from bioagent.config import StructurePredictionSettings
from bioagent.integrations.alphafold import validate_structure_text
from bioagent.integrations.biohub import BiohubFacade
from bioagent.integrations.bionemo_nim import BioNeMoClient
from bioagent.integrations.colabfold_local import ColabFoldLocalRunner
from bioagent.integrations.esmfold_local import EsmFoldLocalRunner
from bioagent.integrations.local_models import LocalModelUnavailableError
from bioagent.integrations.model_service import (
    ModelServiceDisabledError,
    ModelServiceNotFoundError,
    ModelServiceRequestError,
    remote_readiness,
    require_credential,
    resolve_credential,
)
from bioagent.models import PredictedStructure
from bioagent.utils import normalize_sequence


@dataclass
class StructurePredictionClient:
    settings: StructurePredictionSettings
    bionemo: BioNeMoClient | None = None
    biohub_facade: BiohubFacade | None = None
    esmfold_runner: EsmFoldLocalRunner | None = None
    colabfold_runner: ColabFoldLocalRunner | None = None

    def available(self) -> bool:
        ready, _ = self.readiness()
        return ready

    def readiness(self) -> tuple[bool, str | None]:
        backend = self._backend()
        if backend == "biohub_structure":
            return remote_readiness(enabled=self.settings.enabled, has_credential=bool(self._biohub_token()))
        if backend == "openfold3_nim":
            if not self.bionemo:
                return False, "service_unconfigured"
            return self.bionemo.readiness()
        if backend == "esmfold_local":
            return (self.esmfold_runner or EsmFoldLocalRunner(self.settings)).readiness()
        elif backend == "colabfold":
            return (self.colabfold_runner or ColabFoldLocalRunner(self.settings)).readiness()
        else:
            return False, "unsupported_backend"

    def predict_structure(self, sequence: str, query_id: str = "query") -> PredictedStructure:
        normalized = _validate_protein_sequence(sequence)
        backend = self._backend()
        if backend == "biohub_structure":
            return self._predict_biohub_structure(normalized, query_id)
        if backend == "openfold3_nim":
            if not self.bionemo:
                raise ModelServiceRequestError("OpenFold3 NIM backend is not configured.")
            return self.bionemo.fold(normalized, query_id=query_id)
        if backend == "colabfold":
            return (self.colabfold_runner or ColabFoldLocalRunner(self.settings)).fold(
                normalized, query_id
            )
        if backend == "esmfold_local":
            return (self.esmfold_runner or EsmFoldLocalRunner(self.settings)).fold(
                normalized, query_id
            )
        raise LocalModelUnavailableError(f"Unsupported structure backend '{backend}'.", blocker="unsupported_backend")

    def _backend(self) -> str:
        backend = str(self.settings.backend or "biohub_structure").strip().lower()
        if backend == "esmfold_forge":
            warnings.warn(
                "structure_prediction.backend='esmfold_forge' is deprecated; use 'biohub_structure'.",
                DeprecationWarning,
                stacklevel=2,
            )
            return "biohub_structure"
        return backend

    def _predict_biohub_structure(self, sequence: str, query_id: str) -> PredictedStructure:
        if not self.settings.enabled:
            raise ModelServiceDisabledError("ESMFold remote structure prediction is disabled.")
        token = require_credential(
            self._biohub_token(),
            service="Biohub ESM structure inference",
            env_var="GODSGATE_BIOHUB_API_TOKEN",
            console_url="https://biohub.ai",
        )
        facade = self.biohub_facade or BiohubFacade(
            token=token,
            base_url=self.settings.forge_url,
        )
        result = facade.fold(sequence, model=self.settings.biohub_model)
        validate_structure_text(result.structure_text, result.structure_format)
        return PredictedStructure(
            query_id=query_id,
            structure_format=result.structure_format,
            structure_text=result.structure_text,
            mean_plddt=result.mean_plddt,
            model=result.model,
            model_version=result.model_version,
            source_url=self.settings.forge_url,
        )

    def _biohub_token(self) -> str:
        return resolve_credential(
            self.settings.forge_token,
            ("GODSGATE_BIOHUB_API_TOKEN", "GODSGATE_ESM_FORGE_TOKEN"),
        )

def parse_predicted_structure(text: str, *, query_id: str = "query", model: str = "PredictedStructure") -> PredictedStructure:
    try:
        payload = json.loads(str(text or "").strip())
    except Exception:
        payload = {}
    if isinstance(payload, dict):
        structure_text = str(payload.get("structure_text") or payload.get("structure") or payload.get("pdb") or payload.get("mmcif") or "")
        if structure_text:
            plddt = _to_float(payload.get("mean_plddt") or payload.get("plddt") or payload.get("confidence"))
            if plddt is not None and plddt > 1.0:
                plddt = plddt / 100.0
            return PredictedStructure(
                query_id=query_id,
                structure_format=str(payload.get("structure_format") or payload.get("format") or "mmcif"),
                structure_text=structure_text,
                mean_plddt=plddt,
                model=str(payload.get("model") or model),
                model_version=str(payload.get("model_version") or ""),
                source_url=str(payload.get("source_url") or ""),
            )
    if str(text or "").strip():
        return PredictedStructure(query_id=query_id, structure_format="mmcif", structure_text=str(text), mean_plddt=None, model=model)
    raise ModelServiceNotFoundError(f"{model} produced no parseable structure.")


def _validate_protein_sequence(sequence: str) -> str:
    normalized = normalize_sequence(sequence)
    if not normalized:
        raise ValueError("protein sequence is required.")
    if any(char not in "ABCDEFGHIKLMNPQRSTVWXYZJUO*" for char in normalized):
        raise ValueError("protein sequence contains unsupported characters.")
    return normalized


def _to_float(value: object) -> float | None:
    try:
        if value in (None, ""):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None
