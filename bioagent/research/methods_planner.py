from __future__ import annotations

from bioagent.models import ResearchPlan
from bioagent.pipeline.input_parser import parse_input


def decide_pipeline_need(raw_input: str, plan: ResearchPlan) -> dict[str, object]:
    try:
        parsed = parse_input(raw_input)
    except Exception:
        return {
            "needs_pipeline": False,
            "reason": "Input is better treated as a natural-language topic, so the workflow remains online-first.",
            "parsed_kind": "topic",
            "sequence_type": "UNKNOWN",
        }
    looks_like_single_symbol = parsed.kind.value == "gene_symbol" and " " not in raw_input.strip()
    needs_pipeline = parsed.sequence is not None or parsed.kind.value == "accession" or looks_like_single_symbol
    if "review" in plan.paper_type and parsed.sequence is None and parsed.kind.value != "accession":
        needs_pipeline = False
    reason = (
        "Input looks sequence-oriented, so the workflow should consider existing Godsgate analysis steps."
        if needs_pipeline
        else "Online literature and database evidence are sufficient for the current topic."
    )
    return {
        "needs_pipeline": needs_pipeline,
        "reason": reason,
        "parsed_kind": parsed.kind.value,
        "sequence_type": parsed.sequence_type.value,
    }
