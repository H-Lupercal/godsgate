from __future__ import annotations

from bioagent.models import ResearchPlan
from bioagent.pipeline.input_parser import parse_input


def build_research_plan(
    topic: str,
    *,
    target_length: str = "standard",
    style_name: str = "final_research_paper",
    online_first: bool = True,
    allow_code_generation: bool = False,
) -> ResearchPlan:
    normalized = " ".join(topic.split())
    lowered = normalized.lower()
    paper_type = "review_style_paper"
    required_evidence = ["literature_background", "citations", "limitations"]
    hypothesis = f"The available evidence around '{normalized}' supports a focused research manuscript."
    try:
        parsed = parse_input(normalized)
    except Exception:
        parsed = None
    if (
        (parsed is not None and parsed.sequence is not None)
        or (parsed is not None and parsed.kind.value == "accession")
        or (parsed is not None and parsed.kind.value == "gene_symbol" and " " not in normalized)
        or any(token in lowered for token in ("sequence", "accession", "protein", "gene", "lncrna", "transcript"))
    ):
        paper_type = "computational_bioinformatics_research_paper"
        required_evidence = [
            "literature_background",
            "database_evidence",
            "pipeline_decision",
            "comparison_to_prior_work",
            "citations",
            "limitations",
        ]
        hypothesis = (
            f"Integrated literature and database evidence can be synthesized into a credible computational "
            f"paper about {normalized}."
        )
    return ResearchPlan(
        paper_type=paper_type,
        central_question=normalized,
        hypothesis=hypothesis,
        required_evidence=required_evidence,
        expected_outputs=[
            "final paper",
            "evidence library",
            "figures and tables",
            "supplement",
            "validation report",
        ],
        target_length=target_length,
        style_name=style_name,
        online_first=online_first,
        allow_code_generation=allow_code_generation,
    )
