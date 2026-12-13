from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import re
from typing import Any

from bioagent.integrations.galaxy import classify_galaxy_execution_status, galaxy_status_message
from bioagent.models import to_jsonable
from bioagent.research.intent_contract import PUBLICATION_GRADE_GATES
from bioagent.research.novelty import publication_grade_search_completed, sequence_similarity_evidence_available


"""Post-run verification planning.

v1 is deterministic and plan-only. It covers the paper compile path and gives
sequence/protein-family runs a claim-aware verification delta. The low-level
sequence report writer is intentionally out of scope for this first pass.

Tool-reality rule: only checks backed by existing Godsgate runners can ever be
classified feasible. Topology, coiled-coil prediction, family-scale synteny, and
partner-gene classification are blocked until local integrations exist.
"""


POST_RUN_VERIFICATION_SCHEMA_VERSION = "post_run_verification_plan/v1"

CHECK_SIMILARITY = "publication_grade_similarity_search"
CHECK_DOMAIN = "domain_profile_annotation"
CHECK_ALIGNMENT = "multiple_sequence_alignment"
CHECK_CLAIMVAL = "manuscript_claim_validation"
CHECK_TOPOLOGY = "formal_topology_prediction"
CHECK_COILEDCOIL = "coiled_coil_prediction"
CHECK_PROFILEHMM = "profile_hmm_build_and_search"
CHECK_PHYLOGENY = "phylogeny"
CHECK_STRUCTURE = "structure_similarity_search"
CHECK_SYNTENY = "family_scale_synteny"
CHECK_PARTNER = "partner_gene_classification"
CHECK_GALAXY = "galaxy_workflow_execution"

REAL_TOOL_CHECKS = {CHECK_SIMILARITY, CHECK_DOMAIN, CHECK_ALIGNMENT, CHECK_CLAIMVAL}
NO_TOOL_CHECKS = {CHECK_TOPOLOGY, CHECK_COILEDCOIL, CHECK_SYNTENY, CHECK_PARTNER}
CONDITIONAL_TOOL_CHECKS = {CHECK_PROFILEHMM, CHECK_PHYLOGENY, CHECK_STRUCTURE}

CANDIDATE_TOOLS = {
    CHECK_TOPOLOGY: ["TMbed", "Phobius", "DeepTMHMM"],
    CHECK_COILEDCOIL: ["NCOILS", "DeepCoil", "Paircoil2"],
    CHECK_PROFILEHMM: ["hmmbuild + hmmsearch (build_profile_hmm)"],
    CHECK_PHYLOGENY: ["IQ-TREE (run_phylogeny)", "GeneRax reconciliation (reconcile_gene_tree)"],
    CHECK_STRUCTURE: ["Foldseek (run_structure_search)", "AlphaFold DB lookup (fetch_alphafold_structure)"],
    CHECK_SYNTENY: ["MCScanX", "local GenBank neighborhood extraction"],
    CHECK_PARTNER: ["neighborhood domain annotation + defense-system classifier"],
    CHECK_SIMILARITY: ["NCBI remote BLAST (run_blast)", "DIAMOND", "publication-grade local BLAST DB"],
    CHECK_DOMAIN: ["hmmscan against Pfam-A (annotate_domains)"],
    CHECK_ALIGNMENT: ["MAFFT (run_alignment)", "Clustal Omega"],
    CHECK_CLAIMVAL: ["internal claim/evidence re-validation"],
    CHECK_GALAXY: ["Galaxy workflow/tool execution (valid API key + reachable server required)"],
}

BLOCKER_REMEDIATION = {
    "no_publication_grade_database": {
        "category": "database",
        "why": "The run only has seed or smoke-test BLAST data, so sequence similarity evidence is not publication-grade.",
        "fix_action": "Install or configure publication-grade BLAST data: python3 -m bioagent.cli datasets blast --database nr --install --config configs/system.toml",
        "rerun_command": "python3 -m bioagent.cli verify-run {run_dir}",
    },
    "non_publication_blast_databases": {
        "category": "database",
        "why": "Configured BLAST databases are not publication-grade.",
        "fix_action": "Replace seed BLAST databases with real nt/nr data: python3 -m bioagent.cli datasets blast --database nr --install --config configs/system.toml",
        "rerun_command": "python3 -m bioagent.cli verify-run {run_dir}",
    },
    "pfam_database_unavailable": {
        "category": "database",
        "why": "Pfam-A is unavailable, so domain/family support cannot be checked.",
        "fix_action": "Install Pfam-A and hmmpress indexes: python3 -m bioagent.cli datasets pfam --install --config configs/system.toml",
        "rerun_command": "python3 -m bioagent.cli verify-run {run_dir}",
    },
    "alignment_tool_unavailable": {
        "category": "tool",
        "why": "A multiple-sequence alignment runner is missing, so alignment evidence cannot be generated.",
        "fix_action": "Install MAFFT or Clustal Omega and confirm it with python3 -m bioagent.cli doctor --config configs/system.toml",
        "rerun_command": "python3 -m bioagent.cli verify-run {run_dir}",
    },
    "insufficient_homologs": {
        "category": "evidence",
        "why": "There are too few homologs to build a meaningful alignment.",
        "fix_action": "Broaden homolog discovery with publication-grade BLAST/remote BLAST, then rerun the analysis with the same input.",
        "rerun_command": "python3 -m bioagent.cli verify-run {run_dir}",
    },
    "source_topic_facets_missing": {
        "category": "evidence",
        "why": "Resolved sources do not cover the required topic facets.",
        "fix_action": "Inspect evidence/facet_coverage.json and rerun with narrower topic terms or additional facet-specific source queries.",
        "rerun_command": "python3 -m bioagent.cli verify-run {run_dir}",
    },
    "placeholder_dominated_evidence": {
        "category": "evidence",
        "why": "The evidence set is dominated by placeholders instead of resolved sources.",
        "fix_action": "Fix blocked literature/database connectors, then rerun the research workflow to collect resolved sources.",
        "rerun_command": "python3 -m bioagent.cli verify-run {run_dir}",
    },
    "sequence_similarity_evidence_missing": {
        "category": "evidence",
        "why": "The run lacks sequence similarity evidence needed for publication-grade sequence claims.",
        "fix_action": "Enable remote BLAST or install publication-grade local BLAST data, then rerun the sequence workflow.",
        "rerun_command": "python3 -m bioagent.cli verify-run {run_dir}",
    },
    "api_key_missing": {
        "category": "database",
        "why": "A connector or remote service needs an API key before it can return resolved evidence.",
        "fix_action": "Set the required GODSGATE_* API key environment variable or config value, then run doctor.",
        "rerun_command": "python3 -m bioagent.cli doctor --config configs/system.toml",
    },
    "auth_required_401": {
        "category": "galaxy",
        "why": "Galaxy was reachable but rejected the request with HTTP 401.",
        "fix_action": "Set a valid Galaxy API key for the selected server in configs/system.toml or the matching environment variable.",
        "rerun_command": "python3 -m bioagent.cli verify-run {run_dir}",
    },
    "auth_required_403": {
        "category": "galaxy",
        "why": "Galaxy authentication succeeded enough to reach the server but the account lacks permission for the requested action.",
        "fix_action": "Use a Galaxy account/API key with permission for the workflow/tool, or choose a permitted Galaxy server profile.",
        "rerun_command": "python3 -m bioagent.cli verify-run {run_dir}",
    },
    "galaxy_unavailable": {
        "category": "galaxy",
        "why": "The Galaxy server is not reachable or not configured.",
        "fix_action": "Check the Galaxy server URL/API key with python3 -m bioagent.cli doctor --config configs/system.toml",
        "rerun_command": "python3 -m bioagent.cli verify-run {run_dir}",
    },
    "no_local_tool_integration": {
        "category": "tool",
        "why": "Godsgate has no runnable local integration for this verification check yet.",
        "fix_action": "Add or enable a local runner/tool mapping for the blocked check, then rerun verification.",
        "rerun_command": "python3 -m bioagent.cli verify-run {run_dir}",
    },
    "citation_unverified": {
        "category": "citation",
        "why": "Citation DOI verification could not confirm the cited reference.",
        "fix_action": "Fix Crossref/network credentials or replace the citation with a DOI-resolvable source, then rerun the workflow.",
        "rerun_command": "python3 -m bioagent.cli verify-run {run_dir}",
    },
    "blocked_by_source": {
        "category": "evidence",
        "why": "A topic facet could not be covered because upstream sources were blocked.",
        "fix_action": "Resolve the blocked connector/source for that facet and rerun facet retrieval.",
        "rerun_command": "python3 -m bioagent.cli verify-run {run_dir}",
    },
    "uncovered": {
        "category": "evidence",
        "why": "A required topic facet has no resolved source coverage.",
        "fix_action": "Rerun with a narrower topic or add facet-specific query terms that can produce resolved evidence.",
        "rerun_command": "python3 -m bioagent.cli verify-run {run_dir}",
    },
    "profile_hmm_tool_unavailable": {
        "category": "tool",
        "why": "HMMER hmmbuild/hmmsearch is unavailable, so profile-HMM evidence cannot be generated.",
        "fix_action": "Install HMMER and confirm hmmbuild/hmmsearch are on PATH, then rerun verification.",
        "rerun_command": "python3 -m bioagent.cli verify-run {run_dir}",
    },
    "phylogeny_tool_unavailable": {
        "category": "tool",
        "why": "IQ-TREE/GeneRax capability is unavailable, so phylogenetic evidence cannot be generated.",
        "fix_action": "Install IQ-TREE 3 and optional GeneRax, confirm binaries are on PATH, then rerun verification.",
        "rerun_command": "python3 -m bioagent.cli verify-run {run_dir}",
    },
    "structure_search_tool_unavailable": {
        "category": "tool",
        "why": "Foldseek structure search is unavailable, so structural-similarity evidence cannot be generated.",
        "fix_action": "Install Foldseek with a local database, or enable Foldseek remote search, then rerun verification.",
        "rerun_command": "python3 -m bioagent.cli verify-run {run_dir}",
    },
    "structure_input_unavailable": {
        "category": "evidence",
        "why": "The run has no structure, accession record, or homolog evidence to use as a Foldseek query.",
        "fix_action": "Provide a UniProt accession or structure artifact, or rerun the sequence workflow until a query record is resolved.",
        "rerun_command": "python3 -m bioagent.cli verify-run {run_dir}",
    },
    "alignment_required": {
        "category": "tool",
        "why": "The blocked check needs an alignment artifact first.",
        "fix_action": "Generate multiple-sequence alignment evidence, then rerun verification.",
        "rerun_command": "python3 -m bioagent.cli verify-run {run_dir}",
    },
    "live_visible_missing": {
        "category": "galaxy",
        "why": "The capability is trusted in configuration but the selected Galaxy server does not expose it live.",
        "fix_action": "Import/promote the workflow or tool on the configured Galaxy server, then rerun the capability matrix.",
        "rerun_command": "python3 -m bioagent.cli capability-matrix --config configs/system.toml",
    },
    "planner_template_missing": {
        "category": "galaxy",
        "why": "The capability is visible but Godsgate has no safe planner template for it.",
        "fix_action": "Add a planner template with explicit input and output role bindings before auto-run.",
        "rerun_command": "python3 -m bioagent.cli capability-matrix --config configs/system.toml",
    },
    "end_to_end_smoke_tested_missing": {
        "category": "galaxy",
        "why": "The capability is visible but has not been validated by an end-to-end smoke test or trusted_validated registry entry.",
        "fix_action": "Run and record a successful smoke test, or keep the route review-required.",
        "rerun_command": "python3 -m bioagent.cli capability-matrix --config configs/system.toml",
    },
}

BLOCKER_PRIORITY = [
    "api_key_missing",
    "auth_required_401",
    "auth_required_403",
    "galaxy_unavailable",
    "placeholder_dominated_evidence",
    "source_topic_facets_missing",
    "blocked_by_source",
    "uncovered",
    "citation_unverified",
    "no_publication_grade_database",
    "non_publication_blast_databases",
    "sequence_similarity_evidence_missing",
    "pfam_database_unavailable",
    "alignment_tool_unavailable",
    "insufficient_homologs",
    "alignment_required",
    "profile_hmm_tool_unavailable",
    "phylogeny_tool_unavailable",
    "structure_search_tool_unavailable",
    "structure_input_unavailable",
    "no_local_tool_integration",
    "live_visible_missing",
    "planner_template_missing",
    "end_to_end_smoke_tested_missing",
]

READINESS_CONTRIBUTION = {
    CHECK_SIMILARITY: "homology",
    CHECK_DOMAIN: "family_membership",
    CHECK_ALIGNMENT: "alignment",
    CHECK_CLAIMVAL: "claim_support",
    CHECK_TOPOLOGY: "membrane_mechanism",
    CHECK_COILEDCOIL: "structural_mechanism",
    CHECK_PROFILEHMM: "broad_homolog_discovery",
    CHECK_PHYLOGENY: "common_ancestry",
    CHECK_STRUCTURE: "structural_homology",
    CHECK_SYNTENY: "genomic_context",
    CHECK_PARTNER: "defense_architecture",
    CHECK_GALAXY: "pipeline_execution",
}

CLAIM_CATEGORY_PATTERNS = {
    "membrane_effector": r"\b(membrane|transmembrane|pore[- ]?forming|pore|channel|effector)\b",
    "coiled_coil": r"coiled[- ]?coil",
    "homology_family": r"\b(homolog|homologous|ortholog|paralog|superfamily|gene family|protein family|common ancestry|evolutionarily related)\b",
    "novelty": r"\b(novel|novelty|previously (unknown|uncharacteri[sz]ed|undescribed|unreported)|new (protein|gene|family|mechanism|sequence)|first (report|description))\b",
    "defense_system": r"\b(anti[- ]?phage|antiphage|defen[cs]e (system|module|operon)|toxin[- ]?antitoxin|abortive infection|operon|synteny|gene neighbou?rhood)\b",
    "structural_homology": r"\b(structural homolog|structurally similar|structural similarity|structure-based|fold similarity|fold conservation|same fold|tertiary structure|tm[- ]?score|structural superposition)\b",
}

CATEGORY_REQUIRED_CHECKS = {
    "membrane_effector": [CHECK_TOPOLOGY],
    "coiled_coil": [CHECK_COILEDCOIL],
    "homology_family": [CHECK_SIMILARITY, CHECK_DOMAIN, CHECK_ALIGNMENT, CHECK_PROFILEHMM, CHECK_PHYLOGENY],
    "novelty": [CHECK_SIMILARITY, CHECK_PHYLOGENY],
    "defense_system": [CHECK_SYNTENY, CHECK_PARTNER],
    "structural_homology": [CHECK_STRUCTURE],
}

ALLOWED_WORDING = {
    "homology_family": "do not assert common ancestry or family membership; describe as a sequence-similarity candidate only",
    "membrane_effector": "candidate membrane-associated protein; do not assert pore-forming function",
    "coiled_coil": "do not assert a coiled-coil structural mechanism without prediction support",
    "novelty": "bounded novelty assessment only; do not claim absence from public databases",
    "structural_homology": "describe as a structural-similarity candidate from Foldseek/AlphaFold-DB; do not assert a shared fold or homology without structure-search support",
    "_medium_default": "candidate, not established",
    "_low_default": "supported by completed checks",
}


@dataclass(frozen=True)
class PostRunVerificationInputs:
    request_text: str
    intent_contract: dict | None
    readiness_tiers: dict
    submission_readiness: dict
    evidence_check: dict
    novelty_check: dict
    execution_decision: dict
    analysis_summary: dict
    execution_summary: dict
    capability_status: dict
    claims: list[dict]
    novelty_claims: list[dict]
    manuscript_text: str
    galaxy_jobs: list[dict] = field(default_factory=list)
    run_dir: str | None = None


def build_post_run_verification_plan(inputs: PostRunVerificationInputs) -> dict:
    run_kind = _derive_run_kind(inputs)
    requested_standard = _derive_requested_standard(inputs.intent_contract)
    readiness_tiers = _dict(inputs.readiness_tiers)
    current_status = _derive_current_status(run_kind, readiness_tiers, inputs)
    all_reasons = _strings(readiness_tiers.get("publication_blocking_reasons")) + _strings(readiness_tiers.get("hard_blocking_reasons"))
    hard_blocking_checks = set(_strings(readiness_tiers.get("hard_blocking_checks")))

    if _thin_inputs(inputs):
        status_reason = ["insufficient run artifacts to plan verification"]
        required_checks: set[str] = set()
        present_categories: set[str] = set()
    else:
        present_categories = _detect_categories(_combined_corpus(inputs))
        required_checks = _required_checks_for_categories(present_categories)
        if run_kind == "sequence_protein":
            required_checks.add(CHECK_SIMILARITY)
        if "claims_supported" in hard_blocking_checks:
            required_checks.add(CHECK_CLAIMVAL)
        if _galaxy_required(inputs, run_kind):
            required_checks.add(CHECK_GALAXY)
        status_reason = _status_reasons(inputs, all_reasons, required_checks)

    classifications = {check: _classify_check(check, inputs, hard_blocking_checks) for check in _all_relevant_checks(required_checks, inputs)}
    completed_checks = [
        _completed_check(check, str(payload.get("artifact") or ""))
        for check, payload in classifications.items()
        if payload.get("state") == "completed" and (check in required_checks or check in REAL_TOOL_CHECKS or check in CONDITIONAL_TOOL_CHECKS)
    ]

    claim_risk_table = _claim_risk_table(inputs, classifications, run_kind)
    missing_checks: list[dict[str, object]] = []
    feasible_next_checks: list[dict[str, object]] = []
    blocked_checks: list[dict[str, object]] = []
    for check in sorted(required_checks):
        payload = classifications.get(check) or _classify_check(check, inputs, hard_blocking_checks)
        if payload.get("state") == "completed":
            continue
        risk = _risk_for_check(check, claim_risk_table)
        blocked_by = str(payload.get("blocked_by") or "")
        reason_missing = "not_executed" if payload.get("state") == "feasible" else (blocked_by or "tool_unavailable")
        missing_checks.append(
            {
                "check": check,
                "required_for": _required_for(check, present_categories),
                "reason_missing": reason_missing,
                "claim_risk": risk,
            }
        )
        if payload.get("state") == "feasible":
            feasible_next_checks.append(
                {
                    "check": check,
                    "tool_candidates": list(CANDIDATE_TOOLS.get(check, [])),
                    "inputs_available": payload.get("inputs_available", True),
                    "expected_artifacts": list(payload.get("expected_artifacts", []) or []),
                    "auto_runnable": False,
                    "reason": "plan-only in v1; requires user confirmation",
                }
            )
        else:
            blocked_checks.append(
                {
                    "check": check,
                    "blocked_by": blocked_by or "tool_unavailable",
                    "candidate_tools": list(CANDIDATE_TOOLS.get(check, [])),
                }
            )

    plan = {
        "schema_version": POST_RUN_VERIFICATION_SCHEMA_VERSION,
        "run_dir": inputs.run_dir,
        "requested_standard": requested_standard,
        "current_status": current_status,
        "status_reason": status_reason,
        "blocking_reasons": _dedupe(all_reasons),
        "run_kind": run_kind,
        "completed_checks": completed_checks,
        "missing_checks": missing_checks,
        "feasible_next_checks": feasible_next_checks,
        "blocked_checks": blocked_checks,
        "claim_risk_table": claim_risk_table,
        "publication_readiness_delta": _publication_readiness_delta(readiness_tiers, feasible_next_checks, required_checks, classifications),
        "rerun_policy": {
            "auto_run_strengthening_pass": False,
            "emit_plan": True,
            "requires_user_confirmation": ["remote searches", "large database downloads", "long-running jobs"],
        },
    }
    plan["unblock_plan"] = build_unblock_plan(plan, inputs.capability_status)
    return plan


def build_unblock_plan(plan: dict, capability_status: dict) -> list[dict[str, object]]:
    """Build an ordered remediation checklist without changing readiness state."""

    reasons = _collect_unblock_reasons(plan, capability_status)
    if not reasons:
        return []
    run_dir = str(plan.get("run_dir") or "<run_dir>")
    ordered = sorted(_dedupe(reasons), key=lambda item: (BLOCKER_PRIORITY.index(item) if item in BLOCKER_PRIORITY else len(BLOCKER_PRIORITY), item))
    steps: list[dict[str, object]] = []
    for blocker in ordered:
        remediation = BLOCKER_REMEDIATION.get(blocker) or _generic_remediation(blocker)
        steps.append(
            {
                "order": len(steps) + 1,
                "category": str(remediation["category"]),
                "blocker": blocker,
                "why": str(remediation["why"]),
                "fix_action": str(remediation["fix_action"]).format(run_dir=run_dir),
                "rerun_command": str(remediation["rerun_command"]).format(run_dir=run_dir),
            }
        )
    return steps


def _collect_unblock_reasons(plan: dict, capability_status: dict) -> list[str]:
    reasons: list[str] = []
    for item in list(plan.get("blocked_checks", []) or []):
        blocked_by = str(_dict(item).get("blocked_by") or "").strip()
        if blocked_by:
            reasons.append(blocked_by)
    for item in list(plan.get("missing_checks", []) or []):
        reason = str(_dict(item).get("reason_missing") or "").strip()
        if reason and reason != "not_executed":
            reasons.append(reason)
    reasons.extend(_strings(plan.get("blocking_reasons")))
    for reason in _strings(plan.get("status_reason")):
        reasons.extend(_reasons_from_status_text(reason))
    reasons.extend(_reasons_from_capability_status(capability_status))
    return [reason for reason in _dedupe(reasons) if reason and reason != "no additional verification gaps detected"]


def _generic_remediation(blocker: str) -> dict[str, str]:
    return {
        "category": "evidence",
        "why": f"The verification plan reported blocker '{blocker}'.",
        "fix_action": f"Review {blocker} in the verification plan and fix the underlying evidence or configuration gap.",
        "rerun_command": "python3 -m bioagent.cli verify-run {run_dir}",
    }


def _reasons_from_status_text(value: str) -> list[str]:
    text = str(value or "").strip()
    lowered = text.lower()
    if not text:
        return []
    if text in BLOCKER_REMEDIATION:
        return [text]
    if re.fullmatch(r"[a-z0-9_]+", text):
        return [text]
    reasons: list[str] = []
    if "smoke-test" in lowered or "not publication-grade" in lowered:
        reasons.append("no_publication_grade_database")
    if "remote similarity search" in lowered or "sequence similarity evidence" in lowered:
        reasons.append("sequence_similarity_evidence_missing")
    if "placeholder-dominated" in lowered:
        reasons.append("placeholder_dominated_evidence")
    if "source_topic_facets_missing" in lowered:
        reasons.append("source_topic_facets_missing")
    if "citation_unverified" in lowered:
        reasons.append("citation_unverified")
    if "http 401" in lowered:
        reasons.append("auth_required_401")
    if "http 403" in lowered:
        reasons.append("auth_required_403")
    if "galaxy" in lowered and "unavailable" in lowered:
        reasons.append("galaxy_unavailable")
    return reasons


def _reasons_from_capability_status(value: object) -> list[str]:
    reasons: list[str] = []

    def visit(item: object) -> None:
        if isinstance(item, dict):
            payload = _dict(item)
            for key in ("blocker", "blocked_by", "reason"):
                reason = str(payload.get(key) or "").strip()
                if reason in BLOCKER_REMEDIATION:
                    reasons.append(reason)
            status = payload.get("http_status") or payload.get("status")
            if str(status) == "401":
                reasons.append("auth_required_401")
            if str(status) == "403":
                reasons.append("auth_required_403")
            for child in payload.values():
                visit(child)
        elif isinstance(item, list):
            for child in item:
                visit(child)

    visit(value)
    return reasons


def collect_inputs_from_run_dir(run_dir: str | Path) -> PostRunVerificationInputs:
    path = Path(run_dir)
    root = path.parent if path.name == "state.json" else path
    analysis = root / "analysis"
    quality = root / "quality_checks"
    evidence = root / "evidence"
    submission_readiness = _read_json(quality / "submission_readiness.json", {})
    analysis_summary = _read_json(analysis / "pipeline_state.json", {})
    state = _read_json(root / "state.json", {})
    request_text = str(
        analysis_summary.get("paper_question")
        or analysis_summary.get("query_input")
        or state.get("input_value")
        or ""
    )
    return PostRunVerificationInputs(
        request_text=request_text,
        intent_contract=_read_json(analysis / "intent_contract.json", None),
        readiness_tiers=_dict(submission_readiness).get("readiness_tiers", {}) if isinstance(submission_readiness, dict) else {},
        submission_readiness=_dict(submission_readiness),
        evidence_check=_read_json(quality / "evidence_quality.json", {}),
        novelty_check=_read_json(quality / "novelty_readiness.json", {}),
        execution_decision=_read_json(analysis / "workflow_decisions.json", {}),
        analysis_summary=_dict(analysis_summary),
        execution_summary=_read_json(analysis / "execution_summary.json", {}),
        capability_status=_read_json(root / "environment" / "capability_status.json", {}),
        claims=_read_json(evidence / "claims_matrix.json", []),
        novelty_claims=_read_json(evidence / "novelty_claims.json", []),
        manuscript_text=_read_text(root / "final_research_paper.md"),
        galaxy_jobs=_read_json(analysis / "galaxy_jobs.json", []),
        run_dir=str(root),
    )


def collect_inputs_from_context(context: object) -> PostRunVerificationInputs:
    state_store = getattr(context, "state_store", None)
    state = getattr(state_store, "state", None)
    state_context = _dict(getattr(state, "context", {}) if state is not None else {})
    output_dir = str(getattr(state, "output_dir", "") or "") or None
    paper_outputs = _dict(getattr(context, "paper_outputs", {}))
    manuscript_text = ""
    markdown_path = str(paper_outputs.get("markdown") or "")
    if markdown_path:
        manuscript_text = _read_text(Path(markdown_path))
    validation_report = getattr(context, "validation_report", None)
    readiness_tiers = _dict(getattr(validation_report, "readiness_tiers", {}) if validation_report is not None else {})
    intent_contract = getattr(context, "intent_contract", None)
    intent_payload = intent_contract.to_dict() if hasattr(intent_contract, "to_dict") else (dict(intent_contract) if isinstance(intent_contract, dict) else None)
    return PostRunVerificationInputs(
        request_text=str(getattr(context, "raw_input", "") or ""),
        intent_contract=intent_payload,
        readiness_tiers=readiness_tiers,
        submission_readiness={},
        evidence_check=_dict(state_context.get("evidence_check", getattr(context, "evidence_quality", {}))),
        novelty_check=_dict(getattr(context, "novelty_check", {}) or state_context.get("novelty_check", {})),
        execution_decision=_dict(getattr(context, "execution_decision", {}) or {}),
        analysis_summary=_dict(getattr(context, "analysis", {}) or {}),
        execution_summary={},
        capability_status=_dict(getattr(context, "capability_status", {}) or {}),
        claims=[_dict(to_jsonable(item)) for item in list(getattr(context, "claims", []) or [])],
        novelty_claims=[_dict(item) for item in list(getattr(context, "novelty_claims", []) or [])],
        manuscript_text=manuscript_text,
        galaxy_jobs=[_dict(to_jsonable(item)) for item in list(getattr(context, "galaxy_jobs", []) or [])],
        run_dir=output_dir,
    )


def write_post_run_verification_outputs(run_dir: str | Path, plan: dict) -> dict[str, str]:
    root = Path(run_dir)
    analysis = root / "analysis"
    quality = root / "quality_checks"
    analysis.mkdir(parents=True, exist_ok=True)
    quality.mkdir(parents=True, exist_ok=True)
    plan_json = analysis / "post_run_verification_plan.json"
    plan_md = analysis / "post_run_verification_plan.md"
    readiness_json = quality / "post_run_verification_readiness.json"
    plan_json.write_text(json.dumps(to_jsonable(plan), indent=2, sort_keys=True), encoding="utf-8")
    plan_md.write_text(render_post_run_verification_markdown(plan), encoding="utf-8")
    readiness_payload = {
        "schema_version": plan.get("schema_version"),
        "current_status": plan.get("current_status"),
        "requested_standard": plan.get("requested_standard"),
        "completed_check_count": len(list(plan.get("completed_checks", []) or [])),
        "missing_check_count": len(list(plan.get("missing_checks", []) or [])),
        "feasible_check_count": len(list(plan.get("feasible_next_checks", []) or [])),
        "blocked_check_count": len(list(plan.get("blocked_checks", []) or [])),
        "publication_readiness_delta": plan.get("publication_readiness_delta", {}),
        "rerun_policy": plan.get("rerun_policy", {}),
    }
    readiness_json.write_text(json.dumps(to_jsonable(readiness_payload), indent=2, sort_keys=True), encoding="utf-8")
    return {"plan_json": str(plan_json), "plan_md": str(plan_md), "readiness_json": str(readiness_json)}


def render_post_run_verification_markdown(plan: dict) -> str:
    lines = [
        "# Post-run verification plan",
        "",
        f"- Requested standard: `{plan.get('requested_standard', 'unknown')}`",
        f"- Current status: `{plan.get('current_status', 'unknown')}`",
        f"- Run kind: `{plan.get('run_kind', 'unknown')}`",
    ]
    reasons = _strings(plan.get("status_reason"))
    if reasons:
        lines.append("- Status reason: " + "; ".join(reasons))
    lines.append("")
    lines.extend(_markdown_unblock_plan(plan.get("unblock_plan", []), heading_level=2))
    lines.extend(_markdown_check_list("Completed checks", plan.get("completed_checks", []), detail_key="readiness_contribution"))
    lines.extend(_markdown_check_list("Missing checks", plan.get("missing_checks", []), detail_key="reason_missing"))
    lines.extend(_markdown_check_list("Feasible next checks", plan.get("feasible_next_checks", []), detail_key="reason"))
    lines.extend(_markdown_check_list("Blocked checks", plan.get("blocked_checks", []), detail_key="blocked_by"))
    risks = list(plan.get("claim_risk_table", []) or [])
    if risks:
        lines.extend(["", "## Claim risk table"])
        for risk in risks:
            lines.append(f"- `{risk.get('risk', 'unknown')}` {risk.get('claim_id', '')}: {risk.get('allowed_wording', '')}")
    lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_verification_plan_section(plan: dict) -> str:
    if not any(list(plan.get(key, []) or []) for key in ("missing_checks", "feasible_next_checks", "blocked_checks")):
        return ""
    lines = [
        "## Verification plan (post-run)",
        "",
        f"Current status: `{plan.get('current_status', 'unknown')}`.",
    ]
    reasons = _strings(plan.get("status_reason"))
    if reasons:
        lines.append("Reason: " + "; ".join(reasons) + ".")
    lines.extend(_markdown_unblock_plan(plan.get("unblock_plan", []), heading_level=3))
    lines.extend(_markdown_check_list("Feasible next checks", plan.get("feasible_next_checks", []), detail_key="reason"))
    lines.extend(_markdown_check_list("Blocked checks", plan.get("blocked_checks", []), detail_key="blocked_by"))
    risks = list(plan.get("claim_risk_table", []) or [])
    if risks:
        lines.extend(["", "### Claim-risk notes"])
        for risk in risks[:5]:
            missing = ", ".join(_strings(risk.get("missing_evidence")))
            suffix = f" Missing: {missing}." if missing else ""
            lines.append(f"- `{risk.get('risk', 'unknown')}` {risk.get('claim_id', '')}: {risk.get('allowed_wording', '')}.{suffix}")
    return "\n".join(lines).rstrip() + "\n"


def _markdown_unblock_plan(items: object, *, heading_level: int) -> list[str]:
    steps = list(items or [])
    if not steps:
        return []
    prefix = "#" * max(1, int(heading_level))
    lines = ["", f"{prefix} Shortest path to unblock"]
    for item in steps:
        payload = _dict(item)
        lines.append(
            f"{int(payload.get('order') or 0)}. `{payload.get('blocker', 'unknown')}` "
            f"({payload.get('category', 'evidence')}): {payload.get('fix_action', '')} "
            f"Re-run: `{payload.get('rerun_command', '')}`"
        )
    return lines


def _derive_run_kind(inputs: PostRunVerificationInputs) -> str:
    analysis = _dict(inputs.analysis_summary)
    execution = _dict(inputs.execution_summary)
    mode = str(analysis.get("mode", "") or "").lower()
    subtype = str(analysis.get("analysis_subtype", "") or execution.get("analysis_subtype", "") or "").lower()
    input_type = str(execution.get("input_type", "") or "").lower()
    if (
        mode in {"local_pipeline", "sequence_pipeline_local", "sequence_pipeline_galaxy"}
        or subtype == "sequence"
        or input_type in {"sequence", "accession"}
        or "record" in analysis
        or "top_hits" in analysis
    ):
        return "sequence_protein"
    if analysis or execution:
        return "non_sequence"
    return "unknown"


def _derive_requested_standard(intent_contract: dict | None) -> str:
    contract = _dict(intent_contract)
    if not contract:
        return "feasibility_or_review_plan"
    paper_type = str(contract.get("paper_type", "") or "")
    if paper_type == "feasibility_or_review_plan" or contract.get("blocking_issues"):
        return "feasibility_or_review_plan"
    if paper_type in {"original_research", "novel_synthesis_preprint"} or bool(contract.get("novelty_required")):
        return "preprint_worthy"
    required_gates = set(_strings(contract.get("required_gates")))
    if required_gates & set(PUBLICATION_GRADE_GATES):
        return "publication_grade_report"
    return "cautious_report"


def _derive_current_status(run_kind: str, readiness_tiers: dict, inputs: PostRunVerificationInputs) -> str:
    publication_grade = bool(readiness_tiers.get("publication_grade"))
    answer_ready = bool(readiness_tiers.get("answer_ready"))
    publication_reasons = set(_strings(readiness_tiers.get("publication_blocking_reasons")))
    similarity_limited = (
        run_kind == "sequence_protein"
        and (
            _seed_only_blast(inputs.capability_status, inputs.analysis_summary)
            or "sequence_similarity_evidence_missing" in publication_reasons
        )
    )
    if publication_grade:
        return "publication_grade"
    if answer_ready:
        return "exploratory_not_publication_grade" if similarity_limited else "answer_ready_not_publication_grade"
    return "exploratory_not_publication_grade" if similarity_limited else "blocked_not_answer_ready"


def _status_reasons(inputs: PostRunVerificationInputs, readiness_reasons: list[str], required_checks: set[str]) -> list[str]:
    reasons: list[str] = []
    reason_set = set(readiness_reasons)
    if {"non_publication_blast_databases", "blast_nt", "blast_nr"} & reason_set or _seed_only_blast(inputs.capability_status, inputs.analysis_summary):
        reasons.append("local BLAST databases are smoke-test seeds (not publication-grade)")
    if _remote_search_failed(inputs.analysis_summary, inputs.capability_status):
        reasons.append("remote similarity search timed out or failed")
    if "sequence_similarity_evidence_missing" in reason_set:
        reasons.append("sequence similarity evidence is incomplete")
    if "minimum_relevant_resolved_sources" in reason_set:
        reasons.append("insufficient resolved literature/database evidence")
    if "placeholder_dominated_evidence" in reason_set:
        reasons.append("evidence is placeholder-dominated")
    if CHECK_GALAXY in required_checks and not _check_completed(CHECK_GALAXY, inputs, set()):
        reasons.append(galaxy_status_message(_galaxy_status(inputs)))
    for check in sorted(required_checks & NO_TOOL_CHECKS):
        reasons.append(f"{_human_label(check)} not run")
    return _dedupe(reasons) or ["no additional verification gaps detected"]


def _galaxy_required(inputs: PostRunVerificationInputs, run_kind: str) -> bool:
    if list(inputs.galaxy_jobs or []):
        return True
    execution_decision = _dict(inputs.execution_decision)
    execution_summary = _dict(inputs.execution_summary)
    route_branch_text = " ".join(
        str(value)
        for value in (
            execution_decision.get("route"),
            execution_decision.get("branch"),
            execution_decision.get("execution_mode"),
            execution_summary.get("route"),
            execution_summary.get("branch"),
            execution_summary.get("execution_mode"),
        )
    ).lower()
    if "galaxy" in route_branch_text:
        return True
    galaxy = _dict(_dict(inputs.capability_status).get("galaxy"))
    needs_pipeline = bool(execution_decision.get("needs_pipeline") or execution_summary.get("needs_pipeline"))
    return bool(run_kind == "non_sequence" and needs_pipeline and galaxy.get("configured"))


def _galaxy_status(inputs: PostRunVerificationInputs) -> dict[str, object]:
    galaxy = _dict(_dict(inputs.capability_status).get("galaxy"))
    if not any(key in galaxy for key in ("service_reachable", "reachable", "authenticated")):
        servers = _dict(galaxy.get("servers"))
        selected = None
        for raw in servers.values():
            server = _dict(raw)
            if server.get("blocker"):
                selected = server
                break
            if selected is None:
                selected = server
        if selected is not None:
            galaxy = selected
    return classify_galaxy_execution_status(galaxy, inputs.galaxy_jobs)


def _required_checks_for_categories(categories: set[str]) -> set[str]:
    checks: set[str] = set()
    for category in categories:
        checks.update(CATEGORY_REQUIRED_CHECKS.get(category, []))
    if CHECK_PROFILEHMM in checks:
        checks.add(CHECK_ALIGNMENT)
    return checks


def _all_relevant_checks(required_checks: set[str], inputs: PostRunVerificationInputs) -> set[str]:
    checks = set(required_checks)
    for check in REAL_TOOL_CHECKS | CONDITIONAL_TOOL_CHECKS:
        if _check_completed(check, inputs, set()):
            checks.add(check)
    return checks


def _classify_check(check: str, inputs: PostRunVerificationInputs, hard_blocking_checks: set[str]) -> dict[str, object]:
    if _check_completed(check, inputs, hard_blocking_checks):
        return {"state": "completed", "artifact": _artifact_for_check(check)}
    if check == CHECK_GALAXY:
        status = _galaxy_status(inputs)
        if status.get("status") == "ready":
            return {"state": "feasible", "expected_artifacts": ["analysis/galaxy_jobs.json"], "inputs_available": True}
        return {"state": "blocked", "blocked_by": status.get("blocker") or "galaxy_unavailable"}
    if check in NO_TOOL_CHECKS:
        return {"state": "blocked", "blocked_by": "no_local_tool_integration"}
    capability = _dict(inputs.capability_status)
    if check == CHECK_PHYLOGENY:
        if not bool(_dict(capability.get("phylogeny")).get("ready")):
            return {"state": "blocked", "blocked_by": "phylogeny_tool_unavailable"}
        if not _alignment_evidence_available(inputs):
            return {"state": "blocked", "blocked_by": "alignment_required", "inputs_available": False}
        return {"state": "feasible", "expected_artifacts": ["analysis/phylogeny_summary.json"], "inputs_available": True}
    if check == CHECK_PROFILEHMM:
        if not bool(_dict(capability.get("profile_hmm")).get("ready")):
            return {"state": "blocked", "blocked_by": "profile_hmm_tool_unavailable"}
        if not _alignment_evidence_available(inputs):
            return {"state": "blocked", "blocked_by": "alignment_required", "inputs_available": False}
        return {"state": "feasible", "expected_artifacts": ["analysis/profile_hmm_summary.json"], "inputs_available": True}
    if check == CHECK_STRUCTURE:
        if not bool(_dict(capability.get("structure_search")).get("ready")):
            return {"state": "blocked", "blocked_by": "structure_search_tool_unavailable"}
        if not _structure_input_available(inputs):
            return {"state": "blocked", "blocked_by": "structure_input_unavailable", "inputs_available": False}
        return {"state": "feasible", "expected_artifacts": ["analysis/structure_search_summary.json"], "inputs_available": True}
    if check == CHECK_SIMILARITY:
        if _remote_blast_ready(capability) or _publication_ready_blast(capability):
            return {"state": "feasible", "expected_artifacts": ["analysis/pipeline_state.json"], "inputs_available": True}
        return {"state": "blocked", "blocked_by": "no_publication_grade_database"}
    if check == CHECK_DOMAIN:
        if bool(_dict(capability.get("pfam")).get("ready")):
            return {"state": "feasible", "expected_artifacts": ["analysis/pipeline_state.json"], "inputs_available": True}
        return {"state": "blocked", "blocked_by": "pfam_database_unavailable"}
    if check == CHECK_ALIGNMENT:
        if not bool(_dict(capability.get("alignment")).get("ready")):
            return {"state": "blocked", "blocked_by": "alignment_tool_unavailable", "inputs_available": False}
        if _homolog_count(inputs.analysis_summary) < 2:
            return {"state": "blocked", "blocked_by": "insufficient_homologs", "inputs_available": False}
        return {"state": "feasible", "expected_artifacts": ["analysis/alignment_summary.json"], "inputs_available": True}
    if check == CHECK_CLAIMVAL:
        return {"state": "feasible", "expected_artifacts": ["quality_checks/unsupported_claims.json"], "inputs_available": True}
    return {"state": "blocked", "blocked_by": "tool_unavailable"}


def _check_completed(check: str, inputs: PostRunVerificationInputs, hard_blocking_checks: set[str]) -> bool:
    analysis = _dict(inputs.analysis_summary)
    if check == CHECK_GALAXY:
        return _galaxy_status(inputs).get("status") == "completed"
    if check == CHECK_SIMILARITY:
        return sequence_similarity_evidence_available(analysis) or publication_grade_search_completed(analysis)
    if check == CHECK_DOMAIN:
        return bool(list(analysis.get("domains", []) or []))
    if check == CHECK_ALIGNMENT:
        if analysis.get("alignment"):
            return True
        if inputs.run_dir and (Path(inputs.run_dir) / "analysis" / "alignment_summary.json").exists():
            return True
        return False
    if check == CHECK_PHYLOGENY:
        if analysis.get("phylogeny"):
            return True
        if inputs.run_dir and (Path(inputs.run_dir) / "analysis" / "phylogeny_summary.json").exists():
            return True
        return False
    if check == CHECK_PROFILEHMM:
        if analysis.get("profile_hmm"):
            return True
        if inputs.run_dir and (Path(inputs.run_dir) / "analysis" / "profile_hmm_summary.json").exists():
            return True
        return False
    if check == CHECK_STRUCTURE:
        if analysis.get("structure_search"):
            return True
        if inputs.run_dir and (Path(inputs.run_dir) / "analysis" / "structure_search_summary.json").exists():
            return True
        return False
    if check == CHECK_CLAIMVAL:
        return "claims_supported" not in hard_blocking_checks
    return False


def _completed_check(check: str, artifact: str) -> dict[str, object]:
    return {
        "check": check,
        "status": "completed",
        "evidence_artifact": artifact,
        "readiness_contribution": READINESS_CONTRIBUTION.get(check, "verification"),
    }


def _claim_risk_table(inputs: PostRunVerificationInputs, classifications: dict[str, dict[str, object]], run_kind: str) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    claim_payloads = [_dict(item) for item in list(inputs.claims or [])]
    novelty_payloads = [_dict(item) for item in list(inputs.novelty_claims or [])]
    for index, claim in enumerate([*claim_payloads, *novelty_payloads], start=1):
        text = str(claim.get("claim") or "")
        categories = _detect_categories(text)
        required = _required_checks_for_categories(categories)
        if run_kind == "sequence_protein" and categories & {"homology_family", "novelty"}:
            required.add(CHECK_SIMILARITY)
        missing = sorted(check for check in required if (classifications.get(check) or {}).get("state") != "completed")
        risk = "low"
        if missing:
            risk = "high" if any(check in NO_TOOL_CHECKS for check in missing) and categories & {"homology_family", "novelty", "membrane_effector"} else "medium"
        rows.append(
            {
                "claim_id": str(claim.get("claim_id") or f"C-{index:03d}"),
                "claim": text,
                "risk": risk,
                "missing_evidence": missing,
                "allowed_wording": _allowed_wording(categories, risk),
            }
        )
    return rows


def _publication_readiness_delta(
    readiness_tiers: dict,
    feasible_next_checks: list[dict[str, object]],
    required_checks: set[str],
    classifications: dict[str, dict[str, object]],
) -> dict[str, object]:
    if bool(readiness_tiers.get("publication_grade")):
        current = "publication_grade"
        after = "already_publication_grade"
    else:
        current = "answer_ready" if bool(readiness_tiers.get("answer_ready")) else "blocked"
        after = "stronger_computational_preprint_candidate_if_checks_pass" if feasible_next_checks else "unchanged_no_feasible_checks"
    limitations = ["wet-lab validation is outside computational scope"]
    if required_checks & NO_TOOL_CHECKS:
        limitations.append("membrane topology, coiled-coil, family-scale synteny, and partner-gene classification checks require tool integrations not present in this deployment")
    if CHECK_SIMILARITY in required_checks and (classifications.get(CHECK_SIMILARITY) or {}).get("state") != "completed":
        limitations.append("public-database search scope may remain incomplete")
    return {"current": current, "after_feasible_checks": after, "irreducible_limitations": limitations}


def _detect_categories(text: str) -> set[str]:
    return {
        category
        for category, pattern in CLAIM_CATEGORY_PATTERNS.items()
        if re.search(pattern, str(text or ""), re.IGNORECASE)
    }


def _combined_corpus(inputs: PostRunVerificationInputs) -> str:
    parts = [inputs.request_text, inputs.manuscript_text]
    parts.extend(str(_dict(claim).get("claim", "")) for claim in list(inputs.claims or []))
    parts.extend(str(_dict(claim).get("claim", "")) for claim in list(inputs.novelty_claims or []))
    return "\n".join(parts)


def _required_for(check: str, categories: set[str]) -> list[str]:
    return sorted(category for category in categories if check in CATEGORY_REQUIRED_CHECKS.get(category, []))


def _risk_for_check(check: str, claim_risk_table: list[dict[str, object]]) -> str:
    risks = [
        str(row.get("risk"))
        for row in claim_risk_table
        if check in set(_strings(row.get("missing_evidence")))
    ]
    if "high" in risks:
        return "high"
    if "medium" in risks:
        return "medium"
    return "medium"


def _allowed_wording(categories: set[str], risk: str) -> str:
    for category in ("homology_family", "membrane_effector", "coiled_coil", "novelty", "structural_homology"):
        if category in categories:
            return ALLOWED_WORDING[category]
    return ALLOWED_WORDING["_low_default"] if risk == "low" else ALLOWED_WORDING["_medium_default"]


def _artifact_for_check(check: str) -> str:
    if check == CHECK_GALAXY:
        return "analysis/galaxy_jobs.json"
    if check in {CHECK_SIMILARITY, CHECK_DOMAIN}:
        return "analysis/pipeline_state.json"
    if check == CHECK_ALIGNMENT:
        return "analysis/alignment_summary.json"
    if check == CHECK_PHYLOGENY:
        return "analysis/phylogeny_summary.json"
    if check == CHECK_PROFILEHMM:
        return "analysis/profile_hmm_summary.json"
    if check == CHECK_STRUCTURE:
        return "analysis/structure_search_summary.json"
    if check == CHECK_CLAIMVAL:
        return "quality_checks/unsupported_claims.json"
    return "analysis/post_run_verification_plan.json"


def _seed_only_blast(capability_status: dict, analysis_summary: dict) -> bool:
    if publication_grade_search_completed(_dict(analysis_summary)):
        return False
    return not _publication_ready_blast(capability_status)


def _publication_ready_blast(capability_status: dict) -> bool:
    capability = _dict(capability_status)
    for name in ("blast_nt", "blast_nr"):
        payload = _dict(capability.get(name))
        metadata = _dict(payload.get("metadata"))
        if bool(metadata.get("publication_ready")):
            return True
    return False


def _remote_blast_ready(capability_status: dict) -> bool:
    return bool(_dict(_dict(capability_status).get("remote_blast")).get("ready"))


def _remote_search_failed(analysis_summary: dict, capability_status: dict) -> bool:
    analysis = _dict(analysis_summary)
    for error in _strings(analysis.get("errors")):
        normalized = error.lower()
        if any(token in normalized for token in ("timed out", "timeout", "non-zero exit status 255", "remote")):
            return True
    for entry in list(analysis.get("search_provenance", []) or []):
        payload = _dict(entry)
        text = " ".join(_strings([payload.get("status"), payload.get("error_kind"), payload.get("error")])).lower()
        if "timeout" in text or "remote_timeout" in text:
            return True
    return False


def _homolog_count(analysis_summary: dict) -> int:
    analysis = _dict(analysis_summary)
    for key in ("top_hits", "ranked_hits"):
        hits = list(analysis.get(key, []) or [])
        if hits:
            return len(hits)
    return 0


def _alignment_evidence_available(inputs: PostRunVerificationInputs) -> bool:
    return _check_completed(CHECK_ALIGNMENT, inputs, set()) or _homolog_count(inputs.analysis_summary) >= 2


def _structure_input_available(inputs: PostRunVerificationInputs) -> bool:
    analysis = _dict(inputs.analysis_summary)
    if analysis.get("structure_query") or analysis.get("record") or analysis.get("structure"):
        return True
    return _homolog_count(inputs.analysis_summary) >= 1


def _human_label(check_id: str) -> str:
    return check_id.replace("_", " ")


def _markdown_check_list(title: str, items: object, *, detail_key: str) -> list[str]:
    rows = list(items or []) if isinstance(items, list) else []
    if not rows:
        return []
    lines = ["", f"### {title}"]
    for item in rows:
        payload = _dict(item)
        detail = payload.get(detail_key)
        suffix = f" - {detail}" if detail else ""
        lines.append(f"- `{payload.get('check', 'unknown')}`{suffix}")
    return lines


def _thin_inputs(inputs: PostRunVerificationInputs) -> bool:
    return not any(
        [
            inputs.request_text,
            inputs.intent_contract,
            inputs.readiness_tiers,
            inputs.submission_readiness,
            inputs.evidence_check,
            inputs.novelty_check,
            inputs.execution_decision,
            inputs.analysis_summary,
            inputs.execution_summary,
            inputs.capability_status,
            inputs.claims,
            inputs.novelty_claims,
            inputs.galaxy_jobs,
            inputs.manuscript_text,
        ]
    )


def _read_json(path: Path, default: Any) -> Any:
    try:
        if not path.exists():
            return default
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _read_text(path: str | Path) -> str:
    try:
        return Path(path).read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return ""


def _dict(value: object) -> dict:
    return dict(value) if isinstance(value, dict) else {}


def _strings(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return [str(item) for item in value if str(item)]
    return [str(value)] if str(value) else []


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result
