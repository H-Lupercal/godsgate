from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import json
import shutil
import subprocess
import tempfile
import warnings

from bioagent.config import StructurePredictionSettings
from bioagent.integrations.alphafold import validate_structure_text
from bioagent.integrations.biohub import BiohubFacade
from bioagent.integrations.bionemo_nim import BioNeMoClient
from bioagent.integrations.local_models import LocalModelUnavailableError, gpu_available, paths_present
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
            weights_present = paths_present(self.settings.esmfold_weights_dir)
        elif backend == "colabfold":
            weights_present = bool(shutil.which(self.settings.colabfold_bin)) and bool(str(self.settings.colabfold_msa or "").strip())
        else:
            return False, "unsupported_backend"
        if not self.settings.enabled:
            return False, "disabled"
        if not weights_present:
            return False, "weights_missing"
        if not self.settings.license_accepted:
            return False, "license_not_accepted"
        if self.settings.needs_gpu and not gpu_available():
            return False, "gpu_unavailable"
        return True, None

    def predict_structure(self, sequence: str, query_id: str = "query") -> PredictedStructure:
        normalized = _validate_protein_sequence(sequence)
        backend = self._backend()
        if backend == "biohub_structure":
            return self._predict_biohub_structure(normalized, query_id)
        if backend == "openfold3_nim":
            if not self.bionemo:
                raise ModelServiceRequestError("OpenFold3 NIM backend is not configured.")
            return self.bionemo.fold(normalized, query_id=query_id)
        self._ensure_local()
        if backend == "colabfold":
            return self._predict_colabfold(normalized, query_id)
        if backend == "esmfold_local":
            return self._predict_esmfold_local(normalized, query_id)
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

    def _ensure_local(self) -> None:
        ready, blocker = self.readiness()
        if ready:
            return
        raise LocalModelUnavailableError(
            f"Structure prediction backend is unavailable ({blocker}). Configure credentials, weights, license, and GPU as required.",
            blocker=str(blocker or "weights_missing"),
        )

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

    def _predict_esmfold_local(self, sequence: str, query_id: str) -> PredictedStructure:
        with tempfile.TemporaryDirectory(prefix="bioagent-esmfold-") as tempdir:
            fasta = Path(tempdir) / "query.fasta"
            out = Path(tempdir) / "structure.json"
            fasta.write_text(f">{query_id}\n{sequence}\n", encoding="utf-8")
            command = ["python3", "-m", "esmfold", "--weights", self.settings.esmfold_weights_dir, "--fasta", str(fasta), "--output", str(out)]
            try:
                subprocess.run(command, check=True, capture_output=True, text=True, timeout=self.settings.timeout_seconds)
            except subprocess.SubprocessError as exc:
                raise ModelServiceRequestError(f"ESMFold local prediction failed: {exc}") from exc
            if not out.exists():
                raise ModelServiceNotFoundError("ESMFold local prediction produced no structure artifact.")
            return parse_predicted_structure(out.read_text(encoding="utf-8"), query_id=query_id, model="ESMFold2")

    def _predict_colabfold(self, sequence: str, query_id: str) -> PredictedStructure:
        with tempfile.TemporaryDirectory(prefix="bioagent-colabfold-") as tempdir:
            root = Path(tempdir)
            fasta = root / "query.fasta"
            out_dir = root / "out"
            fasta.write_text(f">{query_id}\n{sequence}\n", encoding="utf-8")
            command = [self.settings.colabfold_bin, str(fasta), str(out_dir)]
            try:
                subprocess.run(command, check=True, capture_output=True, text=True, timeout=self.settings.timeout_seconds)
            except FileNotFoundError as exc:
                raise LocalModelUnavailableError("ColabFold binary is not installed.", blocker="weights_missing") from exc
            except subprocess.SubprocessError as exc:
                raise ModelServiceRequestError(f"ColabFold prediction failed: {exc}") from exc
            candidates = list(out_dir.glob("*.cif")) + list(out_dir.glob("*.pdb"))
            if not candidates:
                raise ModelServiceNotFoundError("ColabFold produced no PDB/mmCIF structure.")
            path = candidates[0]
            fmt = "pdb" if path.suffix.lower() == ".pdb" else "mmcif"
            return PredictedStructure(query_id=query_id, structure_format=fmt, structure_text=path.read_text(encoding="utf-8"), mean_plddt=None, model="ColabFold")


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
