from __future__ import annotations

from pathlib import Path
import json
import html

from bioagent.models import AlignmentSummary, DomainAnnotation, FunctionHypothesis, PipelineState, SequenceRecord, to_jsonable


def write_report(
    state: PipelineState,
    record: SequenceRecord,
    preprocessing: dict[str, object],
    homology: dict[str, object],
    analysis: dict[str, object],
    domains: list[DomainAnnotation],
    inference: FunctionHypothesis,
    alignment: AlignmentSummary | None = None,
    environment_warnings: list[dict[str, str]] | None = None,
    evidence_quality: dict[str, object] | None = None,
    alignment_decision: dict[str, object] | None = None,
    evidence_state: dict[str, object] | None = None,
    evidence_passes: list[dict[str, object]] | None = None,
    contradictions: list[dict[str, object]] | None = None,
    validation_findings: list[dict[str, object]] | None = None,
    inference_quality: dict[str, object] | None = None,
    convergence_status: str | None = None,
    stop_reason: str | None = None,
    provenance: dict[str, object] | None = None,
    readiness_tiers: dict[str, object] | None = None,
    novelty_annotation: dict[str, object] | None = None,
    formats: list[str] | None = None,
) -> dict[str, str]:
    output_dir = Path(state.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    report_payload = {
        "sequence_record": to_jsonable(record),
        "preprocessing": to_jsonable(preprocessing),
        "homology": to_jsonable(homology),
        "analysis": to_jsonable(analysis),
        "domains": to_jsonable(domains),
        "alignment": to_jsonable(alignment),
        "inference": to_jsonable(inference),
        "environment_warnings": to_jsonable(environment_warnings or []),
        "evidence_quality": to_jsonable(evidence_quality or {}),
        "alignment_decision": to_jsonable(alignment_decision or {}),
        "evidence_state": to_jsonable(evidence_state or {}),
        "evidence_passes": to_jsonable(evidence_passes or []),
        "contradictions": to_jsonable(contradictions or []),
        "validation_findings": to_jsonable(validation_findings or []),
        "inference_quality": to_jsonable(inference_quality or {}),
        "provenance": to_jsonable(provenance or {}),
        "readiness_tiers": to_jsonable(readiness_tiers or {}),
        "novelty_annotation": to_jsonable(novelty_annotation or {}),
        "convergence_status": convergence_status,
        "stop_reason": stop_reason,
        "state": to_jsonable(state),
    }

    requested = [item.strip().lower() for item in (formats or ["md", "json"]) if str(item).strip()]
    if not requested:
        requested = ["md", "json"]

    paths: dict[str, str] = {}

    markdown_text = _render_markdown(
        record,
        preprocessing,
        analysis,
        domains,
        inference,
        alignment,
        environment_warnings=environment_warnings,
        evidence_quality=evidence_quality,
        alignment_decision=alignment_decision,
        evidence_state=evidence_state,
        evidence_passes=evidence_passes,
        contradictions=contradictions,
        validation_findings=validation_findings,
        inference_quality=inference_quality,
        convergence_status=convergence_status,
        stop_reason=stop_reason,
        provenance=provenance,
        readiness_tiers=readiness_tiers,
        novelty_annotation=novelty_annotation,
    )
    if "json" in requested:
        json_path = output_dir / "report.json"
        json_path.write_text(json.dumps(report_payload, indent=2), encoding="utf-8")
        paths["json"] = str(json_path)
    if "md" in requested or "markdown" in requested:
        markdown_path = output_dir / "report.md"
        markdown_path.write_text(markdown_text, encoding="utf-8")
        paths["markdown"] = str(markdown_path)
    if "html" in requested:
        html_path = output_dir / "report.html"
        html_path.write_text(_render_html(markdown_text, report_payload), encoding="utf-8")
        paths["html"] = str(html_path)
    if "ipynb" in requested or "notebook" in requested:
        ipynb_path = output_dir / "report.ipynb"
        ipynb_path.write_text(json.dumps(_render_ipynb(markdown_text, report_payload), indent=2), encoding="utf-8")
        paths["ipynb"] = str(ipynb_path)

    # Back-compat: ensure both default keys exist when possible
    if "markdown" not in paths:
        md_path = output_dir / "report.md"
        md_path.write_text(markdown_text, encoding="utf-8")
        paths["markdown"] = str(md_path)
    if "json" not in paths:
        json_path = output_dir / "report.json"
        json_path.write_text(json.dumps(report_payload, indent=2), encoding="utf-8")
        paths["json"] = str(json_path)

    return paths


def _render_markdown(
    record: SequenceRecord,
    preprocessing: dict[str, object],
    analysis: dict[str, object],
    domains: list[DomainAnnotation],
    inference: FunctionHypothesis,
    alignment: AlignmentSummary | None,
    environment_warnings: list[dict[str, str]] | None = None,
    evidence_quality: dict[str, object] | None = None,
    alignment_decision: dict[str, object] | None = None,
    evidence_state: dict[str, object] | None = None,
    evidence_passes: list[dict[str, object]] | None = None,
    contradictions: list[dict[str, object]] | None = None,
    validation_findings: list[dict[str, object]] | None = None,
    inference_quality: dict[str, object] | None = None,
    convergence_status: str | None = None,
    stop_reason: str | None = None,
    provenance: dict[str, object] | None = None,
    readiness_tiers: dict[str, object] | None = None,
    novelty_annotation: dict[str, object] | None = None,
) -> str:
    hit_lines = []
    for hit in analysis.get("ranked_hits", [])[:10]:
        hit_lines.append(
            f"- `{hit.accession}` | {hit.description} | {hit.organism} | {hit.identity:.1f}% id | {hit.coverage:.1f}% cov | e={hit.evalue}"
        )
    domain_lines = [
        f"- `{domain.name}` | {domain.description} | evidence={domain.evidence}"
        for domain in domains
    ]
    alignment_lines = []
    reliability_lines = []
    normalization_lines = []
    warning_payload = environment_warnings or []
    for warning in warning_payload:
        message = warning.get("message") if isinstance(warning, dict) else str(warning)
        if message:
            reliability_lines.append(f"- {message}")
    quality = evidence_quality or {}
    inference_quality_payload = inference_quality or {}
    provenance_payload = provenance or {}
    if quality:
        reliability_lines.append(
            "- Evidence quality: "
            f"strict_hits={quality.get('strict_hit_count', 0)}, "
            f"relaxed_hits={quality.get('relaxed_hit_count', 0)}, "
            f"usable_alignment_hits={quality.get('usable_alignment_hit_count', 0)}"
        )
    if inference_quality_payload.get("summary_downgraded"):
        reliability_lines.append(
            "- Inference specificity was intentionally reduced because the sequence/evidence profile was too weak for a reliable named-function call."
        )
    if inference_quality_payload.get("search_space_limited"):
        scope = provenance_payload.get("database_scope") if isinstance(provenance_payload, dict) else {}
        reliability_lines.append(
            "- Homology search scope was limited to a non-publication-grade local database "
            f"({_database_scope_label(scope if isinstance(scope, dict) else {})}); identity may be confident but homology breadth is not exhaustive."
        )
    normalization = (record.metadata or {}).get("normalization", {}) if isinstance(record.metadata, dict) else {}
    if isinstance(normalization, dict) and normalization:
        if normalization.get("parsed_kind"):
            normalization_lines.append(f"- Parsed kind: `{normalization['parsed_kind']}`")
        if normalization.get("identifier_kind"):
            normalization_lines.append(f"- Identifier kind: `{normalization['identifier_kind']}`")
        if normalization.get("normalized_target_type"):
            normalization_lines.append(f"- Normalized target: `{normalization['normalized_target_type']}`")
        if normalization.get("selected_organism"):
            normalization_lines.append(f"- Selected organism: `{normalization['selected_organism']}`")
        if normalization.get("organism_selection_basis"):
            normalization_lines.append(f"- Organism selection: `{normalization['organism_selection_basis']}`")
        metadata_enriched_from = normalization.get("metadata_enriched_from", []) or []
        if metadata_enriched_from:
            normalization_lines.append(f"- Metadata enriched from: {', '.join(str(item) for item in metadata_enriched_from)}")
        fallback_path = normalization.get("fallback_path", []) or []
        if fallback_path:
            normalization_lines.append(f"- Fallback path: {', '.join(str(item) for item in fallback_path)}")
        quality_flags = normalization.get("quality_flags", []) or []
        if quality_flags:
            normalization_lines.append(f"- Quality flags: {', '.join(str(item) for item in quality_flags)}")
    if alignment:
        alignment_lines.extend(
            [
                f"- Program: `{alignment.program}`",
                f"- Sequence count: `{alignment.sequence_count}`",
                f"- Aligned length: `{alignment.aligned_length}`",
                f"- Mean identity to query: `{alignment.mean_identity_to_query}`",
            ]
        )
        if alignment.compared_identifiers:
            alignment_lines.append(f"- Compared sequences: {', '.join(f'`{item}`' for item in alignment.compared_identifiers)}")
        if alignment.notes:
            alignment_lines.extend(f"- {note}" for note in alignment.notes)
    elif isinstance(alignment_decision, dict) and alignment_decision.get("decision") == "skip_alignment_followup":
        alignment_lines.append(f"- Alignment follow-up was skipped: `{alignment_decision.get('reason', 'unspecified')}`.")
    rationale_lines = [f"- {line}" for line in inference.rationale]
    step_lines = [f"- {line}" for line in inference.recommended_next_steps]
    convergence_lines = []
    if convergence_status:
        convergence_lines.append(f"- Status: `{convergence_status}`")
    if stop_reason:
        convergence_lines.append(f"- Stop reason: `{stop_reason}`")
    if evidence_state and evidence_state.get("final_support_channels"):
        convergence_lines.append(f"- Support channels: {', '.join(str(item) for item in evidence_state.get('final_support_channels', []))}")
    if evidence_passes:
        convergence_lines.append(f"- Passes recorded: `{len(evidence_passes)}`")
    contradiction_lines = [f"- {item.get('message', item)}" for item in (contradictions or [])]
    validation_lines = [f"- {item.get('message', item)}" for item in (validation_findings or [])]
    if inference_quality_payload.get("summary_downgraded"):
        reasons = ", ".join(str(item).replace("_", " ") for item in inference_quality_payload.get("downgrade_reasons", []) or [])
        if reasons:
            validation_lines.append(f"- Summary downgraded due to: {reasons}.")
    provenance_lines = _provenance_lines(provenance_payload)
    readiness_section = _readiness_markdown(readiness_tiers or {}, novelty_annotation or {})
    report = (
        "# Bioinformatics Function Report\n\n"
        "## Sequence Summary\n"
        f"- Identifier: `{record.identifier}`\n"
        f"- Source: `{record.source}`\n"
        f"- Sequence type: `{record.sequence_type.value}`\n"
        f"- Length: `{preprocessing.get('length')}`\n"
        f"- Organism: `{record.organism or 'unknown'}`\n"
        f"- GC content: `{preprocessing.get('gc_content', 'n/a')}`\n\n"
        "## Run Reliability\n"
        + ("\n".join(reliability_lines) if reliability_lines else "- No environment limitations were detected for this run.")
        + "\n\n"
        "## Normalization\n"
        + ("\n".join(normalization_lines) if normalization_lines else "- Input was used directly without additional normalization.")
        + "\n\n## Convergence\n"
        + ("\n".join(convergence_lines) if convergence_lines else "- Convergence loop was not used for this run.")
        + "\n\n"
        "## Functional Hypothesis\n"
        f"- Summary: {inference.summary}\n"
        f"- Confidence: `{inference.confidence}`\n"
        + ("\n".join(provenance_lines) if provenance_lines else f"- Function inference source: `{inference.source}`")
        + "\n\n"
        "## Validation\n"
        + ("\n".join(validation_lines) if validation_lines else "- No validation findings recorded.")
        + "\n\n## Contradictions\n"
        + ("\n".join(contradiction_lines) if contradiction_lines else "- No unresolved contradictions were recorded.")
        + "\n\n"
        "## Supporting Evidence\n"
        + ("\n".join(rationale_lines) if rationale_lines else "- No rationale generated.")
        + "\n\n## Top Homologs\n"
        + ("\n".join(hit_lines) if hit_lines else "- No filtered BLAST hits were available.")
        + "\n\n## Domains\n"
        + ("\n".join(domain_lines) if domain_lines else "- No domains detected.")
        + "\n\n## Alignment Follow-up\n"
        + ("\n".join(alignment_lines) if alignment_lines else "- Alignment follow-up was not run.")
        + "\n\n## Recommended Next Steps\n"
        + ("\n".join(step_lines) if step_lines else "- No next steps suggested.")
        + "\n"
    )
    if readiness_section:
        report += "\n" + readiness_section + "\n"
    return report


def _provenance_lines(provenance: dict[str, object]) -> list[str]:
    function_inference = provenance.get("function_inference") if isinstance(provenance, dict) else {}
    report_synthesis = provenance.get("report_synthesis") if isinstance(provenance, dict) else {}
    homology_backend = provenance.get("homology_backend") if isinstance(provenance, dict) else []
    database_scope = provenance.get("database_scope") if isinstance(provenance, dict) else {}
    if not any([function_inference, report_synthesis, homology_backend, database_scope]):
        return []
    backend_values = homology_backend if isinstance(homology_backend, list) else [homology_backend]
    backend_label = ", ".join(f"`{item}`" for item in backend_values if item) or "`unknown`"
    return [
        f"- Function inference source: `{_source_value(function_inference)}`",
        f"- Report synthesis source: `{_source_value(report_synthesis)}`",
        f"- Homology backend: {backend_label}",
        f"- Database scope: `{_database_scope_label(database_scope if isinstance(database_scope, dict) else {})}`",
    ]


def _readiness_markdown(readiness_tiers: dict[str, object], novelty_annotation: dict[str, object]) -> str:
    if not readiness_tiers and not novelty_annotation:
        return ""
    lines = ["## Readiness & Novelty"]
    if readiness_tiers:
        if "answer_ready" in readiness_tiers:
            lines.append(f"- Answer ready: `{_bool_label(readiness_tiers.get('answer_ready'))}`")
        if "publication_grade" in readiness_tiers:
            lines.append(f"- Publication grade: `{_bool_label(readiness_tiers.get('publication_grade'))}`")
        novelty = readiness_tiers.get("novelty_assessed")
        if novelty is not None:
            lines.append(f"- Novelty: `{novelty}`")
        publication_reasons = [str(item) for item in readiness_tiers.get("publication_blocking_reasons", []) or [] if str(item)]
        if publication_reasons:
            lines.append("- Publication-grade gaps: " + ", ".join(publication_reasons))
        novelty_reasons = [str(item) for item in readiness_tiers.get("novelty_blocking_reasons", []) or [] if str(item)]
        if novelty_reasons:
            lines.append("- Novelty gaps: " + ", ".join(novelty_reasons))
        novelty_requirements = [str(item) for item in readiness_tiers.get("novelty_requirements_to_establish", []) or [] if str(item)]
        if novelty_requirements:
            lines.append("- To establish publication-grade novelty: " + "; ".join(novelty_requirements))
    if novelty_annotation:
        status = str(novelty_annotation.get("status") or "not_recorded")
        lines.append(f"- Candidate novelty annotation: `{status}`")
        scope = str(novelty_annotation.get("scope") or "").strip()
        if scope:
            lines.append(f"- Novelty scope: {scope}")
        note = str(novelty_annotation.get("note") or "").strip()
        if note:
            lines.append(f"- Novelty note: {note}")
        annotation_requirements = [str(item) for item in novelty_annotation.get("requirements_to_establish", []) or [] if str(item)]
        if annotation_requirements:
            lines.append("- Novelty requirements: " + "; ".join(annotation_requirements))
    return "\n".join(lines)


def _source_value(value: object) -> str:
    if isinstance(value, dict):
        return str(value.get("source") or "unknown")
    return str(value or "unknown")


def _database_scope_label(scope: dict[str, object]) -> str:
    if scope.get("label"):
        return str(scope["label"])
    quality = str(scope.get("scientific_quality") or "unknown")
    record_count = int(scope.get("record_count") or 0)
    publication_ready = bool(scope.get("publication_ready"))
    plural = "" if record_count == 1 else "s"
    readiness = "publication-ready" if publication_ready else "not publication-ready"
    return f"{quality} ({record_count} record{plural}, {readiness})"


def _bool_label(value: object) -> str:
    return "true" if bool(value) else "false"


def _render_html(markdown_text: str, report_payload: dict[str, object]) -> str:
    # Minimal, self-contained HTML for offline sharing/review.
    escaped_md = html.escape(markdown_text)
    escaped_json = html.escape(json.dumps(report_payload, indent=2))
    return (
        "<!doctype html>\n"
        "<html>\n"
        "<head>\n"
        '  <meta charset="utf-8"/>\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1"/>\n'
        "  <title>BioAgent Report</title>\n"
        "  <style>\n"
        "    body { font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; margin: 24px; max-width: 980px; }\n"
        "    pre { background: #0b1020; color: #e6e6e6; padding: 16px; border-radius: 10px; overflow-x: auto; }\n"
        "    details { margin-top: 16px; }\n"
        "    summary { cursor: pointer; font-weight: 600; }\n"
        "    h1,h2,h3 { margin: 0.6em 0 0.3em; }\n"
        "  </style>\n"
        "</head>\n"
        "<body>\n"
        "  <h1>BioAgent Report</h1>\n"
        "  <p>This HTML export embeds the canonical Markdown and JSON payload.</p>\n"
        "  <h2>Markdown</h2>\n"
        f"  <pre>{escaped_md}</pre>\n"
        "  <details>\n"
        "    <summary>Structured JSON payload</summary>\n"
        f"    <pre>{escaped_json}</pre>\n"
        "  </details>\n"
        "</body>\n"
        "</html>\n"
    )


def _render_ipynb(markdown_text: str, report_payload: dict[str, object]) -> dict[str, object]:
    return {
        "cells": [
            {
                "cell_type": "markdown",
                "metadata": {},
                "source": [markdown_text],
            },
            {
                "cell_type": "code",
                "execution_count": None,
                "metadata": {},
                "outputs": [],
                "source": [
                    "import json\n",
                    "report = json.loads('''\\\n",
                    json.dumps(report_payload, indent=2),
                    "\n''')\n",
                    "report\n",
                ],
            },
        ],
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python", "version": "3"},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }
