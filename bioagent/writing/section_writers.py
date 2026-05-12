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
        lines = [f"## {section.name}", ""]
        lines.append(section.purpose)
        lines.append("")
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
        if section.name == "Methods":
            lines.extend(
                [
                    "",
                    "The workflow prioritized online literature and database retrieval before deciding whether sequence-level execution was necessary.",
                    f"Pipeline-needed decision: {pipeline_decision.get('reason', 'not recorded')}",
                ]
            )
        if section.name == "Results" and figure_paths:
            lines.extend(["", "Generated artifacts:", *[f"- {item}" for item in figure_paths]])
        if section.name == "Conclusion":
            lines.extend(
                [
                    "",
                    f"In summary, the evidence assembled for {plan.central_question} supports a structured manuscript output while preserving explicit limitations.",
                ]
            )
        drafts.append(
            SectionDraft(
                section_name=section.name,
                content="\n".join(lines).strip() + "\n",
                citations=sorted(cited_sources),
                claim_ids=used_claims,
            )
        )
    return drafts
