from __future__ import annotations

from pathlib import Path
import json

from bioagent.models import ClaimRecord, PaperValidationReport, SectionDraft, SourceRecord, to_jsonable


def validate_claims(claims: list[ClaimRecord], sources: list[SourceRecord]) -> dict[str, object]:
    source_ids = {source.source_id for source in sources}
    unsupported: list[dict[str, object]] = []
    contradictions: list[str] = []
    for claim in claims:
        missing = [item for item in claim.supporting_sources if item not in source_ids]
        if missing or (claim.evidence_type != "pipeline_result" and not claim.supporting_sources):
            unsupported.append({"claim_id": claim.claim_id, "missing_sources": missing, "claim": claim.claim})
        if claim.contradicting_sources:
            contradictions.append(claim.claim_id)
    return {
        "passed": not unsupported,
        "unsupported_claims": unsupported,
        "contradicted_claim_ids": contradictions,
        "supported_claim_count": len(claims) - len(unsupported),
    }


def validate_citations(citations, claims: list[ClaimRecord]) -> dict[str, object]:
    used_ids = {source_id for claim in claims for source_id in claim.supporting_sources}
    missing_usage = [citation.source_id for citation in citations if citation.source_id not in used_ids]
    incomplete = [citation.source_id for citation in citations if not citation.bibtex.strip()]
    return {
        "passed": not missing_usage and not incomplete and bool(citations),
        "unused_citations": missing_usage,
        "incomplete_citations": incomplete,
        "citation_count": len(citations),
    }


def validate_methods(
    sources: list[SourceRecord],
    database_raw_results: list[dict[str, object]],
    *,
    execution_decision: dict[str, object] | None = None,
    analysis_summary: dict[str, object] | None = None,
) -> dict[str, object]:
    missing_versions = [source.source_id for source in sources if source.database_name and not (source.version or source.metadata.get("version"))]
    placeholder_sources = [
        source.source_id
        for source in sources
        if source.source_type == "database" and bool(source.metadata.get("seed_only") or source.metadata.get("resolution_status") == "placeholder")
    ]
    pipeline_methods_missing: list[str] = []
    bulk_rnaseq_pipeline = isinstance(analysis_summary, dict) and analysis_summary.get("analysis_subtype") == "bulk_rnaseq_count_matrix"
    if bulk_rnaseq_pipeline:
        provenance = dict((analysis_summary.get("methods_provenance") or {}) or {})
        input_files = dict(provenance.get("input_files", {}) or {})
        if not input_files.get("count_matrix_path"):
            pipeline_methods_missing.append("count_matrix_path")
        if not input_files.get("sample_sheet_path"):
            pipeline_methods_missing.append("sample_sheet_path")
        if not provenance.get("selected_server"):
            pipeline_methods_missing.append("selected_server")
        if not provenance.get("workflow_id"):
            pipeline_methods_missing.append("workflow_id")
        if not list(provenance.get("contrasts", []) or []):
            pipeline_methods_missing.append("contrasts")
        if not provenance.get("downloaded_outputs") and not provenance.get("analysis_origin"):
            pipeline_methods_missing.append("analysis_origin")
    return {
        "passed": (not placeholder_sources or bulk_rnaseq_pipeline)
        and (len(missing_versions) <= max(1, len(sources) // 2) or bulk_rnaseq_pipeline)
        and not pipeline_methods_missing,
        "missing_versions": missing_versions,
        "placeholder_sources": placeholder_sources,
        "database_result_count": len(database_raw_results),
        "pipeline_methods_missing": pipeline_methods_missing,
    }


def validate_reproducibility(output_dir: str | Path) -> dict[str, object]:
    root = Path(output_dir)
    required = {
        "state": root / "state.json",
        "sources": root / "evidence" / "sources.json",
        "claims": root / "evidence" / "claims_matrix.json",
        "citation_map": root / "evidence" / "citation_map.json",
        "validation_report": root / "quality_checks" / "final_validation_report.md",
    }
    missing = [name for name, path in required.items() if not path.exists()]
    return {
        "passed": not missing,
        "missing": missing,
        "present": [name for name, path in required.items() if path.exists()],
    }


def validate_results(
    sections: list[SectionDraft],
    figure_paths: list[str],
    table_paths: list[str],
    *,
    execution_decision: dict[str, object] | None = None,
    analysis_summary: dict[str, object] | None = None,
) -> dict[str, object]:
    text = "\n".join(section.content for section in sections)
    uncited_artifacts = [path for path in figure_paths + table_paths if Path(path).name not in text]
    missing_analysis_artifacts: list[str] = []
    contrast_count = 0
    if isinstance(analysis_summary, dict) and analysis_summary.get("analysis_subtype") == "bulk_rnaseq_count_matrix":
        artifacts = dict(analysis_summary.get("artifacts", {}) or {})
        for name in ("qc_summary", "differential_expression", "enrichment", "contrasts", "methods_provenance"):
            path = Path(str(artifacts.get(name, "")))
            if not path.is_file():
                missing_analysis_artifacts.append(name)
        contrast_count = len(list(((analysis_summary.get("differential_expression") or {}).get("contrasts", []) or [])))
    return {
        "passed": not uncited_artifacts and bool(sections) and not missing_analysis_artifacts and (contrast_count > 0 or not analysis_summary),
        "uncited_artifacts": uncited_artifacts,
        "section_count": len(sections),
        "missing_analysis_artifacts": missing_analysis_artifacts,
        "contrast_count": contrast_count,
    }


def validate_limitations(sections: list[SectionDraft]) -> dict[str, object]:
    text = "\n".join(section.content.lower() for section in sections)
    required_terms = ["limitation", "caution", "supported"]
    missing = [term for term in required_terms if term not in text]
    return {"passed": not missing, "missing_terms": missing}


def validate_style(style_report: dict[str, object]) -> dict[str, object]:
    return {
        "passed": bool(style_report.get("within_expected_range", False)),
        "drift_score": float(style_report.get("drift_score", 0.0)),
    }


def build_finish_validation_report(
    *,
    claim_check: dict[str, object],
    citation_check: dict[str, object],
    methods_check: dict[str, object],
    results_check: dict[str, object],
    limitations_check: dict[str, object],
    reproducibility_check: dict[str, object],
    style_check: dict[str, object],
    converter_error: str | None,
    converter_required: bool = False,
) -> PaperValidationReport:
    checks = [
        {"name": "claims_supported", "passed": bool(claim_check.get("passed"))},
        {"name": "citations_valid", "passed": bool(citation_check.get("passed"))},
        {"name": "methods_complete", "passed": bool(methods_check.get("passed"))},
        {"name": "results_consistent", "passed": bool(results_check.get("passed"))},
        {"name": "limitations_present", "passed": bool(limitations_check.get("passed"))},
        {"name": "reproducibility_complete", "passed": bool(reproducibility_check.get("passed"))},
        {"name": "style_within_range", "passed": bool(style_check.get("passed"))},
        {"name": "docx_pdf_converter_available", "passed": (converter_error is None) if converter_required else True},
    ]
    score = {
        "scientific_accuracy": 0.95 if claim_check.get("passed") else 0.4,
        "citation_support": 0.95 if citation_check.get("passed") else 0.35,
        "methods_completeness": 0.9 if methods_check.get("passed") else 0.45,
        "results_consistency": 0.9 if results_check.get("passed") else 0.4,
        "limitations_quality": 0.9 if limitations_check.get("passed") else 0.4,
        "reproducibility": 0.95 if reproducibility_check.get("passed") else 0.35,
        "style_match": max(0.0, 1.0 - min(float(style_check.get("drift_score", 0.0)) / 10.0, 1.0)),
    }
    passed = all(item["passed"] for item in checks[:-1])
    summary = "Godsgate produced a grounded manuscript package with explicit evidence, citation, methods, results, limitation, and reproducibility checks."
    if converter_error:
        summary += f" Converter note: {converter_error}"
    return PaperValidationReport(passed=passed, checks=checks, score=score, summary=summary)


def write_extended_validation_outputs(
    output_dir: str | Path,
    report: PaperValidationReport,
    *,
    claim_check: dict[str, object],
    citation_check: dict[str, object],
    reproducibility_check: dict[str, object],
) -> dict[str, str]:
    quality_dir = Path(output_dir) / "quality_checks"
    quality_dir.mkdir(parents=True, exist_ok=True)
    unsupported_path = quality_dir / "unsupported_claims.json"
    citation_errors_path = quality_dir / "citation_errors.json"
    reproducibility_path = quality_dir / "reproducibility_check.json"
    submission_path = quality_dir / "submission_readiness.json"
    unsupported_path.write_text(json.dumps(to_jsonable(claim_check.get("unsupported_claims", [])), indent=2), encoding="utf-8")
    citation_errors_path.write_text(
        json.dumps(
            to_jsonable(
                {
                    "unused_citations": citation_check.get("unused_citations", []),
                    "incomplete_citations": citation_check.get("incomplete_citations", []),
                }
            ),
            indent=2,
        ),
        encoding="utf-8",
    )
    reproducibility_path.write_text(json.dumps(to_jsonable(reproducibility_check), indent=2), encoding="utf-8")
    submission_path.write_text(
        json.dumps(
            to_jsonable(
                {
                    "submission_ready": bool(report.passed),
                    "blocking_checks": [item["name"] for item in report.checks if not item["passed"] and item["name"] != "docx_pdf_converter_available"],
                    "summary": report.summary,
                }
            ),
            indent=2,
        ),
        encoding="utf-8",
    )
    return {
        "unsupported_claims": str(unsupported_path),
        "citation_errors": str(citation_errors_path),
        "reproducibility_check": str(reproducibility_path),
        "submission_readiness": str(submission_path),
    }
