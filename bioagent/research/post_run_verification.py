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
classified feasible. Topology, coiled-coil prediction, custom profile-HMM
build/search, phylogeny, family-scale synteny, and partner-gene classification
are blocked until local integrations exist.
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
CHECK_SYNTENY = "family_scale_synteny"
CHECK_PARTNER = "partner_gene_classification"
CHECK_GALAXY = "galaxy_workflow_execution"

REAL_TOOL_CHECKS = {CHECK_SIMILARITY, CHECK_DOMAIN, CHECK_ALIGNMENT, CHECK_CLAIMVAL}
NO_TOOL_CHECKS = {CHECK_TOPOLOGY, CHECK_COILEDCOIL, CHECK_PROFILEHMM, CHECK_PHYLOGENY, CHECK_SYNTENY, CHECK_PARTNER}

CANDIDATE_TOOLS = {
    CHECK_TOPOLOGY: ["TMbed", "Phobius", "DeepTMHMM"],
    CHECK_COILEDCOIL: ["NCOILS", "DeepCoil", "Paircoil2"],
    CHECK_PROFILEHMM: ["hmmbuild", "hmmsearch (HMMER)"],
    CHECK_PHYLOGENY: ["IQ-TREE", "RAxML", "FastTree"],
    CHECK_SYNTENY: ["MCScanX", "local GenBank neighborhood extraction"],
    CHECK_PARTNER: ["neighborhood domain annotation + defense-system classifier"],
    CHECK_SIMILARITY: ["NCBI remote BLAST (run_blast)", "DIAMOND", "publication-grade local BLAST DB"],
    CHECK_DOMAIN: ["hmmscan against Pfam-A (annotate_domains)"],
    CHECK_ALIGNMENT: ["MAFFT (run_alignment)", "Clustal Omega"],
    CHECK_CLAIMVAL: ["internal claim/evidence re-validation"],
    CHECK_GALAXY: ["Galaxy workflow/tool execution (valid API key + reachable server required)"],
}

READINESS_CONTRIBUTION = {
    CHECK_SIMILARITY: "homology",
    CHECK_DOMAIN: "family_membership",
    CHECK_ALIGNMENT: "alignment",
    CHECK_CLAIMVAL: "claim_support",
    CHECK_TOPOLOGY: "membrane_mechanism",
    CHECK_COILEDCOIL: "structural_mechanism",
    CHECK_PROFILEHMM: "broad_homolog_discovery",
    CHECK_PHYLOGENY: "common_ancestry",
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
}

CATEGORY_REQUIRED_CHECKS = {
    "membrane_effector": [CHECK_TOPOLOGY],
    "coiled_coil": [CHECK_COILEDCOIL],
    "homology_family": [CHECK_SIMILARITY, CHECK_DOMAIN, CHECK_ALIGNMENT, CHECK_PROFILEHMM, CHECK_PHYLOGENY],
    "novelty": [CHECK_SIMILARITY, CHECK_PHYLOGENY],
    "defense_system": [CHECK_SYNTENY, CHECK_PARTNER],
}

ALLOWED_WORDING = {
    "homology_family": "do not assert common ancestry or family membership; describe as a sequence-similarity candidate only",
    "membrane_effector": "candidate membrane-associated protein; do not assert pore-forming function",
    "coiled_coil": "do not assert a coiled-coil structural mechanism without prediction support",
    "novelty": "bounded novelty assessment only; do not claim absence from public databases",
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
        if payload.get("state") == "completed" and (check in required_checks or check in REAL_TOOL_CHECKS)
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
        "requested_standard": requested_standard,
        "current_status": current_status,
        "status_reason": status_reason,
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
    return plan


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
    for check in REAL_TOOL_CHECKS:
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
        limitations.append("membrane topology, coiled-coil, phylogeny, synteny, and custom profile-HMM checks require tool integrations not present in this deployment")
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
    for category in ("homology_family", "membrane_effector", "coiled_coil", "novelty"):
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
