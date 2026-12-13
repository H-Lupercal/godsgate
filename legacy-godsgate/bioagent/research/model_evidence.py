from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import json
import math
from pathlib import Path
from typing import Any

from bioagent.models import SourceRecord, to_jsonable


class ClaimTier(str, Enum):
    OBSERVED = "observed"
    PREDICTED_HIGH = "predicted_high"
    PREDICTED_LOW = "predicted_low"
    HYPOTHESIS = "hypothesis"


HYPOTHESIS_ONLY_TOOLS = frozenset(
    {
        "embed_protein_sequence",
        "design_protein_backbone",
        "design_protein_sequence",
        "dock_ligand",
    }
)


@dataclass
class TierPolicy:
    high_classes: frozenset[str] = frozenset()
    low_classes: frozenset[str] = frozenset()
    high_score_min: float | None = None
    low_score_max: float | None = None


@dataclass
class ModelEvidenceRecord:
    model: str
    model_version: str
    tool: str
    input_ref: dict[str, Any]
    prediction: dict[str, Any]
    confidence_name: str
    confidence_value: float | None
    calibration_class: str
    claim_tier: str
    provenance: dict[str, Any]
    warnings: list[str] = field(default_factory=list)
    blockers: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return to_jsonable(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "ModelEvidenceRecord":
        return cls(
            model=str(raw.get("model", "")),
            model_version=str(raw.get("model_version", "")),
            tool=str(raw.get("tool", "")),
            input_ref=dict(raw.get("input_ref", {}) or {}),
            prediction=dict(raw.get("prediction", {}) or {}),
            confidence_name=str(raw.get("confidence_name", "")),
            confidence_value=None if raw.get("confidence_value") is None else float(raw.get("confidence_value")),
            calibration_class=str(raw.get("calibration_class", "")),
            claim_tier=str(raw.get("claim_tier", "")),
            provenance=dict(raw.get("provenance", {}) or {}),
            warnings=list(raw.get("warnings", []) or []),
            blockers=list(raw.get("blockers", []) or []),
        )

    def to_source_record(self) -> SourceRecord:
        source_url = str(self.provenance.get("source_url") or "")
        access_date = self.provenance.get("access_date")
        dataset_version = str(self.provenance.get("dataset_version") or self.model_version or "")
        variant = self.input_ref.get("protein_variant") or self.prediction.get("protein_variant") or ""
        accession = self.input_ref.get("uniprot_accession") or self.prediction.get("uniprot_accession") or ""
        notes = (
            f"{self.model} prediction for {accession} {variant}: "
            f"{self.calibration_class or 'uncalibrated'}"
        )
        if self.confidence_value is not None:
            notes += f" ({self.confidence_name}={self.confidence_value})."
        else:
            notes += "."
        notes += " This is predicted, not observed evidence, and is not for clinical diagnosis or treatment."
        caveat = str(self.provenance.get("caveat") or self.prediction.get("caveat") or "").strip()
        if caveat:
            notes += f" {caveat}"
        source_id = ":".join(
            item
            for item in [
                "model_prediction",
                self.model.lower().replace(" ", "_"),
                self.tool,
                str(accession),
                str(variant),
            ]
            if item
        )
        return SourceRecord(
            source_id=source_id,
            url=source_url,
            title=f"{self.model} model prediction",
            source_type="model_prediction",
            trust_score=0.0,
            notes=notes,
            source_tier="Model Prediction",
            provider=self.model,
            database_name=self.model,
            evidence_level="predicted",
            retrieved_at=str(access_date) if access_date else None,
            version=self.model_version or dataset_version or None,
            metadata={"model_evidence": self.to_dict()},
        )


def gate_model_claim(
    *, confidence_value: float | None, calibration_class: str, policy: TierPolicy
) -> tuple[ClaimTier, list[str], list[str]]:
    blockers: list[str] = []
    warnings: list[str] = []
    normalized_class = str(calibration_class or "").strip()

    if confidence_value is not None and not math.isfinite(confidence_value):
        raise ValueError("model confidence must be finite")

    if normalized_class in policy.high_classes:
        return ClaimTier.PREDICTED_HIGH, blockers, warnings
    if normalized_class in policy.low_classes:
        return ClaimTier.PREDICTED_LOW, blockers, warnings

    if normalized_class:
        warnings.append(f"unrecognized_calibration_class:{normalized_class}")
        return ClaimTier.PREDICTED_LOW, blockers, warnings

    if confidence_value is None:
        blockers.append("model_confidence_missing")
        return ClaimTier.HYPOTHESIS, blockers, warnings

    if policy.high_score_min is not None and confidence_value >= policy.high_score_min:
        return ClaimTier.PREDICTED_HIGH, blockers, warnings
    if policy.low_score_max is not None and 0 < confidence_value <= policy.low_score_max:
        return ClaimTier.PREDICTED_LOW, blockers, warnings
    return ClaimTier.HYPOTHESIS, blockers, warnings


def build_model_evidence(
    *,
    model: str,
    model_version: str,
    tool: str,
    input_ref: dict[str, Any],
    prediction: dict[str, Any],
    confidence_name: str,
    confidence_value: float | None,
    calibration_class: str,
    provenance: dict[str, Any],
    policy: TierPolicy,
) -> ModelEvidenceRecord:
    tier, blockers, warnings = gate_model_claim(
        confidence_value=confidence_value,
        calibration_class=calibration_class,
        policy=policy,
    )
    if tool in HYPOTHESIS_ONLY_TOOLS:
        tier = ClaimTier.HYPOTHESIS
    record = ModelEvidenceRecord(
        model=model,
        model_version=model_version,
        tool=tool,
        input_ref=dict(input_ref),
        prediction=dict(prediction),
        confidence_name=confidence_name,
        confidence_value=confidence_value,
        calibration_class=calibration_class,
        claim_tier=tier.value,
        provenance=dict(provenance),
        warnings=warnings,
        blockers=blockers,
    )
    validate_model_evidence(record)
    return record


def validate_model_evidence(record: ModelEvidenceRecord) -> None:
    if not str(record.model).strip():
        raise ValueError("model evidence requires a non-empty model")
    if not str(record.tool).strip():
        raise ValueError("model evidence requires a non-empty tool")
    if record.claim_tier == ClaimTier.OBSERVED.value:
        raise ValueError("model evidence cannot use the observed claim tier")
    if record.claim_tier not in {tier.value for tier in ClaimTier}:
        raise ValueError(f"unknown model evidence claim tier: {record.claim_tier}")
    if record.confidence_value is not None and not math.isfinite(record.confidence_value):
        raise ValueError("model confidence must be finite")
    for key in ("backend", "input_hash", "executed_at"):
        if not str(record.provenance.get(key) or "").strip():
            raise ValueError(f"model evidence provenance requires {key}")


def write_model_evidence_artifact(records: list[ModelEvidenceRecord], analysis_dir: str | Path) -> str:
    target_dir = Path(analysis_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / "model_evidence.json"
    payload = [record.to_dict() for record in records]
    path.write_text(json.dumps(to_jsonable(payload), indent=2), encoding="utf-8")
    return str(path)
