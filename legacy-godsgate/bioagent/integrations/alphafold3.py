from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
import re

from bioagent.config import AlphaFold3Settings
from bioagent.execution_policy import (
    require_hosted_gateway,
    require_model_enabled,
    require_model_license,
)
from bioagent.integrations.alphafold import validate_structure_text
from bioagent.integrations.model_service import (
    CapabilityReadiness,
    ModelBlocker,
    ModelServiceRequestError,
    readiness_ready,
)
from bioagent.integrations.modal_gateway import ModalGatewayClient
from bioagent.models import ComplexPrediction


@dataclass
class AlphaFold3Client:
    settings: AlphaFold3Settings
    gateway: ModalGatewayClient | None = None

    def available(self) -> bool:
        return readiness_ready(self.readiness())

    def readiness(self) -> CapabilityReadiness | tuple[bool, str | None]:
        if not self.settings.enabled:
            return False, ModelBlocker.DISABLED.value
        if not (self.settings.weights_terms_accepted and self.settings.non_commercial_ack):
            return False, ModelBlocker.LICENSE_NOT_ACCEPTED.value
        if not _valid_seeds(self.settings.model_seeds):
            return False, ModelBlocker.OUTPUT_INVALID.value
        if self.gateway is None:
            return False, ModelBlocker.MANAGED_ENDPOINT_MISSING.value
        return self.gateway.operation_readiness("alphafold3")

    def predict_complex(
        self,
        components: list[dict],
        query_id: str = "complex",
    ) -> ComplexPrediction:
        require_model_enabled(self.settings.enabled, operation="alphafold3")
        require_model_license(
            self.settings.weights_terms_accepted
            and self.settings.non_commercial_ack,
            operation="alphafold3",
        )
        payload = build_alphafold3_input(
            components,
            query_id,
            self.settings.model_seeds,
        )
        gateway = require_hosted_gateway("alphafold3", self.gateway)
        output = gateway.execute(
            "alphafold3",
            {"input": payload, "components": [dict(item) for item in components]},
        )
        structure_text = str(output.get("structure_text") or output.get("structure") or "")
        structure_format = str(output.get("structure_format") or "mmcif").lower()
        validate_structure_text(structure_text, structure_format)
        return ComplexPrediction(
            query_id=str(payload["name"]),
            structure_format=structure_format,
            structure_text=structure_text,
            mean_confidence=_finite_float(output.get("mean_confidence")),
            affinity_pred_value=None,
            affinity_probability_binary=None,
            components=[dict(item) for item in components],
            model=str(output.get("model") or "AlphaFold 3"),
            model_version=str(output.get("model_version") or "input-v4"),
            source_url=str(
                output.get("source_url")
                or getattr(getattr(gateway, "settings", None), "base_url", "")
            ),
        )


def build_alphafold3_input(
    components: list[dict],
    query_id: str,
    seeds: list[int],
) -> dict:
    if not components:
        raise ValueError("AlphaFold 3 requires at least one molecular component.")
    if not _valid_seeds(seeds):
        raise ValueError("AlphaFold 3 model seeds must be non-negative integers.")
    name = _safe_name(query_id)
    sequences: list[dict] = []
    seen_ids: set[str] = set()
    allowed = {"id", "type", "molecule_type", "sequence", "smiles", "ccd", "ccd_codes"}
    for raw in components:
        component = dict(raw)
        extra = set(component) - allowed
        if extra:
            raise ValueError(
                "AlphaFold 3 component contains unsupported fields: "
                + ", ".join(sorted(extra))
            )
        component_id = str(component.get("id") or "").strip().upper()
        if not re.fullmatch(r"[A-Z]+", component_id) or component_id in seen_ids:
            raise ValueError("AlphaFold 3 component IDs must be unique uppercase letters.")
        seen_ids.add(component_id)
        kind = str(
            component.get("type") or component.get("molecule_type") or ""
        ).strip().lower()
        if not kind:
            kind = "ligand" if component.get("smiles") or component.get("ccd") else "protein"
        if kind in {"protein", "rna", "dna"}:
            sequence = str(component.get("sequence") or "").strip().upper()
            alphabet = {
                "protein": r"[ACDEFGHIKLMNPQRSTVWY]+",
                "rna": r"[ACGU]+",
                "dna": r"[ACGT]+",
            }[kind]
            if not re.fullmatch(alphabet, sequence):
                raise ValueError(f"AlphaFold 3 {kind} sequence is missing or invalid.")
            sequences.append({kind: {"id": component_id, "sequence": sequence}})
            continue
        if kind not in {"ligand", "ion"}:
            raise ValueError(f"Unsupported AlphaFold 3 component type '{kind}'.")
        smiles = str(component.get("smiles") or "").strip()
        ccd_value = component.get("ccd_codes") or component.get("ccd")
        if smiles and ccd_value:
            raise ValueError("AlphaFold 3 ligands cannot contain both SMILES and CCD codes.")
        ligand: dict[str, object] = {"id": component_id}
        if smiles:
            ligand["smiles"] = smiles
        else:
            if isinstance(ccd_value, list):
                codes = [str(item).strip().upper() for item in ccd_value if str(item).strip()]
            else:
                codes = [str(ccd_value or "").strip().upper()]
            if not codes or not all(re.fullmatch(r"[A-Z0-9-]+", code) for code in codes):
                raise ValueError("AlphaFold 3 ligand/ion requires valid CCD codes or SMILES.")
            ligand["ccdCodes"] = codes
        sequences.append({"ligand": ligand})
    return {
        "name": name,
        "modelSeeds": [int(seed) for seed in seeds],
        "sequences": sequences,
        "dialect": "alphafold3",
        "version": 4,
    }


def parse_alphafold3_output(
    path: str | Path,
    *,
    query_id: str,
    components: list[dict],
) -> ComplexPrediction:
    root = Path(path)
    candidates: list[tuple[float, Path, dict]] = []
    for summary_path in sorted(root.rglob("summary_confidences.json")):
        try:
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(summary, dict):
            continue
        ranking = _finite_float(summary.get("ranking_score"))
        if ranking is None:
            continue
        structure_paths = sorted(summary_path.parent.glob("*.cif"))
        if not structure_paths:
            structure_paths = sorted(summary_path.parent.glob("*.pdb"))
        if structure_paths:
            candidates.append((ranking, structure_paths[0], summary))
    if not candidates:
        raise ModelServiceRequestError(
            "AlphaFold 3 produced no ranked structure with summary confidence metadata.",
            blocker=ModelBlocker.OUTPUT_MISSING.value,
        )
    ranking, structure_path, _summary = max(candidates, key=lambda item: item[0])
    structure_format = "pdb" if structure_path.suffix.lower() == ".pdb" else "mmcif"
    structure_text = structure_path.read_text(encoding="utf-8")
    validate_structure_text(structure_text, structure_format)
    return ComplexPrediction(
        query_id=query_id,
        structure_format=structure_format,
        structure_text=structure_text,
        mean_confidence=ranking,
        affinity_pred_value=None,
        affinity_probability_binary=None,
        components=[dict(item) for item in components],
        model="AlphaFold 3",
        model_version="input-v4",
        source_url="https://github.com/google-deepmind/alphafold3",
    )


def _valid_seeds(seeds: object) -> bool:
    return bool(
        isinstance(seeds, list)
        and seeds
        and all(isinstance(seed, int) and not isinstance(seed, bool) and seed >= 0 for seed in seeds)
    )


def _safe_name(value: object) -> str:
    name = re.sub(r"[^A-Za-z0-9_-]+", "-", str(value or "").strip()).strip("-")
    return (name or "complex")[:128]


def _finite_float(value: object) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None
