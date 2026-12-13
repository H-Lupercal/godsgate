from __future__ import annotations

from pathlib import Path
import json

from bioagent.models import ClaimRecord, PaperValidationReport, SectionDraft, SourceRecord, to_jsonable
from bioagent.research.claims import claim_source_alignment_missing
from bioagent.research.evidence_contract import EvidenceContract
from bioagent.research.intent_contract import (
    ANSWER_QUALITY_GATES,
    CONDITIONAL_OUTPUT_FORMAT_GATES,
    NOVELTY_ASSESSMENT_GATES,
    PUBLICATION_GRADE_GATES,
    ManuscriptIntentContract,
)
from bioagent.research.novelty import (
    assess_novelty,
    publication_grade_search_completed,
    normalize_novelty_mode,
    sequence_similarity_evidence_available,
)
from bioagent.research.source_quality import partition_sources_by_quality, source_evidence_quality


def validate_claims(
    claims: list[ClaimRecord],
    sources: list[SourceRecord],
    *,
    evidence_contract: EvidenceContract | None = None,
) -> dict[str, object]:
    source_ids = {source.source_id for source in sources}
    source_by_id = {source.source_id: source for source in sources}
    unsupported: list[dict[str, object]] = []
    contradictions: list[str] = []
    for claim in claims:
        missing = [item for item in claim.supporting_sources if item not in source_ids]
        unresolved = [
            item
            for item in claim.supporting_sources
            if item in source_by_id and source_evidence_quality(source_by_id[item]) != "resolved"
        ]
        misaligned = [
            item
            for item in claim.supporting_sources
            if evidence_contract is not None
            and item in source_by_id
            and claim_source_alignment_missing(claim, source_by_id[item], evidence_contract)
        ]
        if missing or unresolved or misaligned or (claim.evidence_type != "pipeline_result" and not claim.supporting_sources):
            unsupported.append(
                {
                    "claim_id": claim.claim_id,
                    "missing_sources": missing,
                    "unresolved_sources": unresolved,
                    "misaligned_sources": misaligned,
                    "claim": claim.claim,
                }
            )
        if claim.contradicting_sources:
            contradictions.append(claim.claim_id)
    readiness_blockers = ["claim_source_alignment_missing"] if any(item.get("misaligned_sources") for item in unsupported) else []
    return {
        "passed": not unsupported,
        "unsupported_claims": unsupported,
        "contradicted_claim_ids": contradictions,
        "supported_claim_count": len(claims) - len(unsupported),
        "readiness_blockers": readiness_blockers,
    }


def validate_citations(citations, claims: list[ClaimRecord], verification_verdicts: list[dict[str, object]] | None = None) -> dict[str, object]:
    used_ids = {source_id for claim in claims for source_id in claim.supporting_sources}
    missing_usage = [citation.source_id for citation in citations if citation.source_id not in used_ids]
    incomplete = [citation.source_id for citation in citations if not citation.bibtex.strip()]
    status_counts: dict[str, int] = {}
    verification_failures: list[dict[str, object]] = []
    if verification_verdicts is not None:
        for verdict in verification_verdicts:
            status = str(verdict.get("status") or "citation_unverified")
            status_counts[status] = status_counts.get(status, 0) + 1
            if status != "verified":
                verification_failures.append(verdict)
    verification_passed = verification_verdicts is None or (bool(verification_verdicts) and not verification_failures)
    readiness_blockers = sorted(status for status in status_counts if status != "verified")
    return {
        "passed": not missing_usage and not incomplete and bool(citations) and verification_passed,
        "unused_citations": missing_usage,
        "incomplete_citations": incomplete,
        "citation_count": len(citations),
        **({"verification_status_counts": status_counts, "verification_failures": verification_failures, "verification_verdicts": verification_verdicts} if verification_verdicts is not None else {}),
        **({"readiness_blockers": readiness_blockers} if readiness_blockers else {}),
    }


def validate_methods(
    sources: list[SourceRecord],
    database_raw_results: list[dict[str, object]],
    *,
    execution_decision: dict[str, object] | None = None,
    analysis_summary: dict[str, object] | None = None,
    capability_status: dict[str, object] | None = None,
) -> dict[str, object]:
    quality_groups = partition_sources_by_quality(sources)
    missing_versions = [
        source.source_id
        for source in quality_groups["resolved"]
        if source.source_type == "database" and source.database_name and not (source.version or source.metadata.get("version"))
    ]
    placeholder_sources = [source.source_id for source in quality_groups["seed_placeholder"] if source.source_type == "database"]
    preview_sources = [source.source_id for source in quality_groups["preview_only"]]
    resolved_source_count = len(quality_groups["resolved"])
    degraded_source_count = len(quality_groups["seed_placeholder"]) + len(quality_groups["preview_only"])
    pipeline_methods_missing: list[str] = []
    readiness_blockers: list[str] = []
    decision = dict(execution_decision or {})
    non_publication_blast_databases = _non_publication_blast_databases(capability_status or {}, analysis_summary) if _sequence_branch_requested(decision) else []
    if non_publication_blast_databases:
        readiness_blockers.append("non_publication_blast_databases")
    if (
        str(decision.get("pipeline_mode", "")).lower() == "always"
        and str(decision.get("execution_mode", "")).lower() == "literature_only"
        and not bool(decision.get("needs_pipeline"))
    ):
        readiness_blockers.append("pipeline_requested_but_not_executed")
    if str(decision.get("execution_mode", "")).lower() == "blocked":
        readiness_blockers.append("pipeline_blocked_missing_prerequisites")
    pipeline_blocked = "pipeline_blocked_missing_prerequisites" in readiness_blockers
    bulk_rnaseq_pipeline = isinstance(analysis_summary, dict) and analysis_summary.get("analysis_subtype") == "bulk_rnaseq_count_matrix"
    if bulk_rnaseq_pipeline and not pipeline_blocked:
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
    elif _manifest_only_dynamic_analysis(analysis_summary):
        pipeline_methods_missing.append("downloaded_outputs")
    return {
        "passed": (resolved_source_count > 0 or bulk_rnaseq_pipeline) and not pipeline_methods_missing and not readiness_blockers,
        "missing_versions": missing_versions,
        "placeholder_sources": placeholder_sources,
        "preview_sources": preview_sources,
        "degraded_source_count": degraded_source_count,
        "resolved_source_count": resolved_source_count,
        "database_result_count": len(database_raw_results),
        "pipeline_methods_missing": pipeline_methods_missing,
        "readiness_blockers": readiness_blockers,
        "required_prerequisites": list(decision.get("required_prerequisites", []) or []),
        "blocking_issues": list(decision.get("blocking_issues", []) or []),
        "non_publication_blast_databases": non_publication_blast_databases,
    }


def validate_evidence_quality(
    sources: list[SourceRecord],
    *,
    analysis_summary: dict[str, object] | None = None,
    evidence_contract: EvidenceContract | None = None,
) -> dict[str, object]:
    groups = partition_sources_by_quality(sources)
    bulk_rnaseq_pipeline = isinstance(analysis_summary, dict) and analysis_summary.get("analysis_subtype") == "bulk_rnaseq_count_matrix"
    resolved_ids = [source.source_id for source in groups["resolved"]]
    off_topic_ids = [source.source_id for source in groups["resolved_off_topic"]]
    preview_ids = [source.source_id for source in groups["preview_only"]]
    placeholder_ids = [source.source_id for source in groups["seed_placeholder"]]
    minimum_relevant_resolved_sources = evidence_contract.minimum_resolved_sources if evidence_contract is not None else 3
    covered_roles = sorted(
        {
            str(role)
            for source in sources
            for role in list((source.metadata or {}).get("covered_evidence_roles", []) or [])
            if str(role)
        }
    )
    relevance_blockers = {
        str(blocker)
        for source in sources
        for blocker in list((source.metadata or {}).get("readiness_blockers", []) or [])
        if str(blocker)
    }
    missing_facet_sources = [
        source.source_id
        for source in sources
        if "source_topic_facets_missing" in list((source.metadata or {}).get("readiness_blockers", []) or [])
    ]
    ambiguous_sources = [
        source.source_id
        for source in sources
        if "ambiguous_acronym_sources" in list((source.metadata or {}).get("readiness_blockers", []) or [])
    ]
    broad_query_sources = [
        source.source_id
        for source in sources
        if "query_too_broad_for_readiness" in list((source.metadata or {}).get("readiness_blockers", []) or [])
    ]
    readiness_blockers: list[str] = []
    if not bulk_rnaseq_pipeline and len(resolved_ids) < minimum_relevant_resolved_sources:
        readiness_blockers.append("minimum_relevant_resolved_sources")
    if evidence_contract is not None and not bulk_rnaseq_pipeline:
        if len(covered_roles) < evidence_contract.minimum_covered_roles:
            readiness_blockers.append("evidence_role_coverage_missing")
        # Per-source facet misses are diagnostic; evidence-role coverage decides adequacy.
        if sources and not covered_roles:
            readiness_blockers.append("source_topic_facets_missing")
        if ambiguous_sources:
            readiness_blockers.append("ambiguous_acronym_sources")
        if broad_query_sources and not covered_roles:
            readiness_blockers.append("query_too_broad_for_readiness")
        for blocker in sorted(relevance_blockers - set(readiness_blockers)):
            if blocker in {"query_too_broad_for_readiness", "source_topic_facets_missing", "ambiguous_acronym_sources"}:
                continue
            readiness_blockers.append(blocker)
    placeholder_dominated = bool(placeholder_ids) and len(placeholder_ids) > len(resolved_ids) and len(placeholder_ids) >= 3
    if placeholder_dominated and not bulk_rnaseq_pipeline:
        readiness_blockers.append("placeholder_dominated_evidence")
    passed = bulk_rnaseq_pipeline or not readiness_blockers
    if passed:
        result_mode = "completed"
    elif not resolved_ids:
        result_mode = "incomplete_relevant_evidence"
    elif "minimum_relevant_resolved_sources" in readiness_blockers:
        result_mode = "insufficient_relevant_evidence"
    elif "placeholder_dominated_evidence" in readiness_blockers:
        result_mode = "placeholder_dominated_evidence"
    else:
        result_mode = "incomplete_relevant_evidence"
    return {
        "passed": passed,
        "resolved_sources": resolved_ids,
        "relevant_resolved_sources": resolved_ids,
        "relevant_resolved_source_count": len(resolved_ids),
        "minimum_relevant_resolved_sources": minimum_relevant_resolved_sources,
        "covered_evidence_roles": covered_roles,
        "covered_evidence_role_count": len(covered_roles),
        "minimum_covered_evidence_roles": evidence_contract.minimum_covered_roles if evidence_contract is not None else 0,
        "source_topic_facets_missing": missing_facet_sources,
        "ambiguous_acronym_sources": ambiguous_sources,
        "broad_query_sources": broad_query_sources,
        "off_topic_resolved_sources": off_topic_ids,
        "preview_sources": preview_ids,
        "placeholder_sources": placeholder_ids,
        "placeholder_dominated": placeholder_dominated,
        "readiness_blockers": readiness_blockers,
        "result_mode": result_mode,
    }


def validate_reproducibility(output_dir: str | Path) -> dict[str, object]:
    root = Path(output_dir)
    required = {
        "state": root / "state.json",
        "sources": root / "evidence" / "sources.json",
        "claims": root / "evidence" / "claims_matrix.json",
        "novelty_claims": root / "evidence" / "novelty_claims.json",
        "citation_map": root / "evidence" / "citation_map.json",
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
    scaffold_markers = _manuscript_scaffold_markers(text)
    unsupported_novelty_language = _unsupported_sequence_novelty_language(text, execution_decision, analysis_summary)
    missing_analysis_artifacts: list[str] = []
    contrast_count = 0
    sequence_analysis = _sequence_analysis_summary(analysis_summary)
    sequence_similarity_missing = sequence_analysis and not sequence_similarity_evidence_available(analysis_summary)
    readiness_blockers: list[str] = []
    manifest_only_dynamic_outputs = _manifest_only_dynamic_analysis(analysis_summary)
    pipeline_blocked = str((execution_decision or {}).get("execution_mode", "")).lower() == "blocked"
    if manifest_only_dynamic_outputs:
        readiness_blockers.append("manifest_only_dynamic_outputs")
    if unsupported_novelty_language:
        readiness_blockers.append("unsupported_sequence_novelty_language")
    if sequence_similarity_missing:
        readiness_blockers.append("sequence_similarity_evidence_missing")
    if isinstance(analysis_summary, dict) and analysis_summary.get("analysis_subtype") == "bulk_rnaseq_count_matrix" and not pipeline_blocked:
        artifacts = dict(analysis_summary.get("artifacts", {}) or {})
        for name in ("qc_summary", "differential_expression", "enrichment", "contrasts", "methods_provenance"):
            path = Path(str(artifacts.get(name, "")))
            if not path.is_file():
                missing_analysis_artifacts.append(name)
        contrast_count = len(list(((analysis_summary.get("differential_expression") or {}).get("contrasts", []) or [])))
    analysis_results_ok = (
        not analysis_summary
        or pipeline_blocked
        or (isinstance(analysis_summary, dict) and analysis_summary.get("analysis_subtype") == "bulk_rnaseq_count_matrix" and contrast_count > 0)
        or (sequence_analysis and not sequence_similarity_missing)
        or (
            isinstance(analysis_summary, dict)
            and not sequence_analysis
            and analysis_summary.get("analysis_subtype") != "bulk_rnaseq_count_matrix"
            and not manifest_only_dynamic_outputs
        )
    )
    return {
        "passed": (
            not uncited_artifacts
            and bool(sections)
            and not missing_analysis_artifacts
            and not scaffold_markers
            and not readiness_blockers
            and analysis_results_ok
        ),
        "uncited_artifacts": uncited_artifacts,
        "section_count": len(sections),
        "missing_analysis_artifacts": missing_analysis_artifacts,
        "contrast_count": contrast_count,
        "scaffold_markers": scaffold_markers,
        "unsupported_novelty_language": unsupported_novelty_language,
        "readiness_blockers": readiness_blockers,
    }


def validate_novelty(
    novelty_claims: list[dict[str, object]],
    sources: list[SourceRecord],
    *,
    novelty_mode: object | None = "synthesis",
    execution_decision: dict[str, object] | None = None,
    analysis_summary: dict[str, object] | None = None,
    intent_contract: ManuscriptIntentContract | None = None,
) -> dict[str, object]:
    search_space_limited = _analysis_search_space_limited(analysis_summary)
    if intent_contract is not None and not intent_contract.novelty_required:
        novelty_assessment = assess_novelty(
            novelty_required=False,
            answer_ready=True,
            pipeline_execution_blocked=False,
            novelty_blockers=[],
            novelty_mode=novelty_mode,
            search_space_limited=search_space_limited,
        )
        return {
            "passed": True,
            "novelty_mode": "off",
            "novelty_assessed": novelty_assessment["novelty_assessed"],
            "supported_novelty_type": "not_required",
            "supported_claim_count": 0,
            "readiness_blockers": [],
            "requirements_to_establish": list(novelty_assessment["requirements_to_establish"]),
            "novelty_status": intent_contract.novelty_status,
            "paper_type": intent_contract.paper_type,
        }
    mode = normalize_novelty_mode(novelty_mode)
    if mode == "off":
        novelty_assessment = assess_novelty(
            novelty_required=False,
            answer_ready=True,
            pipeline_execution_blocked=False,
            novelty_blockers=[],
            novelty_mode=mode,
            search_space_limited=search_space_limited,
        )
        return {
            "passed": True,
            "novelty_mode": mode,
            "novelty_assessed": novelty_assessment["novelty_assessed"],
            "supported_novelty_type": "off",
            "supported_claim_count": 0,
            "readiness_blockers": [],
            "requirements_to_establish": list(novelty_assessment["requirements_to_establish"]),
        }
    resolved_sources = [source for source in partition_sources_by_quality(sources)["resolved"]]
    providers = _independent_source_providers(resolved_sources)
    paper_count = len([source for source in resolved_sources if source.source_type in {"paper", "preprint", "website"}])
    database_count = len([source for source in resolved_sources if source.source_type == "database"])
    source_ids = {source.source_id for source in resolved_sources}
    claim_type = "sequence_novelty" if mode == "sequence" else "synthesis_novelty"
    supported_claims = [
        claim
        for claim in novelty_claims
        if str(claim.get("novelty_type")) == claim_type
        and bool(claim.get("claim"))
        and all(str(source_id) in source_ids for source_id in list(claim.get("supporting_sources", []) or []))
    ]
    blockers: list[str] = []
    if mode == "sequence":
        if not sequence_similarity_evidence_available(analysis_summary):
            blockers.append("sequence_similarity_evidence_missing")
        elif not supported_claims:
            blockers.append("sequence_novelty_claim_missing")
    else:
        if len(resolved_sources) < 3:
            blockers.append("minimum_relevant_resolved_sources")
        if len(providers) < 2:
            blockers.append("independent_source_support_missing")
        if paper_count == 0 or database_count == 0:
            blockers.append("literature_database_bridge_missing")
        if not supported_claims:
            blockers.append("synthesis_novelty_claim_missing")
    novelty_assessment = assess_novelty(
        novelty_required=True,
        answer_ready=True,
        pipeline_execution_blocked=False,
        novelty_blockers=blockers,
        novelty_mode=mode,
        search_space_limited=search_space_limited,
    )
    passed = novelty_assessment["novelty_assessed"] == "supported"
    return {
        "passed": passed,
        "novelty_mode": mode,
        "novelty_assessed": novelty_assessment["novelty_assessed"],
        "supported_novelty_type": claim_type if passed else None,
        "supported_claim_count": len(supported_claims),
        "readiness_blockers": blockers,
        "requirements_to_establish": list(novelty_assessment["requirements_to_establish"]),
        "resolved_source_count": len(resolved_sources),
        "independent_source_count": len(providers),
        "paper_source_count": paper_count,
        "database_source_count": database_count,
        "claim_ids": [str(claim.get("claim_id")) for claim in supported_claims],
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
    evidence_check: dict[str, object],
    methods_check: dict[str, object],
    results_check: dict[str, object],
    limitations_check: dict[str, object],
    reproducibility_check: dict[str, object],
    style_check: dict[str, object],
    novelty_check: dict[str, object] | None = None,
    intent_check: dict[str, object] | None = None,
    converter_error: str | None = None,
    converter_required: bool = False,
    required_gates: list[str] | None = None,
    analysis_summary: dict[str, object] | None = None,
) -> PaperValidationReport:
    required_gate_set = _required_gate_set(required_gates)
    checks = [
        {"name": "resolved_evidence_present", "passed": bool(evidence_check.get("passed"))},
        {"name": "claims_supported", "passed": bool(claim_check.get("passed"))},
        {"name": "citations_valid", "passed": bool(citation_check.get("passed"))},
        {"name": "methods_complete", "passed": bool(methods_check.get("passed"))},
        {"name": "results_consistent", "passed": bool(results_check.get("passed"))},
        {"name": "limitations_present", "passed": bool(limitations_check.get("passed"))},
        {"name": "reproducibility_complete", "passed": bool(reproducibility_check.get("passed"))},
        {"name": "style_within_range", "passed": bool(style_check.get("passed"))},
    ]
    if novelty_check is not None:
        checks.append({"name": "novelty_supported", "passed": bool(novelty_check.get("passed"))})
    if intent_check is not None or (required_gate_set is not None and "intent_classification_complete" in required_gate_set):
        checks.insert(0, {"name": "intent_classification_complete", "passed": bool((intent_check or {}).get("passed", False))})
    checks.append({"name": "docx_pdf_converter_available", "passed": (converter_error is None) if converter_required else True})
    score = {
        "evidence_resolution": 0.95 if evidence_check.get("passed") else 0.15,
        "scientific_accuracy": 0.95 if claim_check.get("passed") else 0.4,
        "citation_support": 0.95 if citation_check.get("passed") else 0.35,
        "methods_completeness": 0.9 if methods_check.get("passed") else 0.45,
        "results_consistency": 0.9 if results_check.get("passed") else 0.4,
        "limitations_quality": 0.9 if limitations_check.get("passed") else 0.4,
        "reproducibility": 0.95 if reproducibility_check.get("passed") else 0.35,
        "style_match": max(0.0, 1.0 - min(float(style_check.get("drift_score", 0.0)) / 10.0, 1.0)),
    }
    answer_failed_checks = _failed_required_gate_names(checks, required_gate_set, ANSWER_QUALITY_GATES, converter_required=False)
    publication_failed_checks = _failed_required_gate_names(checks, required_gate_set, PUBLICATION_GRADE_GATES, converter_required=False)
    novelty_failed_checks = _failed_required_gate_names(checks, required_gate_set, NOVELTY_ASSESSMENT_GATES, converter_required=False)
    format_failed_checks = _failed_required_gate_names(checks, required_gate_set, CONDITIONAL_OUTPUT_FORMAT_GATES, converter_required=converter_required)
    pipeline_blocking_reasons = (
        _pipeline_execution_blocking_reasons(methods_check)
        if _gate_is_required("methods_complete", required_gate_set, converter_required=False)
        else []
    )
    answer_ready = not answer_failed_checks
    pipeline_execution_blocked = bool(pipeline_blocking_reasons)
    publication_grade = answer_ready and not pipeline_execution_blocked and not publication_failed_checks
    novelty_required = _gate_is_required("novelty_supported", required_gate_set, converter_required=False)
    novelty_blockers = [str(item) for item in list((novelty_check or {}).get("readiness_blockers", []) or []) if str(item)]
    if novelty_required and novelty_failed_checks and not novelty_blockers:
        novelty_blockers = list(novelty_failed_checks)
    novelty_assessment = assess_novelty(
        novelty_required=novelty_required,
        answer_ready=answer_ready,
        pipeline_execution_blocked=pipeline_execution_blocked,
        novelty_blockers=novelty_blockers if novelty_failed_checks else [],
        novelty_mode=(novelty_check or {}).get("novelty_mode"),
        search_space_limited=_analysis_search_space_limited(analysis_summary),
    )
    novelty_assessed = str(novelty_assessment["novelty_assessed"])
    novelty_requirements_to_establish = [str(item) for item in list(novelty_assessment["requirements_to_establish"] or []) if str(item)]
    hard_blocking_reasons = _unique(
        [
            *_collect_reasons_for_gate_names(
                answer_failed_checks,
                claim_check=claim_check,
                evidence_check=evidence_check,
                methods_check=methods_check,
                results_check=results_check,
                novelty_check=novelty_check or {},
                intent_check=intent_check or {},
            ),
            *pipeline_blocking_reasons,
        ]
    )
    hard_blocking_checks = _unique(
        [
            *answer_failed_checks,
            *(["pipeline_execution_blocked"] if pipeline_execution_blocked else []),
        ]
    )
    publication_blocking_reasons = _collect_reasons_for_gate_names(
        publication_failed_checks,
        claim_check=claim_check,
        evidence_check=evidence_check,
        methods_check=methods_check,
        results_check=results_check,
        novelty_check=novelty_check or {},
        intent_check=intent_check or {},
    )
    novelty_blocking_reasons = _collect_reasons_for_gate_names(
        novelty_failed_checks,
        claim_check=claim_check,
        evidence_check=evidence_check,
        methods_check=methods_check,
        results_check=results_check,
        novelty_check=novelty_check or {},
        intent_check=intent_check or {},
    )
    format_blocking_reasons = format_failed_checks
    passed = answer_ready and not pipeline_execution_blocked
    readiness_tiers = {
        "answer_ready": answer_ready,
        "publication_grade": publication_grade,
        "novelty_assessed": novelty_assessed,
        "novelty_required": novelty_required,
        "pipeline_execution_blocked": pipeline_execution_blocked,
        "hard_blocking_checks": hard_blocking_checks,
        "hard_blocking_reasons": hard_blocking_reasons,
        "publication_blocking_checks": publication_failed_checks,
        "publication_blocking_reasons": publication_blocking_reasons,
        "novelty_blocking_checks": novelty_failed_checks,
        "novelty_blocking_reasons": novelty_blocking_reasons,
        "novelty_requirements_to_establish": novelty_requirements_to_establish,
        "format_blocking_checks": format_failed_checks,
        "format_blocking_reasons": format_blocking_reasons,
    }
    if not passed:
        summary = "Godsgate did not mark this run answer-ready. Blocking checks: " + ", ".join(hard_blocking_checks) + "."
        if hard_blocking_reasons:
            summary += " Blocking reasons: " + ", ".join(hard_blocking_reasons) + "."
    elif not publication_grade or novelty_assessed not in {"not_requested", "supported"} or format_failed_checks:
        labels: list[str] = []
        if not publication_grade:
            labels.append("publication_grade=false")
        if novelty_assessed not in {"not_requested", "supported"}:
            labels.append(f"novelty_assessed={novelty_assessed}")
        if format_failed_checks:
            labels.append("format_outputs_incomplete")
        summary = "Godsgate produced an answer-ready deliverable with readiness labels: " + ", ".join(labels) + "."
    else:
        summary = "Godsgate produced an answer-ready and publication-grade manuscript package with the required evidence, citation, methods, limitation, and reproducibility checks."
    if converter_error:
        summary += f" Converter note: {converter_error}"
    return PaperValidationReport(passed=passed, checks=checks, score=score, summary=summary, readiness_tiers=readiness_tiers)


def write_extended_validation_outputs(
    output_dir: str | Path,
    report: PaperValidationReport,
    *,
    claim_check: dict[str, object],
    citation_check: dict[str, object],
    evidence_check: dict[str, object],
    reproducibility_check: dict[str, object],
    methods_check: dict[str, object] | None = None,
    results_check: dict[str, object] | None = None,
    novelty_check: dict[str, object] | None = None,
    intent_check: dict[str, object] | None = None,
    required_gates: list[str] | None = None,
) -> dict[str, str]:
    quality_dir = Path(output_dir) / "quality_checks"
    quality_dir.mkdir(parents=True, exist_ok=True)
    unsupported_path = quality_dir / "unsupported_claims.json"
    citation_errors_path = quality_dir / "citation_errors.json"
    evidence_quality_path = quality_dir / "evidence_quality.json"
    novelty_readiness_path = quality_dir / "novelty_readiness.json"
    reproducibility_path = quality_dir / "reproducibility_check.json"
    submission_path = quality_dir / "submission_readiness.json"
    unsupported_path.write_text(json.dumps(to_jsonable(claim_check.get("unsupported_claims", [])), indent=2), encoding="utf-8")
    verification_verdicts = citation_check.get("verification_verdicts")
    if isinstance(verification_verdicts, list) and verification_verdicts:
        citation_errors_path.write_text(json.dumps(to_jsonable(verification_verdicts), indent=2), encoding="utf-8")
    else:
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
    evidence_quality_path.write_text(json.dumps(to_jsonable(evidence_check), indent=2), encoding="utf-8")
    if novelty_check is not None:
        novelty_readiness_path.write_text(json.dumps(to_jsonable(novelty_check), indent=2), encoding="utf-8")
    reproducibility_path.write_text(json.dumps(to_jsonable(reproducibility_check), indent=2), encoding="utf-8")
    readiness_tiers = dict(report.readiness_tiers or {})
    submission_path.write_text(
        json.dumps(
            to_jsonable(
                {
                    "submission_ready": bool(report.passed),
                    "answer_ready": bool(readiness_tiers.get("answer_ready", report.passed)),
                    "publication_grade": bool(readiness_tiers.get("publication_grade", report.passed)),
                    "preprint_ready": bool(readiness_tiers.get("publication_grade", report.passed)),
                    "novelty_assessed": str(readiness_tiers.get("novelty_assessed", "not_requested")),
                    "blocking_checks": list(readiness_tiers.get("hard_blocking_checks", [])),
                    "publication_blocking_checks": list(readiness_tiers.get("publication_blocking_checks", [])),
                    "novelty_blocking_checks": list(readiness_tiers.get("novelty_blocking_checks", [])),
                    "format_blocking_checks": list(readiness_tiers.get("format_blocking_checks", [])),
                    "novelty_requirements_to_establish": list(readiness_tiers.get("novelty_requirements_to_establish", [])),
                    "required_gates": list(required_gates or []),
                    "blocking_reasons": list(readiness_tiers.get("hard_blocking_reasons", [])),
                    "publication_blocking_reasons": list(readiness_tiers.get("publication_blocking_reasons", [])),
                    "novelty_blocking_reasons": list(readiness_tiers.get("novelty_blocking_reasons", [])),
                    "format_blocking_reasons": list(readiness_tiers.get("format_blocking_reasons", [])),
                    "readiness_tiers": readiness_tiers,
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
        "evidence_quality": str(evidence_quality_path),
        **({"novelty_readiness": str(novelty_readiness_path)} if novelty_check is not None else {}),
        "reproducibility_check": str(reproducibility_path),
        "submission_readiness": str(submission_path),
    }


def _non_publication_blast_databases(
    capability_status: dict[str, object],
    analysis_summary: dict[str, object] | None,
) -> list[str]:
    if publication_grade_search_completed(analysis_summary):
        return []
    blocked: list[str] = []
    for name in ("blast_nt", "blast_nr"):
        payload = dict(capability_status.get(name, {}) or {})
        metadata = dict(payload.get("metadata", {}) or {})
        quality = str(metadata.get("scientific_quality", "")).lower()
        publication_ready = bool(metadata.get("publication_ready")) if "publication_ready" in metadata else (
            bool(metadata.get("query_ready"))
            and quality == "full"
            and not bool(metadata.get("is_tiny"))
            and not bool(metadata.get("looks_like_smoke_test"))
        )
        if not publication_ready or quality == "seed" or bool(metadata.get("is_tiny")) or bool(metadata.get("looks_like_smoke_test")):
            blocked.append(name)
    return blocked


def _sequence_branch_requested(decision: dict[str, object]) -> bool:
    return (
        str(decision.get("analysis_subtype", "")).lower() == "sequence"
        or str(decision.get("input_type", "")).lower() in {"sequence", "accession"}
        or str(decision.get("branch", "")).lower().startswith("sequence_pipeline")
    )


def _manuscript_scaffold_markers(text: str) -> list[str]:
    markers = [
        "Required evidence:",
        "Citations routed to this section:",
        "Missing information or review notes:",
        "Establish the biological or computational context and define the research gap.",
        "Summarize evidence synthesis and any executed pipeline outputs.",
    ]
    return [marker for marker in markers if marker in text]


def collect_blocking_reasons(
    checks: list[dict[str, object]],
    *,
    claim_check: dict[str, object] | None = None,
    evidence_check: dict[str, object],
    methods_check: dict[str, object],
    results_check: dict[str, object],
    novelty_check: dict[str, object] | None = None,
    intent_check: dict[str, object] | None = None,
    required_gates: list[str] | None = None,
) -> list[str]:
    required_gate_set = _required_gate_set(required_gates)
    failed_checks = [
        str(item["name"])
        for item in checks
        if not item["passed"] and _gate_is_required(str(item["name"]), required_gate_set, converter_required=False)
    ]
    return _collect_reasons_for_gate_names(
        failed_checks,
        claim_check=claim_check,
        evidence_check=evidence_check,
        methods_check=methods_check,
        results_check=results_check,
        novelty_check=novelty_check,
        intent_check=intent_check,
    )


def _collect_reasons_for_gate_names(
    gate_names: list[str],
    *,
    claim_check: dict[str, object] | None = None,
    evidence_check: dict[str, object] | None = None,
    methods_check: dict[str, object] | None = None,
    results_check: dict[str, object] | None = None,
    novelty_check: dict[str, object] | None = None,
    intent_check: dict[str, object] | None = None,
) -> list[str]:
    gate_set = set(gate_names)
    reasons: list[str] = []
    evidence_check = evidence_check or {}
    methods_check = methods_check or {}
    results_check = results_check or {}
    novelty_check = novelty_check or {}
    intent_check = intent_check or {}
    if "intent_classification_complete" in gate_set:
        reasons.extend(str(item) for item in (intent_check or {}).get("readiness_blockers", []) or [])
        reasons.extend(str(item) for item in (intent_check or {}).get("blocking_issues", []) or [])
        reasons.extend(str(item) for item in (intent_check or {}).get("required_prerequisites", []) or [])
    if "claims_supported" in gate_set:
        reasons.extend(str(item) for item in (claim_check or {}).get("readiness_blockers", []) or [])
    if "resolved_evidence_present" in gate_set:
        reasons.extend(str(item) for item in evidence_check.get("readiness_blockers", []) or [])
    if "methods_complete" in gate_set:
        reasons.extend(str(item) for item in methods_check.get("readiness_blockers", []) or [])
        reasons.extend(str(item) for item in methods_check.get("pipeline_methods_missing", []) or [])
        reasons.extend(str(item) for item in methods_check.get("blocking_issues", []) or [])
        reasons.extend(str(item) for item in methods_check.get("required_prerequisites", []) or [])
        reasons.extend(str(item) for item in methods_check.get("non_publication_blast_databases", []) or [])
    if "results_consistent" in gate_set:
        reasons.extend(str(item) for item in results_check.get("scaffold_markers", []) or [])
        reasons.extend(str(item) for item in results_check.get("readiness_blockers", []) or [])
    if "novelty_supported" in gate_set:
        reasons.extend(str(item) for item in (novelty_check or {}).get("readiness_blockers", []) or [])
    if not reasons:
        reasons.extend(gate_names)
    return _unique(reasons)


def _required_gate_set(required_gates: list[str] | None) -> set[str] | None:
    if required_gates is None:
        return None
    return {str(item) for item in required_gates if str(item)}


def _gate_is_required(name: str, required_gates: set[str] | None, *, converter_required: bool) -> bool:
    if name == "docx_pdf_converter_available":
        return converter_required if required_gates is None else name in required_gates and converter_required
    return required_gates is None or name in required_gates


def _failed_required_gate_names(
    checks: list[dict[str, object]],
    required_gates: set[str] | None,
    gate_names: tuple[str, ...],
    *,
    converter_required: bool,
) -> list[str]:
    failed: list[str] = []
    checks_by_name = {str(item.get("name")): item for item in checks}
    for item in checks:
        name = str(item.get("name"))
        if name in gate_names and _gate_is_required(name, required_gates, converter_required=converter_required) and not bool(item.get("passed")):
            failed.append(name)
    for name in gate_names:
        if required_gates is not None and name not in checks_by_name and _gate_is_required(name, required_gates, converter_required=converter_required):
            failed.append(name)
    return _unique(failed)


_PIPELINE_EXECUTION_HARD_BLOCKERS = {
    "pipeline_blocked_missing_prerequisites",
    "pipeline_requested_but_not_executed",
}


def _pipeline_execution_blocking_reasons(methods_check: dict[str, object]) -> list[str]:
    readiness_blockers = [str(item) for item in methods_check.get("readiness_blockers", []) or [] if str(item)]
    hard = [item for item in readiness_blockers if item in _PIPELINE_EXECUTION_HARD_BLOCKERS]
    if not hard:
        return []
    return _unique(hard)


def _unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for value in values:
        if value and value not in seen:
            unique.append(value)
            seen.add(value)
    return unique


def _analysis_search_space_limited(analysis_summary: dict[str, object] | None) -> bool:
    if not isinstance(analysis_summary, dict):
        return False
    if bool(analysis_summary.get("search_space_limited")):
        return True
    evidence_state = analysis_summary.get("evidence_state")
    if isinstance(evidence_state, dict) and bool(evidence_state.get("search_space_limited")):
        return True
    inference_quality = analysis_summary.get("inference_quality")
    if isinstance(inference_quality, dict) and bool(inference_quality.get("search_space_limited")):
        return True
    return False


def _independent_source_providers(sources: list[SourceRecord]) -> list[str]:
    seen: set[str] = set()
    providers: list[str] = []
    for source in sources:
        provider = str(source.database_name or source.provider or source.source_type or "").strip()
        if provider and provider not in seen:
            seen.add(provider)
            providers.append(provider)
    return providers


def _unsupported_sequence_novelty_language(
    text: str,
    execution_decision: dict[str, object] | None,
    analysis_summary: dict[str, object] | None,
) -> list[str]:
    lowered = text.lower()
    phrases = [
        "previously unknown protein",
        "previously unknown sequence",
        "absent from public databases",
        "novel sequence",
        "novel protein",
        "uncharacterized sequence",
    ]
    hits = [phrase for phrase in phrases if phrase in lowered]
    if not hits:
        return []
    return hits


def _sequence_analysis_summary(analysis_summary: dict[str, object] | None) -> bool:
    if not isinstance(analysis_summary, dict):
        return False
    if analysis_summary.get("analysis_subtype") == "sequence":
        return True
    if str(analysis_summary.get("mode", "")).lower() in {"local_pipeline", "sequence_pipeline_local", "sequence_pipeline_galaxy"}:
        return bool(analysis_summary.get("record") or "top_hits" in analysis_summary)
    return False


def _manifest_only_dynamic_analysis(analysis_summary: dict[str, object] | None) -> bool:
    if not isinstance(analysis_summary, dict):
        return False
    subtype = str(analysis_summary.get("analysis_subtype", "")).strip()
    if not subtype or subtype in {"bulk_rnaseq_count_matrix", "sequence"}:
        return False
    provenance = dict(analysis_summary.get("methods_provenance", {}) or {})
    origin = str(provenance.get("analysis_origin", "")).strip()
    downloaded = dict(provenance.get("downloaded_outputs", {}) or analysis_summary.get("downloaded_outputs", {}) or {})
    return origin == "dynamic_workflow_manifest_only" and not downloaded
