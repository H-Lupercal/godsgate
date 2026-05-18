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
    analysis_summary: dict[str, object] | None = None,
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
        lines.extend(_section_specific_lines(section.name, plan.central_question, pipeline_decision, figure_paths, section.missing_information, analysis_summary))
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
    analysis_summary: dict[str, object] | None,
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
        provenance = dict((analysis_summary or {}).get("methods_provenance", {}) or {})
        if provenance:
            lines.extend(
                [
                    "",
                    "Bulk RNA-seq execution details:",
                    f"- Count matrix: {((provenance.get('input_files') or {}).get('count_matrix_path', 'not recorded'))}",
                    f"- Sample sheet: {((provenance.get('input_files') or {}).get('sample_sheet_path', 'not recorded'))}",
                    f"- Selected Galaxy server: {provenance.get('selected_server', 'not recorded')}",
                    f"- Workflow ID: {provenance.get('workflow_id', 'not recorded')}",
                    f"- Workflow selection mode: {provenance.get('workflow_selection_mode', 'not recorded')}",
                    f"- Gene identifier type: {provenance.get('gene_identifier_type', 'not recorded')}",
                    f"- Contrasts: {', '.join(item.get('name', '') for item in list(provenance.get('contrasts', []) or [])) or 'none'}",
                ]
            )
    elif section_name == "Results":
        if analysis_summary:
            de_summary = dict((analysis_summary or {}).get("differential_expression", {}) or {})
            enrichment = dict((analysis_summary or {}).get("enrichment", {}) or {})
            for contrast in list(de_summary.get("contrasts", []) or [])[:2]:
                top_genes = [str(item.get("gene_id", "")) for item in list(contrast.get("top_genes", []) or [])[:5]]
                lines.extend(
                    [
                        "",
                        f"Contrast {contrast.get('contrast_name', 'unknown')} identified ranked differential signals, including {', '.join(item for item in top_genes if item) or 'no genes recorded'}.",
                        f"Upregulated gene count thresholded at |log2FC| >= 1: {contrast.get('upregulated_gene_count', 0)} up and {contrast.get('downregulated_gene_count', 0)} down.",
                    ]
                )
            for contrast in list(enrichment.get("contrasts", []) or [])[:2]:
                themes = [str(item.get("theme", "")) for item in list(contrast.get("themes", []) or [])[:3] if item.get("theme")]
                if themes:
                    lines.append(f"Enrichment-style theme aggregation for {contrast.get('contrast_name', 'unknown')} highlighted: {', '.join(themes)}.")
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
