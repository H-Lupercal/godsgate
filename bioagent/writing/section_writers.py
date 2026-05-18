from __future__ import annotations

from collections import defaultdict

from bioagent.models import ClaimRecord, ManuscriptPlan, ResearchPlan, SectionDraft, SourceRecord


def draft_sections(
    plan: ResearchPlan,
    manuscript_plan: ManuscriptPlan,
    claims: list[ClaimRecord],
    sources: list[SourceRecord],
    pipeline_decision: dict[str, object],
    figure_paths: list[str] | None = None,
) -> list[SectionDraft]:
    claims_by_id = {claim.claim_id: claim for claim in claims}
    source_lookup = {source.source_id: source for source in sources}
    drafts: list[SectionDraft] = []
    figure_paths = figure_paths or []
    for section in manuscript_plan.sections:
        lines = [f"## {section.name}", "", section.purpose, ""]
        cited_sources: set[str] = set()
        used_claims: list[str] = []
        for claim_id in section.required_claims:
            claim = claims_by_id.get(claim_id)
            if not claim:
                continue
            citation_labels = []
            for source_id in claim.supporting_sources:
                source = source_lookup.get(source_id)
                if source:
                    citation_labels.append(source.source_id)
                    cited_sources.add(source.source_id)
            suffix = f" [{', '.join(citation_labels)}]" if citation_labels else ""
            lines.append(f"- {claim.claim}{suffix}")
            used_claims.append(claim.claim_id)
        if section.required_evidence:
            lines.extend(["", "Required evidence:", *[f"- {item}" for item in section.required_evidence]])
        if section.required_citations:
            lines.extend(["", "Citations routed to this section:", *[f"- {item}" for item in section.required_citations]])
        lines.extend(_section_specific_lines(section.name, plan.central_question, pipeline_decision, figure_paths, section.missing_information))
        drafts.append(
            SectionDraft(
                section_name=section.name,
                content="\n".join(lines).strip() + "\n",
                citations=sorted(cited_sources),
                claim_ids=used_claims,
            )
        )
    return drafts


def _section_specific_lines(
    section_name: str,
    question: str,
    pipeline_decision: dict[str, object],
    figure_paths: list[str],
    missing_information: list[str],
) -> list[str]:
    lines: list[str] = []
    if section_name == "Introduction":
        lines.extend(["", f"This section narrows the framing to the supported research question: {question}."])
    elif section_name == "Methods":
        branch = str(pipeline_decision.get("branch", "literature_only"))
        executable = bool(pipeline_decision.get("executable", False))
        lines.extend(
            [
                "",
                "The workflow prioritized online literature and routed database retrieval before selecting an analysis branch.",
                f"Execution branch: {branch}",
                f"Executable analysis available: {'yes' if executable else 'no'}",
                f"Pipeline-needed decision: {pipeline_decision.get('reason', 'not recorded')}",
            ]
        )
    elif section_name == "Results":
        if figure_paths:
            lines.extend(["", "Generated artifacts:", *[f"- {item}" for item in figure_paths]])
        lines.append("Reported results are constrained to the evidence and tool outputs captured in this run.")
    elif section_name == "Discussion":
        lines.extend(["", "Conflicting or lower-trust evidence is preserved explicitly and should inform the caution level of the discussion."])
    elif section_name == "Conclusion":
        lines.extend(
            [
                "",
                f"In summary, the evidence assembled for {question} supports a structured manuscript output while preserving explicit limitations and next-step uncertainty.",
            ]
        )
    if missing_information:
        lines.extend(["", "Missing information or review notes:", *[f"- {item}" for item in missing_information]])
    return lines
