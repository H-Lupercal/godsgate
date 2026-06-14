from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


ALLOWED_PAPER_TYPES = {
    "original_research",
    "novel_synthesis_preprint",
    "literature_review",
    "evidence_report",
    "database_review",
    "feasibility_or_review_plan",
    "analysis_report",
}

ALLOWED_NOVELTY_STATUSES = {
    "novel",
    "established_known_topic",
    "review_only",
    "unknown",
    "not_applicable",
}

ALLOWED_REQUIRED_GATES = {
    "intent_classification_complete",
    "resolved_evidence_present",
    "claims_supported",
    "citations_valid",
    "methods_complete",
    "results_consistent",
    "limitations_present",
    "reproducibility_complete",
    "style_within_range",
    "novelty_supported",
    "docx_pdf_converter_available",
}

_BASE_EVIDENCE_GATES = [
    "intent_classification_complete",
    "resolved_evidence_present",
    "claims_supported",
    "citations_valid",
    "methods_complete",
    "limitations_present",
    "reproducibility_complete",
    "style_within_range",
]

REQUIRED_GATES_BY_PAPER_TYPE = {
    "original_research": _BASE_EVIDENCE_GATES + ["results_consistent"],
    "novel_synthesis_preprint": _BASE_EVIDENCE_GATES + ["results_consistent"],
    "analysis_report": _BASE_EVIDENCE_GATES + ["results_consistent"],
    "literature_review": list(_BASE_EVIDENCE_GATES),
    "evidence_report": list(_BASE_EVIDENCE_GATES),
    "database_review": list(_BASE_EVIDENCE_GATES),
    "feasibility_or_review_plan": [
        "intent_classification_complete",
        "claims_supported",
        "citations_valid",
        "limitations_present",
        "style_within_range",
    ],
}

DEFAULT_REVIEW_GATES = list(_BASE_EVIDENCE_GATES)

DEFAULT_NOVELTY_GATES = DEFAULT_REVIEW_GATES + ["novelty_supported"]


def gates_for_paper_type(paper_type: str, *, novelty_required: bool) -> list[str]:
    gates = REQUIRED_GATES_BY_PAPER_TYPE.get(paper_type, _BASE_EVIDENCE_GATES)
    unknown_gates = [gate for gate in gates if gate not in ALLOWED_REQUIRED_GATES]
    if unknown_gates:
        raise IntentContractError(f"unknown required_gates: {', '.join(unknown_gates)}")
    return _normalize_required_gates(list(gates), novelty_required=novelty_required)


class IntentContractError(ValueError):
    pass


@dataclass(frozen=True)
class ManuscriptIntentContract:
    paper_type: str
    novelty_status: str
    novelty_required: bool
    should_execute_pipeline: bool
    required_gates: list[str]
    classification_queries: list[str] = field(default_factory=list)
    rationale: str = ""
    classifier: str = "hermes"
    classification_status: str = "classified"
    blocking_issues: list[str] = field(default_factory=list)
    schema_version: str = "manuscript_intent_contract/v1"
    confidence: float | None = None
    raw_contract: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_payload(cls, payload: dict[str, Any], *, classifier: str = "hermes", classification_status: str = "classified") -> "ManuscriptIntentContract":
        if not isinstance(payload, dict):
            raise IntentContractError("intent contract payload must be an object")
        paper_type = _required_string(payload, "paper_type")
        if paper_type not in ALLOWED_PAPER_TYPES:
            raise IntentContractError(f"paper_type must be one of {sorted(ALLOWED_PAPER_TYPES)}")
        novelty_status = _required_string(payload, "novelty_status")
        if novelty_status not in ALLOWED_NOVELTY_STATUSES:
            raise IntentContractError(f"novelty_status must be one of {sorted(ALLOWED_NOVELTY_STATUSES)}")
        novelty_required = _required_bool(payload, "novelty_required")
        should_execute_pipeline = _required_bool(payload, "should_execute_pipeline")
        required_gates = gates_for_paper_type(paper_type, novelty_required=novelty_required)
        classification_queries = _string_list(payload.get("classification_queries", []), "classification_queries")
        rationale = str(payload.get("rationale", "") or "").strip()
        confidence = _optional_float(payload.get("confidence"))
        blocking_issues = _string_list(payload.get("blocking_issues", []), "blocking_issues")
        return cls(
            paper_type=paper_type,
            novelty_status=novelty_status,
            novelty_required=novelty_required,
            should_execute_pipeline=should_execute_pipeline,
            required_gates=required_gates,
            classification_queries=classification_queries,
            rationale=rationale,
            classifier=classifier,
            classification_status=classification_status,
            blocking_issues=blocking_issues,
            confidence=confidence,
            raw_contract=dict(payload),
        )

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "ManuscriptIntentContract":
        if not isinstance(payload, dict):
            raise IntentContractError("serialized intent contract must be an object")
        return cls(
            paper_type=_required_string(payload, "paper_type"),
            novelty_status=_required_string(payload, "novelty_status"),
            novelty_required=_required_bool(payload, "novelty_required"),
            should_execute_pipeline=_required_bool(payload, "should_execute_pipeline"),
            required_gates=_string_list(payload.get("required_gates", []), "required_gates"),
            classification_queries=_string_list(payload.get("classification_queries", []), "classification_queries"),
            rationale=str(payload.get("rationale", "") or ""),
            classifier=str(payload.get("classifier", "hermes") or "hermes"),
            classification_status=str(payload.get("classification_status", "classified") or "classified"),
            blocking_issues=_string_list(payload.get("blocking_issues", []), "blocking_issues"),
            schema_version=str(payload.get("schema_version", "manuscript_intent_contract/v1") or "manuscript_intent_contract/v1"),
            confidence=_optional_float(payload.get("confidence")),
            raw_contract=dict(payload.get("raw_contract", {}) or {}),
        )

    @classmethod
    def unavailable(cls, reason: str = "hermes_required_unavailable") -> "ManuscriptIntentContract":
        return cls(
            paper_type="feasibility_or_review_plan",
            novelty_status="unknown",
            novelty_required=False,
            should_execute_pipeline=False,
            required_gates=["intent_classification_complete"],
            rationale="Hermes manuscript intent classification was required but unavailable.",
            classification_status="unavailable",
            blocking_issues=[reason],
        )

    @classmethod
    def invalid(cls, errors: list[str], *, raw_payload: dict[str, Any] | None = None) -> "ManuscriptIntentContract":
        return cls(
            paper_type="feasibility_or_review_plan",
            novelty_status="unknown",
            novelty_required=False,
            should_execute_pipeline=False,
            required_gates=["intent_classification_complete"],
            rationale="Hermes returned an invalid manuscript intent contract.",
            classification_status="invalid",
            blocking_issues=["hermes_intent_classification_invalid", *errors],
            raw_contract=dict(raw_payload or {}),
        )

    @property
    def blocks_manuscript(self) -> bool:
        return self.classification_status in {"unavailable", "invalid"} or any(str(item).startswith("hermes_intent_classification_") for item in self.blocking_issues)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "paper_type": self.paper_type,
            "novelty_status": self.novelty_status,
            "novelty_required": self.novelty_required,
            "should_execute_pipeline": self.should_execute_pipeline,
            "required_gates": list(self.required_gates),
            "classification_queries": list(self.classification_queries),
            "rationale": self.rationale,
            "classifier": self.classifier,
            "classification_status": self.classification_status,
            "blocking_issues": list(self.blocking_issues),
            "confidence": self.confidence,
            "raw_contract": dict(self.raw_contract),
        }


def parse_hermes_intent_contract(payload: dict[str, Any] | None) -> ManuscriptIntentContract:
    try:
        if not isinstance(payload, dict):
            raise IntentContractError("Hermes did not return an object")
        return ManuscriptIntentContract.from_payload(payload, classifier="hermes", classification_status="classified")
    except IntentContractError as exc:
        return ManuscriptIntentContract.invalid([str(exc)], raw_payload=payload if isinstance(payload, dict) else None)


def required_gates_for_contract(contract: ManuscriptIntentContract | None) -> list[str] | None:
    if contract is None:
        return None
    return list(contract.required_gates)


def novelty_mode_for_contract(contract: ManuscriptIntentContract | None, fallback: object | None = "synthesis") -> str:
    if contract is not None and not contract.novelty_required:
        return "off"
    return str(fallback or "synthesis")


def _required_string(payload: dict[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise IntentContractError(f"{key} must be a non-empty string")
    return value.strip()


def _required_bool(payload: dict[str, Any], key: str) -> bool:
    value = payload.get(key)
    if not isinstance(value, bool):
        raise IntentContractError(f"{key} must be a boolean")
    return value


def _string_list(value: object, field_name: str) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        raise IntentContractError(f"{field_name} must be a list of strings")
    if not isinstance(value, list):
        raise IntentContractError(f"{field_name} must be a list of strings")
    items: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise IntentContractError(f"{field_name} must contain only non-empty strings")
        text = item.strip()
        if text not in items:
            items.append(text)
    return items


def _optional_float(value: object) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        raise IntentContractError("confidence must be numeric")


def _normalize_required_gates(required_gates: list[str], *, novelty_required: bool) -> list[str]:
    gates = list(dict.fromkeys(required_gates))
    if novelty_required and "novelty_supported" not in gates:
        gates.append("novelty_supported")
    if not novelty_required:
        gates = [gate for gate in gates if gate != "novelty_supported"]
    return gates
