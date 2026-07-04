from __future__ import annotations

import ast
from dataclasses import dataclass, field
from typing import Any
from pathlib import Path
import json

from bioagent.integrations.alignment import AlignmentUnavailableError
from bioagent.integrations.blast import BlastPrerequisiteError
from bioagent.integrations.galaxy import GalaxyIntegrationError, GalaxyToolReviewRequired, GalaxyWorkflowReviewRequired
from bioagent.integrations.http_client import is_placeholder_email
from bioagent.export.repo_packager import package_repo_export
from bioagent.export.run_index import write_run_index
from bioagent.figures.evidence_summary import generate_evidence_summary_figure
from bioagent.figures.table_renderer import generate_tables
from bioagent.figures.workflow_diagram import generate_workflow_figure
from bioagent.models import (
    AlignmentSummary,
    BlastHit,
    CitationRecord,
    ClaimRecord,
    DomainAnnotation,
    FigurePlan,
    FunctionHypothesis,
    ManuscriptPlan,
    PaperValidationReport,
    PipelineState,
    ResearchPlan,
    EntityEvidence,
    SectionDraft,
    SequenceRecord,
    SequenceType,
    SourceRecord,
    TablePlan,
    to_jsonable,
)
from bioagent.pipeline.alignment_analysis import summarize_alignment_output
from bioagent.pipeline.bulk_rnaseq import analyze_bulk_rnaseq_contract, load_bulk_rnaseq_contract
from bioagent.pipeline.galaxy_contracts import can_load_dynamic_galaxy_contract, load_dynamic_galaxy_contract
from bioagent.pipeline.convergence import build_evidence_state, summarize_pass_delta
from bioagent.pipeline.domains import DomainPrerequisiteError
from bioagent.pipeline.hit_analysis import analyze_hits, is_placeholder_blast_hit
from bioagent.pipeline.input_parser import parse_input
from bioagent.pipeline.preprocessing import preprocess_sequence
from bioagent.pipeline.reporting import write_report
from bioagent.pipeline.retrieval import InvalidIdentifierError, OrganismHintRequiredError
from bioagent.pipeline.state import StateStore
from bioagent.research import (
    build_citations,
    build_claims_matrix,
    build_database_evidence_bundle,
    build_database_sources,
    build_literature_sources,
    build_novelty_claims,
    build_intent_profile,
    build_research_plan,
    decide_pipeline_need,
    ManuscriptIntentContract,
    novelty_claim_records,
    rank_sources,
    summarize_sources,
    write_citation_outputs,
    write_claim_outputs,
    write_novelty_outputs,
    write_source_outputs,
)
from bioagent.research.evidence_graph import write_evidence_artifacts
from bioagent.research.evidence_contract import EvidenceContract, build_evidence_contract
from bioagent.research.citation_verification import verify_citations, write_citation_errors
from bioagent.research.execution import build_capability_status, decide_execution_mode, derive_pipeline_run_status, write_execution_artifacts
from bioagent.research.intent_contract import (
    IntentContractError,
    explicit_novelty_requested,
    gates_for_paper_type,
    normalize_novelty_opt_in_contract,
    novelty_mode_for_contract,
    required_gates_for_contract,
)
from bioagent.research.novelty import assess_novelty, _is_publication_grade_hit
from bioagent.research.post_run_verification import (
    build_post_run_verification_plan,
    collect_inputs_from_context,
    render_verification_plan_section,
    write_post_run_verification_outputs,
)
from bioagent.research.source_relevance import apply_source_relevance
from bioagent.research.literature_connectors import NetworkIdentity
from bioagent.research.validators import (
    build_finish_validation_report,
    collect_blocking_reasons,
    validate_citations,
    validate_claims,
    validate_evidence_quality,
    validate_limitations,
    validate_methods,
    validate_novelty,
    validate_reproducibility,
    validate_results,
    validate_style,
    write_extended_validation_outputs,
)
from bioagent.workflow.schema import WorkflowConfig, WorkflowRule
from bioagent.writing.compiler import compile_manuscript, write_validation_outputs
from bioagent.writing.manuscript_plan import build_manuscript_plan
from bioagent.writing.section_writers import draft_sections
from bioagent.writing.style_profile import apply_style_profile, check_style_drift, extract_style_profile, write_style_profile


@dataclass
class WorkflowContext:
    raw_input: str
    agent_name: str
    workflow: WorkflowConfig
    state_store: StateStore
    decisions: list[dict[str, object]] = field(default_factory=list)
    parsed: Any = None
    record: SequenceRecord | None = None
    preprocessing: dict[str, object] | None = None
    homology: dict[str, object] | None = None
    analysis: dict[str, object] | None = None
    domains: list[DomainAnnotation] = field(default_factory=list)
    inference: FunctionHypothesis | None = None
    inference_quality: dict[str, object] = field(default_factory=dict)
    entity_evidence: EntityEvidence | None = None
    alignment: AlignmentSummary | None = None
    evidence_quality: dict[str, object] = field(default_factory=dict)
    environment_warnings: list[dict[str, str]] = field(default_factory=list)
    alignment_decision: dict[str, object] | None = None
    analysis_mode: str = "strict"
    workflow_iterations: int = 1
    pass_counters: dict[str, int] = field(default_factory=lambda: {"initial_pass": 1, "convergence_passes_completed": 0, "alignment_followup_passes": 0})
    evidence_state: dict[str, object] = field(default_factory=dict)
    evidence_passes: list[dict[str, object]] = field(default_factory=list)
    contradictions: list[dict[str, object]] = field(default_factory=list)
    validation_findings: list[dict[str, object]] = field(default_factory=list)
    convergence_status: str | None = None
    stop_reason: str | None = None
    pending_steps: list[str] = field(default_factory=list)
    step_attempts: dict[str, int] = field(default_factory=dict)
    report_formats: list[str] | None = None
    research_plan: ResearchPlan | None = None
    sources: list[SourceRecord] = field(default_factory=list)
    source_summaries: list[dict[str, object]] = field(default_factory=list)
    database_raw_results: list[dict[str, object]] = field(default_factory=list)
    database_route_plan: list[dict[str, object]] = field(default_factory=list)
    claims: list[ClaimRecord] = field(default_factory=list)
    citations: list[CitationRecord] = field(default_factory=list)
    citation_verdicts: list[dict[str, object]] = field(default_factory=list)
    manuscript_plan: ManuscriptPlan | None = None
    section_drafts: list[SectionDraft] = field(default_factory=list)
    style_profile: dict[str, object] | None = None
    style_report: dict[str, object] | None = None
    pipeline_decision: dict[str, object] | None = None
    execution_decision: dict[str, object] | None = None
    capability_status: dict[str, object] = field(default_factory=dict)
    galaxy_jobs: list[dict[str, object]] = field(default_factory=list)
    figure_plans: list[FigurePlan] = field(default_factory=list)
    table_plans: list[TablePlan] = field(default_factory=list)
    generated_figures: list[str] = field(default_factory=list)
    generated_tables: list[str] = field(default_factory=list)
    paper_outputs: dict[str, object] = field(default_factory=dict)
    validation_report: PaperValidationReport | None = None
    citation_check: dict[str, object] | None = None
    claim_check: dict[str, object] | None = None
    novelty_claims: list[dict[str, object]] = field(default_factory=list)
    novelty_check: dict[str, object] | None = None
    runtime_options: dict[str, object] = field(default_factory=dict)
    launch_context: dict[str, object] | None = None
    intent_profile: dict[str, object] | None = None
    intent_contract: ManuscriptIntentContract | None = None
    evidence_contract: EvidenceContract | None = None
    intent_classification_evidence: dict[str, object] = field(default_factory=dict)
    clarification_transcript: list[dict[str, str]] = field(default_factory=list)


class WorkflowExecutor:
    def __init__(self, pipeline, workflow: WorkflowConfig, agent_name: str) -> None:
        self.pipeline = pipeline
        self.workflow = workflow
        self.agent_name = agent_name

    def run(
        self,
        raw_input: str,
        resume_state_path: str | None = None,
        resume_allow_input_mismatch: bool = False,
        report_formats: list[str] | None = None,
        runtime_options: dict[str, object] | None = None,
        launch_context: dict[str, object] | None = None,
    ) -> dict[str, object]:
        context = self._build_context(
            raw_input,
            resume_state_path=resume_state_path,
            resume_allow_input_mismatch=resume_allow_input_mismatch,
        )
        context.report_formats = report_formats
        context.runtime_options = dict(runtime_options or {})
        if launch_context is not None:
            context.launch_context = dict(launch_context)
        if context.runtime_options:
            context.state_store.set_context("runtime_options", context.runtime_options)
        if context.launch_context:
            context.state_store.set_context("launch_context", context.launch_context)
        context.capability_status = build_capability_status(self.pipeline.settings)
        context.state_store.set_context("capability_status", context.capability_status)
        context.environment_warnings = self._identity_environment_warnings()
        context.state_store.set_context("environment_warnings", context.environment_warnings)

        while context.pending_steps:
            step_name = context.pending_steps.pop(0)
            if step_name == "function_refinement" and context.alignment is None:
                continue
            self._execute_step(context, step_name)
            self._apply_rules(context, f"after:{step_name}")

        context.state_store.set_context("workflow_iterations", context.workflow_iterations)
        context.state_store.set_context("pass_counters", context.pass_counters)
        context.state_store.set_context("evidence_state", context.evidence_state)
        context.state_store.set_context("evidence_passes", context.evidence_passes)
        context.state_store.set_context("contradictions", context.contradictions)
        context.state_store.set_context("validation_findings", context.validation_findings)
        context.state_store.set_context("convergence_status", context.convergence_status)
        context.state_store.set_context("stop_reason", context.stop_reason)
        context.state_store.set_context("agent_decisions", context.decisions)
        state_path = context.state_store.persist()

        return {
            "state": context.state_store.state,
            "state_path": state_path,
            "report_paths": context.state_store.state.context.get("report_paths", {}),
            "sequence_record": context.record,
            "preprocessing": context.preprocessing,
            "homology": context.homology,
            "analysis": context.analysis,
            "domains": context.domains,
            "alignment": context.alignment,
            "inference": context.inference,
            "paper_outputs": context.paper_outputs,
            "research_plan": context.research_plan,
            "sources": context.sources,
            "claims": context.claims,
        }

    def _build_context(
        self,
        raw_input: str,
        resume_state_path: str | None,
        resume_allow_input_mismatch: bool,
    ) -> WorkflowContext:
        if not resume_state_path:
            state_store = StateStore(raw_input, self.workflow.state.run_directory)
            context = WorkflowContext(
                raw_input=raw_input,
                agent_name=self.agent_name,
                workflow=self.workflow,
                state_store=state_store,
                pending_steps=self._workflow_steps(),
            )
            context.state_store.set_context("agent_runtime", self.agent_name)
            context.state_store.set_context("workflow_name", self.workflow.name)
            context.state_store.ensure_subdir("analysis")
            context.state_store.ensure_subdir("evidence")
            context.state_store.ensure_subdir("manuscript")
            context.state_store.ensure_subdir("supplement")
            context.state_store.ensure_subdir("quality_checks")
            context.state_store.ensure_subdir("environment")
            return context

        state_store = StateStore.load(resume_state_path)
        loaded_state: PipelineState = state_store.state
        if (loaded_state.input_value or "") != raw_input and not resume_allow_input_mismatch:
            raise ValueError(
                "Resume refused: the saved state input_value does not match the requested query. "
                "Pass --resume-allow-input-mismatch to override."
            )

        context = WorkflowContext(
            raw_input=raw_input,
            agent_name=self.agent_name,
            workflow=self.workflow,
            state_store=state_store,
            pending_steps=[],
        )

        restored = dict(loaded_state.context or {})
        context.record = SequenceRecord.from_dict(restored["sequence_record"]) if isinstance(restored.get("sequence_record"), dict) else None
        context.entity_evidence = EntityEvidence.from_dict(restored["entity_evidence"]) if isinstance(restored.get("entity_evidence"), dict) else None
        context.preprocessing = restored.get("preprocessing") if isinstance(restored.get("preprocessing"), dict) else None
        context.homology = restored.get("homology") if isinstance(restored.get("homology"), dict) else None
        context.analysis = restored.get("analysis") if isinstance(restored.get("analysis"), dict) else None
        context.domains = (
            [DomainAnnotation.from_dict(item) for item in (restored.get("domains") or [])]
            if isinstance(restored.get("domains"), list)
            else []
        )
        context.inference = FunctionHypothesis.from_dict(restored["inference"]) if isinstance(restored.get("inference"), dict) else None
        context.alignment = AlignmentSummary.from_dict(restored["alignment"]) if isinstance(restored.get("alignment"), dict) else None
        context.intent_profile = dict(restored.get("intent_profile", {}) or {}) or None
        context.launch_context = dict(restored.get("launch_context", {}) or {}) or None
        raw_intent_contract = restored.get("intent_contract")
        if isinstance(raw_intent_contract, dict):
            try:
                context.intent_contract = ManuscriptIntentContract.from_dict(raw_intent_contract)
            except IntentContractError:
                context.intent_contract = ManuscriptIntentContract.invalid(["restored_intent_contract_invalid"], raw_payload=raw_intent_contract)
        context.intent_classification_evidence = dict(restored.get("intent_classification_evidence", {}) or {})
        context.clarification_transcript = list(restored.get("clarification_transcript", []) or [])
        context.evidence_quality = dict(restored.get("evidence_quality", {}) or {})
        context.environment_warnings = list(restored.get("environment_warnings", []) or [])
        context.alignment_decision = dict(restored.get("alignment_decision", {}) or {}) or None
        context.decisions = list(restored.get("agent_decisions", []) or [])
        context.analysis_mode = str(restored.get("analysis", {}).get("mode", restored.get("analysis_mode", "strict"))) if isinstance(restored.get("analysis"), dict) else str(restored.get("analysis_mode", "strict"))
        context.workflow_iterations = int(restored.get("workflow_iterations", 1) or 1)
        context.pass_counters = dict(restored.get("pass_counters", {}) or context.pass_counters)
        context.evidence_state = dict(restored.get("evidence_state", {}) or {})
        context.evidence_passes = list(restored.get("evidence_passes", []) or [])
        context.contradictions = list(restored.get("contradictions", []) or [])
        context.validation_findings = list(restored.get("validation_findings", []) or [])
        context.convergence_status = restored.get("convergence_status")
        context.stop_reason = restored.get("stop_reason")
        context.step_attempts = {}

        context.state_store.set_context("agent_runtime", self.agent_name)
        context.state_store.set_context("workflow_name", self.workflow.name)

        completed_by_name = _latest_step_statuses(loaded_state)
        for step_name in self._workflow_steps():
            if completed_by_name.get(step_name) == "completed":
                continue
            context.pending_steps.append(step_name)
        if not context.pending_steps:
            context.pending_steps = ["reporting"]
        return context

    def _execute_step(self, context: WorkflowContext, step_name: str) -> None:
        handler = getattr(self, f"_step_{step_name}", None)
        if handler is None:
            raise ValueError(f"Unknown workflow step '{step_name}'.")
        context.state_store.start_step(step_name)
        context.state_store.append_event(f"{step_name}_started", {"step": step_name})
        try:
            attempts, details = self._call_with_retries(step_name, handler, context)
            details["attempts"] = attempts
            context.step_attempts[step_name] = attempts
            context.state_store.finish_step(step_name, details)
            event_name = details.get("event_name", f"{step_name}_completed")
            event_payload = {key: value for key, value in details.items() if key != "event_name"}
            context.state_store.append_event(str(event_name), event_payload)
            context.state_store.persist()
        except Exception as exc:
            if self._handle_optional_step_failure(context, step_name, exc):
                context.state_store.skip_step(step_name, f"{step_name}: {exc}")
                context.state_store.append_event("step_skipped", {"step": step_name, "reason": str(exc)})
                context.state_store.persist()
                return
            context.state_store.fail_step(step_name, f"{step_name}: {exc}")
            context.state_store.append_event("validation_failed", {"step": step_name, "error": str(exc)})
            context.state_store.persist()
            raise

    def _call_with_retries(self, step_name: str, handler, context: WorkflowContext) -> tuple[int, dict[str, object]]:
        attempts = max(self.workflow.execution.retry_failed_steps + 1, 1)
        last_error: Exception | None = None
        for attempt in range(1, attempts + 1):
            try:
                return attempt, handler(context)
            except Exception as exc:
                last_error = exc
        assert last_error is not None
        raise last_error

    def _apply_rules(self, context: WorkflowContext, when: str) -> None:
        for rule in self.workflow.branching_rules:
            if rule.when != when:
                continue
            if not _evaluate_condition(rule.condition, self._rule_context(context)):
                continue
            self._apply_rule_action(context, rule)

    def _apply_rule_action(self, context: WorkflowContext, rule: WorkflowRule) -> None:
        if rule.action == "use_relaxed_hits":
            if context.workflow_iterations >= self.workflow.execution.max_iterations:
                return
            if not context.homology or not context.homology.get("relaxed_hits"):
                return
            context.analysis_mode = "relaxed"
            context.workflow_iterations += 1
            context.decisions.append(
                {
                    "step": "homology_search",
                    "decision": "use_relaxed_hits",
                    "reason": "Workflow rule requested relaxed-hit analysis after strict filters returned no strong evidence.",
                }
            )
            return

        if rule.action == "run_alignment_followup":
            if not context.workflow.follow_up.alignment.enabled:
                return
            if context.workflow_iterations >= self.workflow.execution.max_iterations:
                return
            skip_reason = self._alignment_skip_reason(context)
            if skip_reason is not None:
                context.alignment_decision = {
                    "decision": "skip_alignment_followup",
                    "reason": skip_reason,
                }
                context.decisions.append(
                    {
                        "step": "function_inference",
                        "decision": "skip_alignment_followup",
                        "reason": skip_reason,
                    }
                )
                context.state_store.set_context("alignment_decision", context.alignment_decision)
                return
            if "alignment_followup" not in context.pending_steps:
                insertion_index = context.pending_steps.index("reporting") if "reporting" in context.pending_steps else len(context.pending_steps)
                context.pending_steps[insertion_index:insertion_index] = ["alignment_followup", "function_refinement"]
                context.workflow_iterations += 1
                context.alignment_decision = {
                    "decision": "run_alignment_followup",
                    "reason": "confidence_below_threshold",
                }
                context.decisions.append(
                    {
                        "step": "function_inference",
                        "decision": "run_alignment_followup",
                        "reason": "Workflow rule requested alignment follow-up before final reporting.",
                    }
                )
                context.state_store.set_context("alignment_decision", context.alignment_decision)
            return

        raise ValueError(f"Unsupported workflow action '{rule.action}'.")

    def _workflow_steps(self) -> list[str]:
        return self.workflow.effective_steps()

    def _step_parse_input(self, context: WorkflowContext) -> dict[str, object]:
        context.parsed = parse_input(context.raw_input)
        return {"kind": context.parsed.kind.value, "sequence_type": context.parsed.sequence_type.value}

    def _step_resolve_sequence(self, context: WorkflowContext) -> dict[str, object]:
        context.record = self.pipeline.retrieval.resolve(
            context.parsed,
            strategy=context.workflow.retrieval.strategy,
            sources=context.workflow.retrieval.sources,
        )
        raw_entity = (context.record.metadata or {}).get("entity_evidence")
        context.entity_evidence = EntityEvidence.from_dict(raw_entity) if isinstance(raw_entity, dict) else None
        context.state_store.set_context("sequence_record", context.record)
        if context.entity_evidence is not None:
            context.state_store.set_context("entity_evidence", context.entity_evidence)
        return {
            "identifier": context.record.identifier,
            "source": context.record.source,
            "sequence_type": context.record.sequence_type.value,
        }

    def _step_preprocess(self, context: WorkflowContext) -> dict[str, object]:
        context.preprocessing = preprocess_sequence(context.record)
        context.state_store.set_context("preprocessing", context.preprocessing)
        return {"length": context.preprocessing.get("length"), "gc_content": context.preprocessing.get("gc_content")}

    def _step_homology_search(self, context: WorkflowContext) -> dict[str, object]:
        plan = self._build_homology_plan(context)
        controller = self.pipeline.homology.controller
        plan_provenance = []
        for item in plan:
            backend = controller.resolve_backend(item["database"])
            plan_provenance.append(
                {
                    "program": item["program"],
                    "database": item["database"],
                    **backend,
                    "remote_timeout_seconds": self.pipeline.settings.blast.homology_remote_timeout_seconds,
                    "command": _describe_blast_command_safely(
                        controller,
                        item["program"],
                        item["database"],
                        item.get("query_sequence", "QUERY"),
                    ),
                }
            )
        analysis_dir = Path(context.state_store.ensure_subdir("analysis"))
        (analysis_dir / "homology_plan.json").write_text(json.dumps(to_jsonable(plan_provenance), indent=2), encoding="utf-8")
        context.state_store.set_context("homology_plan", plan_provenance)
        context.state_store.append_event("homology_search_plan", {"step": "homology_search", "plan": plan_provenance})
        context.state_store.persist()
        self.pipeline.ensure_homology_plan_ready(plan)
        context.homology = self.pipeline.homology.search_plan(plan, context.workflow.homology.relaxed_filters)
        context.state_store.set_context("homology", context.homology)
        status = str(context.homology.get("status", "ok"))
        context.state_store.set_context("homology_status", status)
        if status == "remote_timeout":
            context.state_store.append_event(
                "homology_search_timeout",
                {
                    "step": "homology_search",
                    "errors": context.homology.get("errors", {}),
                    "error_kinds": context.homology.get("error_kinds", {}),
                },
            )
        context.state_store.persist()
        return {
            "plan": [item["program"] for item in context.homology["plan"]],
            "filtered_hits": len(context.homology["hits"]),
            "relaxed_hits": len(context.homology.get("relaxed_hits", [])),
            "errors": context.homology["errors"],
            "homology_status": status,
        }

    def _step_hit_analysis(self, context: WorkflowContext) -> dict[str, object]:
        homology_hits = list((context.homology or {}).get("hits", []))
        relaxed_hits = list((context.homology or {}).get("relaxed_hits", []))
        selected_hits = relaxed_hits if context.analysis_mode == "relaxed" and relaxed_hits else homology_hits
        context.analysis = analyze_hits(selected_hits)
        context.analysis["mode"] = context.analysis_mode
        context.analysis["search_provenance"] = list((context.homology or {}).get("search_provenance", []) or [])
        context.evidence_quality = self._build_evidence_quality(context)
        context.environment_warnings = self._build_environment_warnings(context)
        context.evidence_state["search_space_limited"] = self._search_space_limited(context)
        context.evidence_state["database_scope"] = self._database_scope(context)
        context.state_store.set_context("analysis", context.analysis)
        context.state_store.set_context("evidence_quality", context.evidence_quality)
        context.state_store.set_context("environment_warnings", context.environment_warnings)
        context.state_store.set_context("evidence_state", context.evidence_state)
        return {
            "top_hits": len(context.analysis["ranked_hits"]),
            "terms": context.analysis["consensus_terms"][:5],
            "mode": context.analysis_mode,
        }

    def _step_domain_annotation(self, context: WorkflowContext) -> dict[str, object]:
        domain_record = self.pipeline._domain_target_record(context.record, context.preprocessing)
        if domain_record.sequence_type != SequenceType.PROTEIN:
            context.domains = []
            context.state_store.set_context("domains", context.domains)
            return {"domains": []}
        context.domains = self.pipeline.domains.annotate(domain_record, context.analysis["ranked_hits"])
        context.state_store.set_context("domains", context.domains)
        return {"domains": [domain.name for domain in context.domains]}

    def _step_function_inference(self, context: WorkflowContext) -> dict[str, object]:
        context.inference = self.pipeline.inference.infer(
            context.record,
            context.analysis["ranked_hits"],
            context.domains,
            context.analysis["consensus_terms"],
            context.entity_evidence,
            evidence_state=context.evidence_state,
        )
        context.inference_quality = dict(context.inference.quality or {})
        self._apply_low_information_guidance(context)
        context.state_store.set_context("inference", context.inference)
        context.state_store.set_context("inference_quality", context.inference_quality)
        return {"confidence": context.inference.confidence, "source": context.inference.source}

    def _step_convergence(self, context: WorkflowContext) -> dict[str, object]:
        if not self.workflow.convergence.enabled:
            context.convergence_status = "disabled"
            context.stop_reason = "disabled"
            return {"status": context.convergence_status, "stop_reason": context.stop_reason, "passes": 0}

        previous_state: dict[str, object] | None = None
        max_passes = max(int(self.workflow.convergence.max_passes or 1), 1)
        min_delta = float(self.workflow.convergence.minimum_improvement_delta or 0.05)
        for pass_index in range(1, max_passes + 1):
            existing_search_space_limited = bool((context.evidence_state or {}).get("search_space_limited"))
            existing_database_scope = (context.evidence_state or {}).get("database_scope")
            context.evidence_state = build_evidence_state(
                record=context.record,
                parsed_input=context.parsed,
                entity_evidence=context.entity_evidence,
                ranked_hits=list((context.analysis or {}).get("ranked_hits", [])),
                domains=context.domains,
                alignment=context.alignment,
                evidence_quality=context.evidence_quality,
                environment_warnings=context.environment_warnings,
                inference=context.inference,
                pass_index=pass_index,
            )
            if existing_search_space_limited:
                context.evidence_state["search_space_limited"] = True
            if existing_database_scope:
                context.evidence_state["database_scope"] = existing_database_scope
            context.contradictions = list(context.evidence_state.get("contradictions", []))
            context.validation_findings = list(context.evidence_state.get("validation_findings", []))
            delta = summarize_pass_delta(previous_state, context.evidence_state, min_delta)
            pass_record = {
                "pass_index": pass_index,
                "evidence_score": context.evidence_state.get("evidence_score"),
                "support_channels": list(context.evidence_state.get("final_support_channels", [])),
                "contradictions": len(context.contradictions),
                "delta": delta,
                "actions": [],
            }
            context.evidence_passes.append(pass_record)

            stop_reason = self._convergence_stop_reason(context, pass_index, max_passes, delta)
            if stop_reason:
                context.stop_reason = stop_reason
                context.convergence_status = "converged" if stop_reason.startswith("converged") else "stalled"
                break

            action = self._next_convergence_action(context)
            if action is None:
                context.stop_reason = "stalled_no_new_signal"
                context.convergence_status = "stalled"
                break

            changed = self._execute_convergence_action(context, action)
            pass_record["actions"].append(action)
            context.pass_counters["convergence_passes_completed"] = int(context.pass_counters.get("convergence_passes_completed", 0) or 0) + 1
            context.workflow_iterations += 1
            if not changed:
                context.stop_reason = "stalled_no_new_signal"
                context.convergence_status = "stalled"
                break

            previous_state = context.evidence_state
        else:
            context.stop_reason = "converged_partial" if not context.contradictions else "stalled_unresolved_contradiction"
            context.convergence_status = "converged" if context.stop_reason == "converged_partial" else "stalled"

        context.state_store.set_context("evidence_state", context.evidence_state)
        context.state_store.set_context("evidence_passes", context.evidence_passes)
        context.state_store.set_context("contradictions", context.contradictions)
        context.state_store.set_context("validation_findings", context.validation_findings)
        context.state_store.set_context("convergence_status", context.convergence_status)
        context.state_store.set_context("stop_reason", context.stop_reason)
        context.state_store.set_context("pass_counters", context.pass_counters)
        if context.inference is not None:
            context.inference = self.pipeline.inference.infer(
                context.record,
                context.analysis["ranked_hits"],
                context.domains,
                context.analysis["consensus_terms"],
                context.entity_evidence,
                alignment_summary=context.alignment,
                evidence_state=context.evidence_state,
            )
            context.inference_quality = dict(context.inference.quality or {})
            self._apply_low_information_guidance(context)
            context.state_store.set_context("inference", context.inference)
            context.state_store.set_context("inference_quality", context.inference_quality)
        return {
            "status": context.convergence_status,
            "stop_reason": context.stop_reason,
            "passes": len(context.evidence_passes),
        }

    def _step_alignment_followup(self, context: WorkflowContext) -> dict[str, object]:
        context.alignment = self._run_alignment_followup(context)
        context.state_store.set_context("alignment", context.alignment)
        return {
            "program": context.alignment.program,
            "sequence_count": context.alignment.sequence_count,
            "mean_identity_to_query": context.alignment.mean_identity_to_query,
        }

    def _step_function_refinement(self, context: WorkflowContext) -> dict[str, object]:
        context.inference = self.pipeline.inference.infer(
            context.record,
            context.analysis["ranked_hits"],
            context.domains,
            context.analysis["consensus_terms"],
            context.entity_evidence,
            alignment_summary=context.alignment,
            evidence_state=context.evidence_state,
        )
        context.inference_quality = dict(context.inference.quality or {})
        self._apply_low_information_guidance(context)
        context.state_store.set_context("inference", context.inference)
        context.state_store.set_context("inference_quality", context.inference_quality)
        return {"confidence": context.inference.confidence, "source": context.inference.source}

    def _step_reporting(self, context: WorkflowContext) -> dict[str, object]:
        context.state_store.set_context("workflow_iterations", context.workflow_iterations)
        context.state_store.set_context("agent_decisions", context.decisions)
        readiness_tiers = self._sequence_report_readiness_tiers(context)
        paths = write_report(
            context.state_store.state,
            context.record,
            context.preprocessing,
            context.homology,
            context.analysis,
            context.domains,
            context.inference,
            context.alignment,
            environment_warnings=context.environment_warnings,
            evidence_quality=context.evidence_quality,
            alignment_decision=context.alignment_decision,
            evidence_state=context.evidence_state,
            evidence_passes=context.evidence_passes,
            contradictions=context.contradictions,
            validation_findings=context.validation_findings,
            inference_quality=context.inference_quality,
            convergence_status=context.convergence_status,
            stop_reason=context.stop_reason,
            provenance=self._report_provenance(context),
            readiness_tiers=readiness_tiers,
            novelty_annotation=_novelty_annotation_for_tiers(readiness_tiers, evidence_state=context.evidence_state),
            formats=context.report_formats,
        )
        context.state_store.state.report_path = paths["markdown"]
        context.state_store.set_context("report_paths", paths)
        packaged = package_repo_export(
            context.state_store.state.output_dir,
            include_repo_export=False,
            commands_used=[f"{self.agent_name}:{self.workflow.name}:sequence_run"],
            launch_context=context.launch_context,
        )
        context.state_store.set_context("sequence_package", packaged)
        return paths

    def _step_understand_request(self, context: WorkflowContext) -> dict[str, object]:
        runtime_options = context.runtime_options or {}
        inferred_intent = context.intent_profile or build_intent_profile(context.raw_input, runtime_options)
        memory_snapshot = {
            "topic": context.raw_input,
            "workflow_name": context.workflow.name,
            "policy": context.workflow.policy,
            "runtime_options": runtime_options,
            "launch_context": context.launch_context or {},
            "user_intent": inferred_intent,
        }
        memory_path = Path(context.state_store.state.output_dir) / "memory_snapshot.json"
        memory_path.write_text(json.dumps(memory_snapshot, indent=2), encoding="utf-8")
        context.state_store.set_context("memory_snapshot", str(memory_path))
        return {"memory_snapshot": str(memory_path), "event_name": "research_request_understood"}

    def _step_clarify_intent(self, context: WorkflowContext) -> dict[str, object]:
        context.intent_profile = build_intent_profile(context.raw_input, context.runtime_options)
        transcript: list[dict[str, str]] = []
        for question in list(context.intent_profile.get("questions", []) or []):
            transcript.append({"question": str(question), "answer": "inferred_default"})
        context.clarification_transcript = transcript
        context.intent_contract = self._resolve_manuscript_intent_contract(context)
        self._write_intent_contract_artifacts(context)
        context.state_store.set_context("intent_profile", context.intent_profile)
        context.state_store.set_context("intent_contract", context.intent_contract.to_dict())
        context.state_store.set_context("intent_classification_evidence", context.intent_classification_evidence)
        context.state_store.set_context("clarification_transcript", context.clarification_transcript)
        return {
            "intent_profile": context.intent_profile,
            "intent_contract": context.intent_contract.to_dict(),
            "intent_contract_status": context.intent_contract.classification_status,
            "needs_followup": bool(context.intent_profile.get("needs_followup")),
            "event_name": "intent_clarified",
        }

    def _resolve_manuscript_intent_contract(self, context: WorkflowContext) -> ManuscriptIntentContract:
        explicit_payload = context.runtime_options.get("intent_contract") if isinstance(context.runtime_options, dict) else None
        if isinstance(explicit_payload, dict):
            try:
                contract = ManuscriptIntentContract.from_payload(explicit_payload, classifier="user", classification_status="explicit")
            except IntentContractError as exc:
                contract = ManuscriptIntentContract.invalid([str(exc)], raw_payload=explicit_payload)
            context.intent_classification_evidence = {
                "mode": "explicit_runtime_contract",
                "classification_queries": list(contract.classification_queries),
                "probes": [],
            }
            return contract

        hermes = getattr(getattr(self.pipeline, "inference", None), "hermes", None)
        contract: ManuscriptIntentContract | None = None
        if hermes is not None and hasattr(hermes, "classify_manuscript_intent"):
            contract = hermes.classify_manuscript_intent(
                topic=context.raw_input,
                runtime_options=context.runtime_options,
                classification_evidence=None,
                phase="initial",
            )
            if contract is not None:
                contract = normalize_novelty_opt_in_contract(contract, prompt_text=context.raw_input)

        if contract is not None and self._intent_contract_needs_probe(contract):
            evidence = self._build_intent_classification_evidence(context, contract)
            context.intent_classification_evidence = evidence
            final_contract = hermes.classify_manuscript_intent(
                topic=context.raw_input,
                runtime_options=context.runtime_options,
                classification_evidence=evidence,
                phase="final",
            )
            if final_contract is not None:
                contract = normalize_novelty_opt_in_contract(final_contract, prompt_text=context.raw_input)

        if contract is None:
            if self._requires_hermes_intent_contract(context):
                contract = ManuscriptIntentContract.unavailable()
            else:
                contract = self._deterministic_intent_contract(context)

        if not context.intent_classification_evidence:
            context.intent_classification_evidence = {
                "mode": "hermes_contract" if contract.classifier == "hermes" and contract.classification_status == "classified" else contract.classification_status,
                "classification_queries": list(contract.classification_queries),
                "probes": [],
            }
        return contract

    def _intent_contract_needs_probe(self, contract: ManuscriptIntentContract) -> bool:
        if contract.blocks_manuscript:
            return False
        if not contract.classification_queries:
            return False
        return contract.novelty_status in {"unknown", "novel"} or contract.novelty_required

    def _build_intent_classification_evidence(
        self,
        context: WorkflowContext,
        contract: ManuscriptIntentContract,
    ) -> dict[str, object]:
        probes: list[dict[str, object]] = []
        for query in contract.classification_queries[:2]:
            probe: dict[str, object] = {"query": query, "literature_sources": [], "database_sources": [], "errors": []}
            try:
                literature = build_literature_sources(
                    query,
                    context=str(context.runtime_options.get("context") or ""),
                    settings=self.pipeline.settings,
                )[:3]
                probe["literature_sources"] = [self._intent_probe_source_summary(source) for source in literature]
            except Exception as exc:
                probe["errors"].append(f"literature_probe_failed: {exc}")
            try:
                bundle = build_database_evidence_bundle(query, settings=self.pipeline.settings)
                probe["database_sources"] = [self._intent_probe_source_summary(source) for source in list(bundle.source_records or [])[:3]]
            except Exception as exc:
                probe["errors"].append(f"database_probe_failed: {exc}")
            probes.append(probe)
        source_count = sum(len(list(probe.get("literature_sources", []) or [])) + len(list(probe.get("database_sources", []) or [])) for probe in probes)
        return {
            "mode": "bounded_online_classification_probe",
            "classification_queries": list(contract.classification_queries[:2]),
            "source_count": source_count,
            "probes": probes,
        }

    def _intent_probe_source_summary(self, source: SourceRecord) -> dict[str, object]:
        return {
            "source_id": source.source_id,
            "title": source.title,
            "url": source.url,
            "source_type": source.source_type,
            "provider": source.provider or source.database_name,
            "database_name": source.database_name,
            "evidence_quality": source.metadata.get("evidence_quality"),
            "year": source.year,
        }

    def _requires_hermes_intent_contract(self, context: WorkflowContext) -> bool:
        profile = dict(context.intent_profile or {})
        runtime_options = dict(context.runtime_options or {})
        if runtime_options.get("intent_contract"):
            return False
        if str(profile.get("primary_output", "")).lower() != "paper":
            return False
        return True

    def _has_explicit_pipeline_input(self, runtime_options: dict[str, object]) -> bool:
        keys = {
            "count_matrix_path",
            "sample_sheet_path",
            "data_url",
            "sequence",
            "accession",
            "pipeline_input",
        }
        return any(str(runtime_options.get(key, "")).strip() for key in keys)

    def _deterministic_intent_contract(self, context: WorkflowContext) -> ManuscriptIntentContract:
        profile = dict(context.intent_profile or {})
        pipeline_like = str(profile.get("work_mode", "")).lower() in {"pipeline_only", "research_and_pipeline"} and str(profile.get("pipeline_mode", "")).lower() != "never"
        novelty_requested = explicit_novelty_requested(context.raw_input)
        paper_type = "analysis_report" if pipeline_like else "evidence_report"
        if novelty_requested:
            paper_type = "novel_synthesis_preprint"
        gates = gates_for_paper_type(paper_type, novelty_required=novelty_requested)
        payload = {
            "paper_type": paper_type,
            "novelty_status": "unknown" if novelty_requested else "not_applicable",
            "novelty_required": novelty_requested,
            "should_execute_pipeline": pipeline_like,
            "required_gates": gates,
            "classification_queries": [],
            "rationale": "Deterministic contract for a low-level or explicitly routed workflow that does not require Hermes semantic classification.",
        }
        return ManuscriptIntentContract.from_payload(payload, classifier="godsgate_deterministic", classification_status="deterministic")

    def _write_intent_contract_artifacts(self, context: WorkflowContext) -> None:
        analysis_dir = Path(context.state_store.ensure_subdir("analysis"))
        contract = context.intent_contract or ManuscriptIntentContract.unavailable()
        (analysis_dir / "intent_contract.json").write_text(json.dumps(to_jsonable(contract.to_dict()), indent=2), encoding="utf-8")
        (analysis_dir / "intent_classification_evidence.json").write_text(
            json.dumps(to_jsonable(context.intent_classification_evidence or {"probes": []}), indent=2),
            encoding="utf-8",
        )

    def _step_build_research_plan(self, context: WorkflowContext) -> dict[str, object]:
        policy = context.workflow.policy
        runtime_options = context.runtime_options or {}
        context.research_plan = build_research_plan(
            context.raw_input,
            target_length=str(runtime_options.get("target_length", policy.get("target_length", "standard"))),
            style_name=str(runtime_options.get("style_name", policy.get("style_name", "final_research_paper"))),
            online_first=bool(runtime_options.get("online_first", policy.get("online_first", True))),
            allow_code_generation=bool(runtime_options.get("allow_code_generation", policy.get("generate_new_code_by_default", False))),
            intent_contract=context.intent_contract,
        )
        context.execution_decision = decide_execution_mode(
            context.raw_input,
            context.research_plan,
            self.pipeline.settings,
            runtime_options=context.runtime_options,
        )
        if context.intent_contract is not None:
            context.execution_decision["intent_contract"] = context.intent_contract.to_dict()
            if context.intent_contract.blocks_manuscript:
                context.execution_decision = self._intent_contract_blocked_decision(context, context.execution_decision)
        context.evidence_contract = build_evidence_contract(
            context.raw_input,
            context=str(context.runtime_options.get("context") or ""),
            intent_contract=context.intent_contract.to_dict() if context.intent_contract is not None else None,
        )
        self._write_evidence_contract_artifact(context)
        context.intent_profile = dict((context.execution_decision or {}).get("intent_profile", {}) or {}) or context.intent_profile
        context.state_store.set_context("intent_profile", context.intent_profile)
        if context.intent_contract is not None:
            context.state_store.set_context("intent_contract", context.intent_contract.to_dict())
        context.state_store.set_context("evidence_contract", context.evidence_contract.to_dict())
        context.state_store.set_context("research_plan", context.research_plan)
        context.state_store.set_context("execution_decision", context.execution_decision)
        return {
            "paper_type": context.research_plan.paper_type,
            "target_length": context.research_plan.target_length,
            "execution_mode": context.execution_decision.get("execution_mode"),
            "event_name": "research_plan_created",
        }

    def _write_evidence_contract_artifact(self, context: WorkflowContext) -> None:
        analysis_dir = Path(context.state_store.ensure_subdir("analysis"))
        contract = context.evidence_contract or build_evidence_contract(context.raw_input)
        (analysis_dir / "evidence_contract.json").write_text(json.dumps(to_jsonable(contract.to_dict()), indent=2), encoding="utf-8")

    def _intent_contract_blocked_decision(self, context: WorkflowContext, decision: dict[str, object]) -> dict[str, object]:
        contract = context.intent_contract or ManuscriptIntentContract.unavailable()
        blocked = dict(decision or {})
        issues = list(contract.blocking_issues or ["hermes_required_unavailable"])
        blocked.update(
            {
                "execution_mode": "blocked",
                "needs_pipeline": False,
                "route": "literature_only",
                "branch": "blocked_missing_intent_contract",
                "executable": False,
                "required_prerequisites": ["Hermes manuscript intent classification is required for paper-producing workflows."],
                "blocking_issues": issues,
                "result_mode": "blocked",
                "execution_contract_status": contract.classification_status,
                "violated_execution_contracts": issues,
                "intent_contract": contract.to_dict(),
            }
        )
        return blocked

    def _step_online_literature_search(self, context: WorkflowContext) -> dict[str, object]:
        context.sources.extend(
            build_literature_sources(
                context.raw_input,
                context=str(context.runtime_options.get("context") or ""),
                evidence_contract=context.evidence_contract,
                settings=self.pipeline.settings,
            )
        )
        context.state_store.set_context("sources", context.sources)
        return {"source_count": len(context.sources), "event_name": "source_found"}

    def _step_online_database_search(self, context: WorkflowContext) -> dict[str, object]:
        existing = {source.source_id for source in context.sources}
        route_plan = self.pipeline.database_service.route_task(context.raw_input)
        bundle = build_database_evidence_bundle(context.raw_input, settings=self.pipeline.settings)
        context.database_route_plan = [to_jsonable(item) for item in route_plan]
        context.database_raw_results = bundle.raw_results
        fallback_sources: list[SourceRecord] = []
        if not bundle.source_records and self.pipeline.settings.databases.seed_fallback:
            fallback_sources = build_database_sources(context.raw_input, settings=self.pipeline.settings)
        for source in bundle.source_records or fallback_sources:
            if source.database_name and not source.version:
                source.version = str(source.metadata.get("version") or "current_snapshot")
            if source.source_id not in existing:
                context.sources.append(source)
        for claim in bundle.claim_records:
            if claim.claim_id not in {item.claim_id for item in context.claims}:
                context.claims.append(claim)
        context.state_store.set_context("database_route_plan", context.database_route_plan)
        context.state_store.set_context("database_raw_results", context.database_raw_results)
        context.state_store.set_context("sources", context.sources)
        return {"source_count": len(context.sources), "event_name": "source_found"}

    def _step_source_quality_ranking(self, context: WorkflowContext) -> dict[str, object]:
        context.sources = apply_source_relevance(context.raw_input, context.sources, evidence_contract=context.evidence_contract)
        context.sources = rank_sources(context.sources)
        context.state_store.set_context("sources", context.sources)
        return {"ranked_sources": len(context.sources), "event_name": "source_ranked"}

    def _step_evidence_extraction(self, context: WorkflowContext) -> dict[str, object]:
        context.source_summaries = summarize_sources(context.raw_input, context.sources)
        output_paths = write_source_outputs(
            context.state_store.state.output_dir,
            context.sources,
            context.source_summaries,
            raw_results=context.database_raw_results,
            route_plan=context.database_route_plan,
        )
        context.state_store.set_context("source_output_paths", output_paths)
        return {"summary_count": len(context.source_summaries), "event_name": "evidence_extracted"}

    def _step_claim_graph_creation(self, context: WorkflowContext) -> dict[str, object]:
        context.pipeline_decision = context.execution_decision or decide_pipeline_need(
            context.raw_input,
            context.research_plan or build_research_plan(context.raw_input),
        )
        context.claims = build_claims_matrix(
            context.research_plan or build_research_plan(context.raw_input),
            context.sources,
            pipeline_used=bool((context.execution_decision or context.pipeline_decision or {}).get("needs_pipeline")),
            analysis_summary=context.analysis,
        )
        self._refresh_novelty_claims(context)
        context.citations = build_citations(context.sources, context.claims)
        claim_paths = write_claim_outputs(context.state_store.state.output_dir, context.claims)
        citation_paths = self._write_citation_artifacts(context)
        novelty_paths = write_novelty_outputs(context.state_store.state.output_dir, context.novelty_claims)
        evidence_paths = write_evidence_artifacts(
            context.state_store.state.output_dir,
            context.claims,
            context.sources,
            sections=[section.section_name for section in context.section_drafts] if context.section_drafts else None,
        )
        context.state_store.set_context("claims", context.claims)
        context.state_store.set_context("citations", context.citations)
        context.state_store.set_context("novelty_claims", context.novelty_claims)
        context.state_store.set_context("claim_output_paths", {**claim_paths, **citation_paths, **novelty_paths, **evidence_paths})
        return {"claim_count": len(context.claims), "event_name": "claim_extracted"}

    def _refresh_novelty_claims(self, context: WorkflowContext) -> None:
        context.novelty_claims = build_novelty_claims(
            context.raw_input,
            context.sources,
            novelty_mode=self._novelty_mode(context),
            execution_decision=context.execution_decision or context.pipeline_decision,
            analysis_summary=context.analysis,
        )
        base_claims = [claim for claim in context.claims if not claim.claim_id.startswith("N-")]
        context.claims = base_claims + novelty_claim_records(context.novelty_claims)

    def _novelty_mode(self, context: WorkflowContext) -> str:
        configured = context.runtime_options.get("novelty_mode")
        if configured:
            return str(configured)
        settings = getattr(self.pipeline, "settings", None)
        novelty_settings = getattr(settings, "novelty", None)
        fallback = str(getattr(novelty_settings, "mode", "synthesis") or "synthesis")
        return novelty_mode_for_contract(context.intent_contract, fallback)

    def _validation_analysis_summary(self, context: WorkflowContext) -> dict[str, object] | None:
        summary = dict(context.analysis or {})
        if context.evidence_state:
            summary.setdefault("evidence_state", dict(context.evidence_state))
        if context.inference_quality:
            summary.setdefault("inference_quality", dict(context.inference_quality))
        search_space_limited = bool(
            summary.get("search_space_limited")
            or (context.evidence_state or {}).get("search_space_limited")
            or (context.inference_quality or {}).get("search_space_limited")
        )
        if search_space_limited:
            summary["search_space_limited"] = True
        return summary or None

    def _step_decide_if_pipeline_needed(self, context: WorkflowContext) -> dict[str, object]:
        if context.execution_decision is None:
            context.execution_decision = decide_execution_mode(
                context.raw_input,
                context.research_plan or build_research_plan(context.raw_input),
                self.pipeline.settings,
                runtime_options=context.runtime_options,
            )
        context.pipeline_decision = context.execution_decision
        artifact_paths = write_execution_artifacts(
            context.state_store.state.output_dir,
            execution_decision=context.execution_decision,
            capability_status=context.capability_status,
            galaxy_jobs=context.galaxy_jobs,
        )
        context.state_store.set_context("pipeline_decision", context.pipeline_decision)
        context.state_store.set_context("execution_artifacts", artifact_paths)
        return {
            "needs_pipeline": bool(context.execution_decision.get("needs_pipeline")),
            "reason": str(context.execution_decision.get("reason", "")),
            "execution_mode": str(context.execution_decision.get("execution_mode", "literature_only")),
            "branch": str(context.execution_decision.get("branch", "literature_only")),
            "event_name": "pipeline_needed" if context.execution_decision.get("needs_pipeline") else "pipeline_skipped",
        }

    def _step_run_existing_pipeline_if_needed(self, context: WorkflowContext) -> dict[str, object]:
        if not context.execution_decision or not context.execution_decision.get("needs_pipeline"):
            analysis_dir = Path(context.state_store.ensure_subdir("analysis"))
            skipped_path = analysis_dir / "pipeline_state.json"
            skipped_path.write_text(json.dumps({"skipped": True, "reason": context.execution_decision or {}}, indent=2), encoding="utf-8")
            return {"skipped": True, "event_name": "pipeline_skipped"}
        if context.execution_decision.get("execution_mode") == "blocked":
            branch = str(context.execution_decision.get("branch", ""))
            if branch.startswith("nonsequence_pipeline_") or branch == "blocked_missing_pipeline_target":
                return self._write_blocked_nonsequence_pipeline_state(context, branch)
            raise RuntimeError("; ".join(context.execution_decision.get("blocking_issues", [])) or "pipeline blocked by missing prerequisites")
        branch = str(context.execution_decision.get("branch", "literature_only"))
        if branch.startswith("nonsequence_pipeline_"):
            return self._run_nonsequence_pipeline_branch(context, branch)
        return self._run_sequence_pipeline_branch(context)

    def _write_blocked_nonsequence_pipeline_state(self, context: WorkflowContext, branch: str) -> dict[str, object]:
        return self._write_blocked_pipeline_state(context, branch)

    def _write_blocked_pipeline_state(
        self,
        context: WorkflowContext,
        branch: str,
        *,
        required_prerequisites: list[str] | None = None,
        blocking_issues: list[str] | None = None,
        route: str | None = None,
        scientific_goal: object | None = None,
        analysis_subtype: object | None = None,
    ) -> dict[str, object]:
        analysis_dir = Path(context.state_store.ensure_subdir("analysis"))
        decision = dict(context.execution_decision or {})
        required = [str(item) for item in (required_prerequisites or decision.get("required_prerequisites", []) or []) if str(item)]
        issues = [str(item) for item in (blocking_issues or decision.get("blocking_issues", []) or required) if str(item)]
        contract_status = _execution_contract_status(decision, issues, required)
        violated_contracts = _violated_execution_contracts(decision, issues, required)
        decision.update(
            {
                "execution_mode": "blocked",
                "executable": False,
                "needs_pipeline": True,
                "branch": branch,
                "route": route or decision.get("route") or "local_pipeline",
                "required_prerequisites": required,
                "blocking_issues": issues,
                "result_mode": "blocked",
                "execution_contract_status": contract_status,
                "violated_execution_contracts": violated_contracts,
            }
        )
        if scientific_goal is not None:
            decision["scientific_goal"] = scientific_goal
        if analysis_subtype is not None:
            decision["analysis_subtype"] = analysis_subtype
        context.execution_decision = decision
        context.pipeline_decision = decision
        summary = {
            "skipped": False,
            "mode": "blocked_missing_prerequisites",
            "branch": branch,
            "route": decision.get("route"),
            "scientific_goal": decision.get("scientific_goal"),
            "analysis_subtype": decision.get("analysis_subtype"),
            "required_prerequisites": required,
            "blocking_issues": issues,
            "execution_contract_status": contract_status,
            "violated_execution_contracts": violated_contracts,
        }
        (analysis_dir / "pipeline_state.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        (analysis_dir / "report.md").write_text(
            "# Pipeline Blocked\n\n"
            f"- Branch: {branch}\n"
            "- Mode: blocked_missing_prerequisites\n"
            f"- Execution contract status: {contract_status}\n"
            f"- Violated contracts: {', '.join(violated_contracts) if violated_contracts else 'not recorded'}\n"
            f"- Required prerequisites: {', '.join(required) if required else 'not recorded'}\n",
            encoding="utf-8",
        )
        write_execution_artifacts(
            context.state_store.state.output_dir,
            execution_decision=decision,
            capability_status=context.capability_status,
            galaxy_jobs=context.galaxy_jobs,
        )
        context.analysis = summary
        context.state_store.set_context("pipeline_decision", decision)
        context.state_store.set_context("execution_decision", decision)
        context.state_store.set_context("analysis_pipeline_summary", summary)
        return {"skipped": False, "mode": "blocked_missing_prerequisites", "branch": branch, "event_name": "pipeline_blocked"}

    def _write_workflow_review_required_pipeline_state(
        self,
        context: WorkflowContext,
        branch: str,
        review_payload: dict[str, object],
    ) -> dict[str, object]:
        analysis_dir = Path(context.state_store.ensure_subdir("analysis"))
        workflow_dir = analysis_dir / "galaxy_workflows"
        workflow_dir.mkdir(parents=True, exist_ok=True)
        review_path = workflow_dir / "workflow_review_required.json"
        if not review_path.is_file():
            review_path.write_text(json.dumps(review_payload, indent=2), encoding="utf-8")
        decision = dict(context.execution_decision or {})
        decision.update(
            {
                "execution_mode": "blocked",
                "executable": False,
                "needs_pipeline": True,
                "branch": branch,
                "route": decision.get("route") or "galaxy_pipeline",
                "required_prerequisites": ["Galaxy workflow review is required before auto-run."],
                "blocking_issues": ["workflow_review_required"],
                "result_mode": "workflow_review_required",
                "execution_contract_status": "review_required",
                "violated_execution_contracts": ["trusted_workflow_or_promoted_review"],
            }
        )
        context.execution_decision = decision
        context.pipeline_decision = decision
        summary = {
            "skipped": False,
            "mode": "workflow_review_required",
            "branch": branch,
            "route": decision.get("route"),
            "scientific_goal": decision.get("scientific_goal"),
            "analysis_subtype": decision.get("analysis_subtype"),
            "required_prerequisites": decision["required_prerequisites"],
            "blocking_issues": decision["blocking_issues"],
            "execution_contract_status": "review_required",
            "violated_execution_contracts": ["trusted_workflow_or_promoted_review"],
            "workflow_review": review_payload,
        }
        (analysis_dir / "pipeline_state.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        (analysis_dir / "report.md").write_text(
            "# Workflow Review Required\n\n"
            f"- Branch: {branch}\n"
            "- Mode: workflow_review_required\n"
            f"- Promotion command: {review_payload.get('promotion_command', 'not recorded')}\n",
            encoding="utf-8",
        )
        write_execution_artifacts(
            context.state_store.state.output_dir,
            execution_decision=decision,
            capability_status=context.capability_status,
            galaxy_jobs=context.galaxy_jobs,
        )
        context.analysis = summary
        context.state_store.set_context("pipeline_decision", decision)
        context.state_store.set_context("execution_decision", decision)
        context.state_store.set_context("analysis_pipeline_summary", summary)
        return {"skipped": False, "mode": "workflow_review_required", "branch": branch, "event_name": "workflow_review_required"}

    def _write_tool_review_required_pipeline_state(
        self,
        context: WorkflowContext,
        branch: str,
        review_payload: dict[str, object],
    ) -> dict[str, object]:
        analysis_dir = Path(context.state_store.ensure_subdir("analysis"))
        tool_dir = analysis_dir / "galaxy_tools"
        tool_dir.mkdir(parents=True, exist_ok=True)
        review_path = tool_dir / "tool_review_required.json"
        if not review_path.is_file():
            review_path.write_text(json.dumps(review_payload, indent=2), encoding="utf-8")
        decision = dict(context.execution_decision or {})
        decision.update(
            {
                "execution_mode": "blocked",
                "executable": False,
                "needs_pipeline": True,
                "branch": branch,
                "route": decision.get("route") or "galaxy_pipeline",
                "required_prerequisites": ["Galaxy tool review is required before auto-run."],
                "blocking_issues": ["tool_review_required"],
                "result_mode": "tool_review_required",
                "execution_contract_status": "review_required",
                "violated_execution_contracts": ["trusted_tool_or_promoted_review"],
            }
        )
        context.execution_decision = decision
        context.pipeline_decision = decision
        summary = {
            "skipped": False,
            "mode": "tool_review_required",
            "branch": branch,
            "route": decision.get("route"),
            "scientific_goal": decision.get("scientific_goal"),
            "analysis_subtype": decision.get("analysis_subtype"),
            "required_prerequisites": decision["required_prerequisites"],
            "blocking_issues": decision["blocking_issues"],
            "execution_contract_status": "review_required",
            "violated_execution_contracts": ["trusted_tool_or_promoted_review"],
            "tool_review": review_payload,
        }
        (analysis_dir / "pipeline_state.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        (analysis_dir / "report.md").write_text(
            "# Tool Review Required\n\n"
            f"- Branch: {branch}\n"
            "- Mode: tool_review_required\n"
            f"- Promotion command: {review_payload.get('promotion_command', 'not recorded')}\n",
            encoding="utf-8",
        )
        write_execution_artifacts(
            context.state_store.state.output_dir,
            execution_decision=decision,
            capability_status=context.capability_status,
            galaxy_jobs=context.galaxy_jobs,
        )
        context.analysis = summary
        context.state_store.set_context("pipeline_decision", decision)
        context.state_store.set_context("execution_decision", decision)
        context.state_store.set_context("analysis_pipeline_summary", summary)
        return {"skipped": False, "mode": "tool_review_required", "branch": branch, "event_name": "tool_review_required"}

    def _attempt_local_bulk_rnaseq(self, context: WorkflowContext, branch: str, fallback_reason: str) -> dict[str, object] | None:
        analysis_subtype = str((context.execution_decision or {}).get("analysis_subtype") or "")
        if analysis_subtype != "bulk_rnaseq_count_matrix":
            return None
        if not bool(getattr(self.pipeline.settings.dataset_acquisition, "local_bulk_rnaseq_fallback", True)):
            return None
        try:
            contract = load_bulk_rnaseq_contract(context.runtime_options)
        except Exception:
            return None
        summary = analyze_bulk_rnaseq_contract(
            contract,
            output_dir=context.state_store.state.output_dir,
            provenance={
                "fallback_reason": fallback_reason,
                "analysis_origin": "local_normalization_from_uploaded_inputs",
            },
            downloaded_outputs=None,
        )
        context.analysis = dict(summary)
        decision = dict(context.execution_decision or {})
        decision.update(
            {
                "execution_mode": "local_pipeline",
                "executable": True,
                "needs_pipeline": True,
                "branch": branch,
                "route": "local_pipeline",
                "result_mode": "completed",
                "execution_contract_status": "executable_local_fallback",
                "violated_execution_contracts": [],
                "required_prerequisites": [],
                "blocking_issues": [],
                "analysis_subtype": "bulk_rnaseq_count_matrix",
                "scientific_quality": "exploratory_local",
            }
        )
        context.execution_decision = decision
        context.pipeline_decision = decision
        context.state_store.set_context("execution_decision", decision)
        context.state_store.set_context("pipeline_decision", decision)
        pipeline_state = {
            "skipped": False,
            "mode": "local_fallback_executed",
            "branch": branch,
            "route": "local_pipeline",
            "scientific_goal": decision.get("scientific_goal"),
            "analysis_subtype": "bulk_rnaseq_count_matrix",
            "analysis_origin": "local_normalization_from_uploaded_inputs",
            "scientific_quality": "exploratory_local",
            "fallback_reason": fallback_reason,
            "artifacts": summary.get("artifacts", {}),
        }
        analysis_dir = Path(context.state_store.ensure_subdir("analysis"))
        (analysis_dir / "pipeline_state.json").write_text(json.dumps(pipeline_state, indent=2), encoding="utf-8")
        (analysis_dir / "report.md").write_text(
            "# Pipeline Summary\n\n"
            f"- Branch: {branch}\n"
            "- Mode: local_fallback_executed\n"
            "- Analysis subtype: bulk_rnaseq_count_matrix\n"
            "- Scientific quality: exploratory_local\n"
            "- Method: group_mean_log2_fold_change\n"
            f"- Fallback reason: {fallback_reason}\n",
            encoding="utf-8",
        )
        write_execution_artifacts(
            context.state_store.state.output_dir,
            execution_decision=decision,
            capability_status=context.capability_status,
            galaxy_jobs=context.galaxy_jobs,
        )
        context.state_store.set_context("analysis_pipeline_summary", pipeline_state)
        context.state_store.set_context("analysis_summary", context.analysis)
        context.state_store.append_event(
            "local_bulk_rnaseq_executed",
            {
                "branch": branch,
                "fallback_reason": fallback_reason,
                "analysis_origin": "local_normalization_from_uploaded_inputs",
            },
        )
        return {"skipped": False, "mode": "local_fallback_executed", "branch": branch, "event_name": "pipeline_completed"}

    def _run_sequence_pipeline_branch(self, context: WorkflowContext) -> dict[str, object]:
        analysis_dir = Path(context.state_store.ensure_subdir("analysis"))
        pipeline_input = str((context.execution_decision or {}).get("query_override") or context.raw_input)
        context.state_store.set_context("pipeline_input", pipeline_input)
        context.state_store.set_context("paper_question", context.raw_input)
        if context.execution_decision.get("route") == "galaxy_pipeline":
            handle = self.pipeline.submit_galaxy_job(
                "blastp",
                {"query": pipeline_input},
                str(analysis_dir / "galaxy"),
                history_name=f"godsgate-{context.state_store.state.run_id}",
                galaxy_server=str(context.execution_decision.get("galaxy_server") or ""),
                runtime_options=context.runtime_options,
            )
            context.galaxy_jobs.append(handle)
            write_execution_artifacts(
                context.state_store.state.output_dir,
                execution_decision=context.execution_decision,
                capability_status=context.capability_status,
                galaxy_jobs=context.galaxy_jobs,
            )
            (analysis_dir / "pipeline_state.json").write_text(
                json.dumps({"skipped": False, "mode": "galaxy_pipeline", "galaxy_job": handle}, indent=2),
                encoding="utf-8",
            )
            return {"skipped": False, "mode": "galaxy_pipeline", "job_id": handle.get("job_id"), "event_name": "pipeline_started"}
        try:
            parsed = parse_input(pipeline_input)
            record = self.pipeline.retrieval.resolve(parsed, strategy=context.workflow.retrieval.strategy, sources=context.workflow.retrieval.sources)
            preprocessing = preprocess_sequence(record)
        except (InvalidIdentifierError, OrganismHintRequiredError, LookupError) as exc:
            return self._write_blocked_pipeline_state(
                context,
                str((context.execution_decision or {}).get("branch") or "sequence_pipeline_local"),
                required_prerequisites=[str(exc)],
                blocking_issues=[str(exc)],
            )
        except RuntimeError as exc:
            if "Retrieval is disabled" not in str(exc):
                raise
            return self._write_blocked_pipeline_state(
                context,
                str((context.execution_decision or {}).get("branch") or "sequence_pipeline_local"),
                required_prerequisites=[str(exc)],
                blocking_issues=[str(exc)],
            )
        hits: list[BlastHit] = []
        errors: list[str] = []
        try:
            hits = self.pipeline.run_blast(record.sequence, record.sequence_type.value)
        except Exception as exc:
            if isinstance(exc, BlastPrerequisiteError):
                raise
            errors.append(str(exc))
        domains: list[DomainAnnotation] = []
        try:
            descriptions = [hit.description for hit in hits[:5]]
            domains = self.pipeline.annotate_domains(record.sequence, descriptions)
        except Exception as exc:
            if isinstance(exc, DomainPrerequisiteError):
                raise
            errors.append(str(exc))
        summary = {
            "mode": "local_pipeline",
            "query_input": pipeline_input,
            "paper_question": context.raw_input,
            "record": to_jsonable(record),
            "preprocessing": preprocessing,
            "top_hits": to_jsonable(hits[:5]),
            "domains": to_jsonable(domains),
            "errors": errors,
        }
        context.analysis = summary
        json_path = analysis_dir / "pipeline_state.json"
        md_path = analysis_dir / "report.md"
        json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        md_path.write_text(
            "# Pipeline Summary\n\n"
            f"- Identifier: {record.identifier}\n"
            f"- Sequence type: {record.sequence_type.value}\n"
            f"- Hits captured: {len(hits)}\n"
            f"- Domains captured: {len(domains)}\n"
            f"- Errors: {', '.join(errors) if errors else 'none'}\n",
            encoding="utf-8",
        )
        context.state_store.set_context("analysis_pipeline_summary", summary)
        return {"skipped": False, "mode": "local_pipeline", "hit_count": len(hits), "event_name": "pipeline_started"}

    def _run_nonsequence_pipeline_branch(self, context: WorkflowContext, branch: str) -> dict[str, object]:
        if branch in {
            "nonsequence_pipeline_bulk_rnaseq",
            "nonsequence_pipeline_singlecell_dynamic",
            "nonsequence_pipeline_microbiology_dynamic",
            "nonsequence_pipeline_biodiversity_dynamic",
            "nonsequence_pipeline_imaging_dynamic",
            "nonsequence_pipeline_dynamic_galaxy",
        }:
            return self._run_dynamic_galaxy_pipeline_branch(context, branch)
        analysis_dir = Path(context.state_store.ensure_subdir("analysis"))
        required_prerequisites = list((context.execution_decision or {}).get("required_prerequisites", []) or [])
        summary = {
            "skipped": False,
            "mode": "planned_not_executed",
            "branch": branch,
            "route": (context.execution_decision or {}).get("route"),
            "scientific_goal": (context.execution_decision or {}).get("scientific_goal"),
            "galaxy_server": (context.execution_decision or {}).get("galaxy_server"),
            "intent_profile": (context.execution_decision or {}).get("intent_profile"),
            "required_prerequisites": required_prerequisites,
            "next_actions": required_prerequisites or ["Add a supported executable tool mapping for this non-sequence branch."],
        }
        json_path = analysis_dir / "pipeline_state.json"
        md_path = analysis_dir / "report.md"
        json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        md_path.write_text(
            "# Pipeline Summary\n\n"
            f"- Branch: {branch}\n"
            f"- Mode: planned_not_executed\n"
            f"- Scientific goal: {(context.execution_decision or {}).get('scientific_goal', 'unknown')}\n"
            f"- Galaxy server: {(context.execution_decision or {}).get('galaxy_server', 'none')}\n"
            f"- Next actions: {', '.join(summary['next_actions']) if summary['next_actions'] else 'none'}\n",
            encoding="utf-8",
        )
        context.state_store.set_context("analysis_pipeline_summary", summary)
        return {"skipped": False, "mode": "planned_not_executed", "branch": branch, "event_name": "pipeline_planned"}

    def _run_dynamic_galaxy_pipeline_branch(self, context: WorkflowContext, branch: str) -> dict[str, object]:
        analysis_dir = Path(context.state_store.ensure_subdir("analysis"))
        analysis_subtype = str((context.execution_decision or {}).get("analysis_subtype", "generic_galaxy_workflow"))
        scientific_goal = str((context.execution_decision or {}).get("scientific_goal", "general_genomics"))
        if str((context.execution_decision or {}).get("execution_mode")) == "data_acquisition_pending" or not can_load_dynamic_galaxy_contract(
            runtime_options=context.runtime_options,
            analysis_subtype=analysis_subtype,
        ):
            acquisition = self.pipeline.resolve_pipeline_inputs(
                context.raw_input,
                analysis_subtype,
                runtime_options=context.runtime_options,
                output_dir=analysis_dir,
            )
            context.state_store.set_context("data_acquisition", acquisition)
            if not bool(acquisition.get("ok")):
                required = [str(item) for item in list(acquisition.get("required_prerequisites", []) or []) if str(item)]
                issues = [str(item) for item in list(acquisition.get("blocking_issues", []) or []) if str(item)] or ["blocked_missing_public_data"]
                fallback = self._attempt_local_bulk_rnaseq(context, branch, "; ".join(issues or required))
                if fallback is not None:
                    return fallback
                return self._write_blocked_pipeline_state(
                    context,
                    branch,
                    required_prerequisites=required,
                    blocking_issues=issues,
                    route="galaxy_pipeline",
                    scientific_goal=scientific_goal,
                    analysis_subtype=analysis_subtype,
                )
            context.runtime_options = dict(acquisition.get("runtime_options", {}) or {})
            context.state_store.set_context("runtime_options", context.runtime_options)
            context.execution_decision = dict(context.execution_decision or {})
            context.execution_decision["execution_mode"] = "galaxy_pipeline"
            context.execution_decision["result_mode"] = "completed"
            context.execution_decision["data_acquisition"] = dict(acquisition.get("staged_contract", {}) or {})
            context.state_store.set_context("execution_decision", context.execution_decision)
        contract = load_dynamic_galaxy_contract(
            topic=context.raw_input,
            runtime_options=context.runtime_options,
            scientific_goal=scientific_goal,
            analysis_subtype=analysis_subtype,
        )
        try:
            result = self.pipeline.run_dynamic_galaxy_analysis(
                topic=context.raw_input,
                contract=contract,
                output_dir=str(analysis_dir / "galaxy"),
                galaxy_server=str((context.execution_decision or {}).get("galaxy_server") or ""),
                runtime_options=context.runtime_options,
                history_name=f"godsgate-{context.state_store.state.run_id}",
            )
        except GalaxyWorkflowReviewRequired as exc:
            fallback = self._attempt_local_bulk_rnaseq(context, branch, "workflow_review_required")
            if fallback is not None:
                return fallback
            context.execution_decision = dict(context.execution_decision or {})
            context.execution_decision["execution_mode"] = "blocked"
            context.execution_decision["executable"] = False
            context.execution_decision["required_prerequisites"] = ["Galaxy workflow review is required before auto-run."]
            context.execution_decision["blocking_issues"] = ["workflow_review_required"]
            context.execution_decision["result_mode"] = "workflow_review_required"
            return self._write_workflow_review_required_pipeline_state(context, branch, exc.review_payload)
        except GalaxyToolReviewRequired as exc:
            fallback = self._attempt_local_bulk_rnaseq(context, branch, "tool_review_required")
            if fallback is not None:
                return fallback
            context.execution_decision = dict(context.execution_decision or {})
            context.execution_decision["execution_mode"] = "blocked"
            context.execution_decision["executable"] = False
            context.execution_decision["required_prerequisites"] = ["Galaxy tool review is required before auto-run."]
            context.execution_decision["blocking_issues"] = ["tool_review_required"]
            context.execution_decision["result_mode"] = "tool_review_required"
            return self._write_tool_review_required_pipeline_state(context, branch, exc.review_payload)
        except GalaxyIntegrationError as exc:
            required_prerequisites = [str(exc)]
            context.execution_decision = dict(context.execution_decision or {})
            context.execution_decision["execution_mode"] = "blocked"
            context.execution_decision["executable"] = False
            context.execution_decision["required_prerequisites"] = required_prerequisites
            context.execution_decision["blocking_issues"] = required_prerequisites
            context.execution_decision["result_mode"] = "blocked"
            fallback = self._attempt_local_bulk_rnaseq(context, branch, str(exc))
            if fallback is not None:
                return fallback
            return self._write_blocked_nonsequence_pipeline_state(context, branch)
        context.analysis = dict(result.get("analysis_summary", {}) or {})
        galaxy_job = {
            "server_name": result.get("server_name"),
            "history_id": result.get("history_id"),
            "job_id": result.get("job_id"),
            "invocation_id": result.get("invocation_id"),
            "workflow_id": result.get("workflow_id"),
            "workflow_resolution": result.get("workflow_resolution", {}),
            "state": result.get("state"),
            "host": result.get("host"),
            "output_path": result.get("output_path"),
            "metadata": result.get("metadata", {}),
            "downloaded_outputs": result.get("downloaded_outputs", {}),
        }
        context.galaxy_jobs.append(galaxy_job)
        summary = {
            "skipped": False,
            "mode": "galaxy_pipeline",
            "branch": branch,
            "route": (context.execution_decision or {}).get("route"),
            "scientific_goal": (context.execution_decision or {}).get("scientific_goal"),
            "analysis_subtype": (context.execution_decision or {}).get("analysis_subtype"),
            "galaxy_server": result.get("server_name"),
            "history_id": result.get("history_id"),
            "job_id": result.get("job_id"),
            "invocation_id": result.get("invocation_id"),
            "workflow_id": result.get("workflow_id"),
            "state": result.get("state"),
            "workflow_selection_mode": ((result.get("workflow_resolution", {}) or {}).get("selection_mode")),
            "workflow_selection_confidence": ((result.get("workflow_resolution", {}) or {}).get("workflow_selection_confidence")),
            "workflow_selection_reason": ((result.get("workflow_resolution", {}) or {}).get("workflow_selection_reason")),
            "fallback_reason": ((result.get("workflow_resolution", {}) or {}).get("fallback_reason")),
            "workflow_candidates_considered": ((result.get("workflow_resolution", {}) or {}).get("workflow_candidates_considered", [])),
            "validated_input_contract": {
                "input_files": dict(contract.get("input_files", {}) or {}),
                "sample_count": contract.get("sample_count"),
                "gene_count": contract.get("gene_count"),
                "conditions": contract.get("conditions"),
                "contrasts": contract.get("contrasts"),
                "gene_identifier_type": contract.get("gene_identifier_type"),
            },
            "downloaded_outputs": result.get("downloaded_outputs", {}),
            "analysis_artifacts": ((context.analysis or {}).get("artifacts", {}) if isinstance(context.analysis, dict) else {}),
        }
        (analysis_dir / "pipeline_state.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        (analysis_dir / "report.md").write_text(
            "# Pipeline Summary\n\n"
            f"- Branch: {branch}\n"
            f"- Mode: galaxy_pipeline\n"
            f"- Galaxy server: {result.get('server_name', 'unknown')}\n"
            f"- Workflow: {result.get('workflow_id', 'unknown')}\n"
            f"- History ID: {result.get('history_id', 'unknown')}\n"
            f"- Analysis subtype: {analysis_subtype}\n"
            f"- Input roles: {', '.join(sorted(list((contract.get('input_files') or {}).keys()))) or 'none'}\n",
            encoding="utf-8",
        )
        write_execution_artifacts(
            context.state_store.state.output_dir,
            execution_decision=context.execution_decision or {},
            capability_status=context.capability_status,
            galaxy_jobs=context.galaxy_jobs,
        )
        context.state_store.set_context("analysis_pipeline_summary", summary)
        context.state_store.set_context("analysis_summary", context.analysis)
        return {"skipped": False, "mode": "galaxy_pipeline", "branch": branch, "event_name": "pipeline_started"}

    def _step_figure_table_planning(self, context: WorkflowContext) -> dict[str, object]:
        analysis_dir = Path(context.state_store.state.output_dir) / "analysis"
        figure_plan_path = analysis_dir / "figure_plan.json"
        table_plan_path = analysis_dir / "table_plan.json"
        context.figure_plans = [
            FigurePlan("Figure 1", "Workflow overview", "Online-first research paper workflow."),
            FigurePlan("Figure 2", "Evidence summary", "Summary of ranked sources and extracted claims."),
        ]
        context.table_plans = [
            TablePlan("Table 1", "Sources used", "Ranked source inventory."),
            TablePlan("Table 2", "Claims matrix", "Claim-to-evidence mapping."),
        ]
        figure_plan_path.write_text(json.dumps(to_jsonable(context.figure_plans), indent=2), encoding="utf-8")
        table_plan_path.write_text(json.dumps(to_jsonable(context.table_plans), indent=2), encoding="utf-8")
        context.generated_figures = [
            generate_workflow_figure(context.state_store.state.output_dir),
            generate_evidence_summary_figure(context.state_store.state.output_dir, context.sources, context.claims),
        ]
        context.generated_tables = generate_tables(context.state_store.state.output_dir, context.sources, context.claims)
        if isinstance(context.analysis, dict):
            context.generated_figures.extend(list(context.analysis.get("figures", []) or []))
            context.generated_tables.extend(list(context.analysis.get("tables", []) or []))
        return {
            "figure_count": len(context.generated_figures),
            "table_count": len(context.generated_tables),
            "event_name": "figure_created",
        }

    def _step_draft_sections(self, context: WorkflowContext) -> dict[str, object]:
        if context.research_plan is None:
            context.research_plan = build_research_plan(context.raw_input)
        self._refresh_novelty_claims(context)
        context.citations = build_citations(context.sources, context.claims)
        claim_paths = write_claim_outputs(context.state_store.state.output_dir, context.claims)
        citation_paths = self._write_citation_artifacts(context)
        novelty_paths = write_novelty_outputs(context.state_store.state.output_dir, context.novelty_claims)
        context.manuscript_plan = build_manuscript_plan(context.research_plan, context.claims, context.sources)
        context.section_drafts = draft_sections(
            context.research_plan,
            context.manuscript_plan,
            context.claims,
            context.sources,
            context.pipeline_decision or {},
            figure_paths=context.generated_figures + context.generated_tables,
            analysis_summary=context.analysis,
        )
        evidence_paths = write_evidence_artifacts(
            context.state_store.state.output_dir,
            context.claims,
            context.sources,
            sections=[section.section_name for section in context.section_drafts],
        )
        context.state_store.set_context("manuscript_plan", context.manuscript_plan)
        context.state_store.set_context("claims", context.claims)
        context.state_store.set_context("citations", context.citations)
        context.state_store.set_context("novelty_claims", context.novelty_claims)
        context.state_store.set_context("section_drafts", context.section_drafts)
        context.state_store.set_context(
            "claim_output_paths",
            {**context.state_store.state.context.get("claim_output_paths", {}), **claim_paths, **citation_paths, **novelty_paths, **evidence_paths},
        )
        return {"section_count": len(context.section_drafts), "event_name": "section_drafted"}

    def _step_style_rewrite(self, context: WorkflowContext) -> dict[str, object]:
        reference = context.runtime_options.get("style_reference", self.workflow.policy.get("style_reference", "configs/style_reference.md"))
        context.style_profile = extract_style_profile(reference)
        rewritten: list[SectionDraft] = []
        for section in context.section_drafts:
            rewritten.append(
                SectionDraft(
                    section_name=section.section_name,
                    content=apply_style_profile(section.content, context.style_profile),
                    citations=section.citations,
                    claim_ids=section.claim_ids,
                )
            )
        context.section_drafts = rewritten
        combined_text = "\n".join(item.content for item in context.section_drafts)
        context.style_report = check_style_drift(
            combined_text,
            context.style_profile,
            max_drift=float(context.runtime_options.get("style_max_drift", context.workflow.policy.get("style_max_drift", 8.0))),
        )
        style_paths = write_style_profile(context.state_store.state.output_dir, context.style_profile, context.style_report)
        context.state_store.set_context("style_paths", style_paths)
        return {"style_profile": style_paths["style_profile"], "event_name": "style_rewritten"}

    def _step_citation_validation(self, context: WorkflowContext) -> dict[str, object]:
        context.citation_check = validate_citations(context.citations, context.claims, verification_verdicts=context.citation_verdicts)
        context.state_store.set_context("citation_check", context.citation_check)
        return {"citations_present": bool(context.citation_check.get("passed")), "event_name": "citation_validation_completed"}

    def _write_citation_artifacts(self, context: WorkflowContext) -> dict[str, str]:
        citation_paths = write_citation_outputs(context.state_store.state.output_dir, context.citations)
        context.citation_verdicts = verify_citations(
            context.citations,
            identity=NetworkIdentity.from_settings(self.pipeline.settings),
        )
        citation_errors_path = write_citation_errors(context.state_store.state.output_dir, context.citation_verdicts)
        context.state_store.set_context("citation_verification", context.citation_verdicts)
        return {**citation_paths, "citation_errors": citation_errors_path}

    def _step_claim_validation(self, context: WorkflowContext) -> dict[str, object]:
        context.claim_check = validate_claims(context.claims, context.sources, evidence_contract=context.evidence_contract)
        methods_check = validate_methods(
            context.sources,
            context.database_raw_results,
            execution_decision=context.execution_decision,
            analysis_summary=context.analysis,
            capability_status=context.capability_status,
        )
        results_check = validate_results(context.section_drafts, context.generated_figures, context.generated_tables, execution_decision=context.execution_decision, analysis_summary=context.analysis)
        limitations_check = validate_limitations(context.section_drafts)
        reproducibility_check = validate_reproducibility(context.state_store.state.output_dir)
        style_check = validate_style(context.style_report or {})
        evidence_check = validate_evidence_quality(context.sources, analysis_summary=context.analysis, evidence_contract=context.evidence_contract)
        validation_analysis_summary = self._validation_analysis_summary(context)
        context.novelty_check = validate_novelty(
            context.novelty_claims,
            context.sources,
            novelty_mode=self._novelty_mode(context),
            execution_decision=context.execution_decision,
            analysis_summary=validation_analysis_summary,
            intent_contract=context.intent_contract,
        )
        intent_check = self._intent_classification_check(context)
        context.validation_report = build_finish_validation_report(
            claim_check=context.claim_check,
            citation_check=context.citation_check or {},
            evidence_check=evidence_check,
            methods_check=methods_check,
            results_check=results_check,
            limitations_check=limitations_check,
            reproducibility_check=reproducibility_check,
            style_check=style_check,
            novelty_check=context.novelty_check,
            intent_check=intent_check,
            converter_error=None,
            converter_required=self._converter_required(context),
            required_gates=required_gates_for_contract(context.intent_contract),
            analysis_summary=validation_analysis_summary,
        )
        validation_paths = write_validation_outputs(context.state_store.state.output_dir, context.validation_report)
        extended_paths = write_extended_validation_outputs(
            context.state_store.state.output_dir,
            context.validation_report,
            claim_check=context.claim_check,
            citation_check=context.citation_check or {},
            evidence_check=evidence_check,
            reproducibility_check=reproducibility_check,
            methods_check=methods_check,
            results_check=results_check,
            novelty_check=context.novelty_check,
            intent_check=intent_check,
            required_gates=required_gates_for_contract(context.intent_contract),
        )
        _update_execution_summary_with_validation(
            context.state_store.state.output_dir,
            report=context.validation_report,
            claim_check=context.claim_check,
            evidence_check=evidence_check,
            methods_check=methods_check,
            results_check=results_check,
            novelty_check=context.novelty_check,
            intent_check=intent_check,
            required_gates=required_gates_for_contract(context.intent_contract),
        )
        context.state_store.set_context("claim_check", context.claim_check)
        context.state_store.set_context("evidence_check", evidence_check)
        context.state_store.set_context("novelty_check", context.novelty_check)
        context.state_store.set_context("validation_paths", {**validation_paths, **extended_paths})
        context.paper_outputs["submission_ready"] = bool(context.validation_report.passed)
        context.paper_outputs["execution_mode"] = str((context.execution_decision or {}).get("execution_mode", "literature_only"))
        context.paper_outputs["execution_branch"] = str((context.execution_decision or {}).get("branch", "literature_only"))
        context.state_store.set_context("paper_outputs", context.paper_outputs)
        return {
            "unsupported_claims": len(context.claim_check.get("unsupported_claims", [])),
            "event_name": "validation_passed" if context.claim_check.get("passed") else "validation_failed",
        }

    def _step_compile_final_paper(self, context: WorkflowContext) -> dict[str, object]:
        references_bib = str(Path(context.state_store.state.output_dir) / "manuscript" / "references.bib")
        title = context.manuscript_plan.title if context.manuscript_plan else context.raw_input
        run_status = derive_pipeline_run_status(context.execution_decision or {}, context.galaxy_jobs or [])
        sections = context.section_drafts
        if context.validation_report is not None and not context.validation_report.passed:
            title = "Preprint Readiness Blocked"
            sections = _blocked_readiness_sections(context)
        elif context.validation_report is not None:
            sections = [*context.section_drafts, _readiness_and_novelty_section(context, run_status)]
        verification_plan = None
        try:
            verification_plan = build_post_run_verification_plan(collect_inputs_from_context(context))
            section_md = render_verification_plan_section(verification_plan)
            if section_md and context.validation_report is not None:
                sections = [*sections, SectionDraft(section_name="Verification plan", content=section_md)]
        except Exception:
            verification_plan = None
        status_banner = _pipeline_status_banner(run_status, context.execution_decision or {})
        outputs = compile_manuscript(
            context.state_store.state.output_dir,
            title,
            sections,
            references_bib_path=references_bib if Path(references_bib).exists() else None,
            requested_formats=[item.strip().lower() for item in (context.report_formats or []) if item.strip()],
            status_banner=status_banner,
        )
        if context.validation_report is not None:
            methods_check = validate_methods(
                context.sources,
                context.database_raw_results,
                execution_decision=context.execution_decision,
                analysis_summary=context.analysis,
                capability_status=context.capability_status,
            )
            results_check = validate_results(context.section_drafts, context.generated_figures, context.generated_tables, execution_decision=context.execution_decision, analysis_summary=context.analysis)
            limitations_check = validate_limitations(context.section_drafts)
            reproducibility_check = validate_reproducibility(context.state_store.state.output_dir)
            style_check = validate_style(context.style_report or {})
            evidence_check = validate_evidence_quality(context.sources, analysis_summary=context.analysis, evidence_contract=context.evidence_contract)
            validation_analysis_summary = self._validation_analysis_summary(context)
            context.novelty_check = validate_novelty(
                context.novelty_claims,
                context.sources,
                novelty_mode=self._novelty_mode(context),
                execution_decision=context.execution_decision,
                analysis_summary=validation_analysis_summary,
                intent_contract=context.intent_contract,
            )
            intent_check = self._intent_classification_check(context)
            context.validation_report = build_finish_validation_report(
                claim_check=context.claim_check or {},
                citation_check=context.citation_check or {},
                evidence_check=evidence_check,
                methods_check=methods_check,
                results_check=results_check,
                limitations_check=limitations_check,
                reproducibility_check=reproducibility_check,
                style_check=style_check,
                novelty_check=context.novelty_check,
                intent_check=intent_check,
                converter_error=outputs.get("converter_error"),
                converter_required=self._converter_required(context),
                required_gates=required_gates_for_contract(context.intent_contract),
                analysis_summary=validation_analysis_summary,
            )
            write_validation_outputs(context.state_store.state.output_dir, context.validation_report)
            write_extended_validation_outputs(
                context.state_store.state.output_dir,
                context.validation_report,
                claim_check=context.claim_check or {},
                citation_check=context.citation_check or {},
                evidence_check=evidence_check,
                reproducibility_check=reproducibility_check,
                methods_check=methods_check,
                results_check=results_check,
                novelty_check=context.novelty_check,
                intent_check=intent_check,
                required_gates=required_gates_for_contract(context.intent_contract),
            )
            _update_execution_summary_with_validation(
                context.state_store.state.output_dir,
                report=context.validation_report,
                claim_check=context.claim_check or {},
                evidence_check=evidence_check,
                methods_check=methods_check,
                results_check=results_check,
                novelty_check=context.novelty_check,
                intent_check=intent_check,
                required_gates=required_gates_for_contract(context.intent_contract),
            )
            context.state_store.set_context("evidence_check", evidence_check)
            context.state_store.set_context("novelty_check", context.novelty_check)
        if verification_plan is None:
            try:
                verification_plan = build_post_run_verification_plan(collect_inputs_from_context(context))
            except Exception:
                verification_plan = None
        if verification_plan is not None:
            try:
                write_post_run_verification_outputs(context.state_store.state.output_dir, verification_plan)
                context.state_store.set_context("post_run_verification", verification_plan)
            except Exception:
                pass
        context.paper_outputs.update(outputs)
        context.paper_outputs["submission_ready"] = bool(context.validation_report.passed) if context.validation_report else False
        context.paper_outputs["execution_mode"] = str((context.execution_decision or {}).get("execution_mode", "literature_only"))
        context.paper_outputs["execution_branch"] = str((context.execution_decision or {}).get("branch", "literature_only"))
        context.state_store.state.report_path = str(outputs.get("markdown"))
        context.state_store.set_context("paper_outputs", context.paper_outputs)
        context.state_store.set_context("report_paths", {"markdown": outputs.get("markdown"), "html": outputs.get("html")})
        return {"markdown": outputs.get("markdown"), "event_name": "paper_compiled"}

    def _step_generate_supplement(self, context: WorkflowContext) -> dict[str, object]:
        supplement_dir = Path(context.state_store.ensure_subdir("supplement"))
        methods_path = supplement_dir / "supplementary_methods.md"
        data_path = supplement_dir / "data_availability.md"
        code_path = supplement_dir / "code_availability.md"
        versions_path = supplement_dir / "database_versions.md"
        tool_versions_path = supplement_dir / "tool_versions.md"
        methods_path.write_text(
            "# Supplementary Methods\n\n"
            "This run used an online-first retrieval strategy, ranked sources by trust tier, preserved contradiction metadata, and invoked local or Galaxy analysis when the execution router classified the request as computational.\n",
            encoding="utf-8",
        )
        data_path.write_text(
            "# Data Availability\n\n"
            "Source metadata, claim matrices, and generated manuscript artifacts are stored in this run directory.\n",
            encoding="utf-8",
        )
        code_path.write_text(
            "# Code Availability\n\n"
            "Godsgate v1 generated this package from the local repository state and did not generate new analysis code by default.\n",
            encoding="utf-8",
        )
        versions_path.write_text(
            "# Database Versions\n\n"
            + "\n".join(
                f"- {source.database_name or source.provider or source.source_id}: {source.version or source.metadata.get('version', 'not reported')}"
                for source in context.sources
            )
            + "\n",
            encoding="utf-8",
        )
        tool_versions_path.write_text(
            "# Tool Versions\n\n"
            f"- agent runtime: {self.agent_name}\n"
            f"- workflow: {context.workflow.name}\n"
            f"- database connectors used: {', '.join(item.get('connector_name', '') for item in context.database_route_plan) or 'none'}\n",
            encoding="utf-8",
        )
        return {"supplement_dir": str(supplement_dir), "event_name": "supplement_generated"}

    def _step_package_run(self, context: WorkflowContext) -> dict[str, object]:
        outputs = package_repo_export(
            context.state_store.state.output_dir,
            include_repo_export=bool(context.runtime_options.get("include_repo_export", self.workflow.policy.get("include_repo_export", False))),
            commands_used=[f"{self.agent_name}:{self.workflow.name}"],
            launch_context=context.launch_context,
        )
        try:
            outputs.update(write_run_index(context.state_store.state.output_dir))
        except Exception:
            pass
        debug_path = Path(context.state_store.state.output_dir) / "debug_bundle.json"
        debug_path.write_text(
            json.dumps(
                {
                    "events_path": str(Path(context.state_store.state.output_dir) / "events.jsonl"),
                    "database_route_plan": context.database_route_plan,
                    "database_raw_results_count": len(context.database_raw_results),
                    "validation_paths": context.state_store.state.context.get("validation_paths", {}),
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        outputs["debug_bundle"] = str(debug_path)
        context.paper_outputs.update(outputs)
        context.state_store.set_context("paper_outputs", context.paper_outputs)
        return {"repo_export": outputs.get("repo_export"), "event_name": "package_completed"}

    def _converter_required(self, context: WorkflowContext) -> bool:
        requested_formats = [item.strip().lower() for item in (context.report_formats or []) if item]
        if not requested_formats:
            requested_formats = [item.strip().lower() for item in str(context.runtime_options.get("paper_format", "md,html")).split(",") if item.strip()]
        return any(item in {"docx", "pdf"} for item in requested_formats)

    def _intent_classification_check(self, context: WorkflowContext) -> dict[str, object]:
        contract = context.intent_contract
        if contract is None:
            return {
                "passed": False,
                "blocking_issues": ["hermes_required_unavailable"],
                "required_prerequisites": ["Hermes manuscript intent classification is required for paper-producing workflows."],
            }
        return {
            "passed": not contract.blocks_manuscript,
            "classification_status": contract.classification_status,
            "blocking_issues": list(contract.blocking_issues),
            "required_prerequisites": (
                ["Hermes manuscript intent classification is required for paper-producing workflows."]
                if contract.classification_status == "unavailable"
                else []
            ),
        }

    def _build_homology_plan(self, context: WorkflowContext) -> list[dict[str, str]]:
        plan_by_type = context.workflow.homology.plan_by_sequence_type
        sequence_type = context.record.sequence_type.value
        translated_protein = str((context.preprocessing or {}).get("translated_protein") or "")
        query_by_program = {
            "blastn": context.record.sequence,
            "blastx": context.record.sequence,
            "blastp": context.record.sequence,
            "tblastn": translated_protein if context.record.sequence_type.value in {"DNA", "RNA"} else context.record.sequence,
        }
        plan: list[dict[str, str]] = []
        for program in plan_by_type.get(sequence_type, []):
            query_sequence = query_by_program.get(program, context.record.sequence)
            if not query_sequence:
                continue
            plan.append(
                {
                    "program": program,
                    "database": self._database_for_homology_program(program, context.workflow.homology.databases.get(program)),
                    "query_sequence": query_sequence,
                }
            )
        return plan

    def _run_alignment_followup(self, context: WorkflowContext) -> AlignmentSummary:
        query_identifier, query_sequence, query_mode, comparable_hits = self.pipeline._build_alignment_query(
            context.record,
            context.preprocessing,
            context.analysis["ranked_hits"],
        )
        sequences = [(query_identifier, query_sequence)]
        seen_accessions = {query_identifier}
        top_hits = context.workflow.follow_up.alignment.top_hits

        for hit in comparable_hits[:top_hits]:
            if hit.accession in seen_accessions:
                continue
            fetched = self.pipeline.retrieval.fetch_accession(
                hit.accession,
                strategy=context.workflow.retrieval.strategy,
                sources=context.workflow.retrieval.sources,
            )
            if not fetched:
                continue
            homolog_sequence = self.pipeline._alignment_sequence_from_record(fetched, query_mode)
            if not homolog_sequence:
                continue
            sequences.append((hit.accession, homolog_sequence))
            seen_accessions.add(hit.accession)

        if len(sequences) < 2:
            raise AlignmentUnavailableError("Unable to resolve comparable homolog sequences for alignment follow-up.")

        selected_program = context.workflow.follow_up.alignment.preferred_program or self.pipeline.settings.alignment.preferred_program
        alignment_output = self.pipeline.alignment.run(sequences, program=selected_program)
        return summarize_alignment_output(
            alignment_output,
            program=selected_program,
            query_identifier=query_identifier,
            source_programs=sorted({hit.source_program for hit in comparable_hits}),
        )

    def _default_database(self, program: str) -> str:
        return self.pipeline.settings.blast.nr_database if program in {"blastp", "blastx"} else self.pipeline.settings.blast.nt_database

    def _database_for_homology_program(self, program: str, configured_database: str | None = None) -> str:
        if program in {"blastp", "blastx"}:
            curated = str(getattr(self.pipeline.settings.blast, "curated_protein_database", "") or "")
        else:
            curated = str(getattr(self.pipeline.settings.blast, "curated_nucleotide_database", "") or "")
        return curated or str(configured_database or self._default_database(program))

    def _rule_context(self, context: WorkflowContext) -> dict[str, Any]:
        strict_hit_count = len((context.homology or {}).get("hits", []))
        relaxed_hit_count = len((context.homology or {}).get("relaxed_hits", []))
        confidence = context.inference.confidence if context.inference else 0.0
        evidence_quality = context.evidence_quality or {}
        return {
            "strict_hit_count": strict_hit_count,
            "relaxed_hit_count": relaxed_hit_count,
            "usable_alignment_hit_count": int(evidence_quality.get("usable_alignment_hit_count", 0) or 0),
            "placeholder_only_hits": bool(evidence_quality.get("only_placeholder_hits")),
            "smoke_test_environment": bool(evidence_quality.get("smoke_test_environment")),
            "confidence": confidence,
            "analysis_mode": context.analysis_mode,
            "workflow_iterations": context.workflow_iterations,
            "contradiction_count": len(context.contradictions),
            "support_channel_count": int((context.evidence_state or {}).get("support_channel_count", 0) or 0),
            "best_target_trust_score": float((context.evidence_state or {}).get("best_target_trust_score", 0.0) or 0.0),
            "environment_limited": bool((context.evidence_state or {}).get("environment_limited")),
        }

    def _handle_optional_step_failure(self, context: WorkflowContext, step_name: str, exc: Exception) -> bool:
        if isinstance(exc, (BlastPrerequisiteError, DomainPrerequisiteError)):
            return False
        if step_name == "homology_search":
            context.homology = {
                "plan": [],
                "hits_by_program": {},
                "raw_hits": [],
                "hits": [],
                "relaxed_hits": [],
                "errors": {"homology_search": str(exc)},
                "error_kinds": {"homology_search": "error"},
                "status": "degraded_no_hits",
                "timed_out": False,
            }
            context.state_store.set_context("homology", context.homology)
            context.state_store.set_context("homology_status", "degraded_no_hits")
            return True
        if step_name == "domain_annotation":
            context.domains = []
            context.state_store.set_context("domains", context.domains)
            return True
        if step_name == "alignment_followup":
            context.alignment = None
            context.alignment_decision = {
                "decision": "skip_alignment_followup",
                "reason": "alignment_unavailable",
            }
            context.decisions.append(
                {
                    "step": "alignment_followup",
                    "decision": "skip_alignment_followup",
                    "reason": "alignment_unavailable",
                    "detail": str(exc),
                }
            )
            context.state_store.set_context("alignment_decision", context.alignment_decision)
            return True
        return False

    def _convergence_stop_reason(
        self,
        context: WorkflowContext,
        pass_index: int,
        max_passes: int,
        delta: dict[str, object],
    ) -> str | None:
        if not context.record or context.record.sequence_type == SequenceType.UNKNOWN:
            return "stopped_invalid_target"
        if any(item.get("code") == "organism_mismatch" for item in context.contradictions):
            return "stalled_unresolved_contradiction"
        if context.evidence_state.get("environment_limited") and not context.evidence_state.get("final_support_channels"):
            return "stalled_environment_limited"
        if context.contradictions and pass_index > 1 and not delta.get("improved"):
            return "stalled_unresolved_contradiction"
        if (
            self.workflow.convergence.stop_on_high_confidence_convergence
            and context.inference is not None
            and context.inference.confidence >= 0.75
            and not context.contradictions
            and len(context.evidence_state.get("final_support_channels", [])) >= 2
        ):
            return "converged_high_confidence"
        if pass_index >= max_passes:
            return "converged_partial" if not context.contradictions else "stalled_unresolved_contradiction"
        return None

    def _next_convergence_action(self, context: WorkflowContext) -> str | None:
        if context.analysis_mode == "strict" and len((context.homology or {}).get("hits", [])) == 0 and len((context.homology or {}).get("relaxed_hits", [])) > 0:
            return "reassess_homology_mode"
        metadata_enriched_from = (((context.record.metadata or {}).get("normalization", {}) if context.record and isinstance(context.record.metadata, dict) else {}) or {}).get("metadata_enriched_from", [])
        entity_confidence = context.entity_evidence.confidence if context.entity_evidence is not None else 0.0
        if context.parsed and context.parsed.kind.value in {"gene_symbol", "accession"} and ("NCBI" not in list(metadata_enriched_from or []) or entity_confidence < 0.75):
            return "enrich_entity_metadata"
        if (
            self.workflow.convergence.allow_target_reselection
            and context.parsed
            and context.parsed.kind.value in {"gene_symbol", "accession"}
            and "partial_record" in list((((context.record.metadata or {}).get("normalization", {}) if context.record and isinstance(context.record.metadata, dict) else {}) or {}).get("quality_flags", []))
        ):
            return "refine_target"
        if context.alignment is None and self._alignment_skip_reason(context) is None and context.inference is not None and context.inference.confidence < self.workflow.follow_up.confidence_threshold:
            return "run_alignment_followup"
        return None

    def _execute_convergence_action(self, context: WorkflowContext, action: str) -> bool:
        if action == "reassess_homology_mode":
            if context.analysis_mode == "relaxed" or not (context.homology or {}).get("relaxed_hits"):
                return False
            context.analysis_mode = "relaxed"
            context.analysis = analyze_hits(list((context.homology or {}).get("relaxed_hits", [])))
            context.analysis["mode"] = context.analysis_mode
            context.evidence_quality = self._build_evidence_quality(context)
            context.environment_warnings = self._build_environment_warnings(context)
            context.domains = self.pipeline.domains.annotate(self.pipeline._domain_target_record(context.record, context.preprocessing), context.analysis["ranked_hits"]) if self.pipeline._domain_target_record(context.record, context.preprocessing).sequence_type == SequenceType.PROTEIN else []
            context.inference = self.pipeline.inference.infer(
                context.record,
                context.analysis["ranked_hits"],
                context.domains,
                context.analysis["consensus_terms"],
                context.entity_evidence,
                alignment_summary=context.alignment,
                evidence_state=context.evidence_state,
            )
            self._apply_low_information_guidance(context)
            return True
        if action in {"enrich_entity_metadata", "refine_target"}:
            before = self._record_fingerprint(context.record)
            refined = self.pipeline.retrieval.refine_record(
                context.record,
                context.parsed,
                strategy=context.workflow.retrieval.strategy,
                sources=context.workflow.retrieval.sources,
                allow_target_reselection=action == "refine_target" and self.workflow.convergence.allow_target_reselection,
            )
            context.record = refined
            raw_entity = (context.record.metadata or {}).get("entity_evidence")
            context.entity_evidence = EntityEvidence.from_dict(raw_entity) if isinstance(raw_entity, dict) else None
            context.preprocessing = preprocess_sequence(context.record)
            if before != self._record_fingerprint(context.record):
                context.homology = self.pipeline.homology.search_plan(self._build_homology_plan(context), context.workflow.homology.relaxed_filters)
                selected_hits = list((context.homology or {}).get("relaxed_hits" if context.analysis_mode == "relaxed" else "hits", []))
                context.analysis = analyze_hits(selected_hits)
                context.analysis["mode"] = context.analysis_mode
                context.evidence_quality = self._build_evidence_quality(context)
                context.environment_warnings = self._build_environment_warnings(context)
                domain_record = self.pipeline._domain_target_record(context.record, context.preprocessing)
                context.domains = self.pipeline.domains.annotate(domain_record, context.analysis["ranked_hits"]) if domain_record.sequence_type == SequenceType.PROTEIN else []
            context.inference = self.pipeline.inference.infer(
                context.record,
                context.analysis["ranked_hits"],
                context.domains,
                context.analysis["consensus_terms"],
                context.entity_evidence,
                alignment_summary=context.alignment,
                evidence_state=context.evidence_state,
            )
            self._apply_low_information_guidance(context)
            context.state_store.set_context("sequence_record", context.record)
            if context.entity_evidence is not None:
                context.state_store.set_context("entity_evidence", context.entity_evidence)
            context.state_store.set_context("preprocessing", context.preprocessing)
            context.state_store.set_context("homology", context.homology)
            context.state_store.set_context("analysis", context.analysis)
            context.state_store.set_context("domains", context.domains)
            context.state_store.set_context("inference", context.inference)
            return True
        if action == "run_alignment_followup":
            context.alignment = self._run_alignment_followup(context)
            context.pass_counters["alignment_followup_passes"] = int(context.pass_counters.get("alignment_followup_passes", 0) or 0) + 1
            context.alignment_decision = {"decision": "run_alignment_followup", "reason": "convergence_alignment_refinement"}
            context.inference = self.pipeline.inference.infer(
                context.record,
                context.analysis["ranked_hits"],
                context.domains,
                context.analysis["consensus_terms"],
                context.entity_evidence,
                alignment_summary=context.alignment,
                evidence_state=context.evidence_state,
            )
            self._apply_low_information_guidance(context)
            context.state_store.set_context("alignment", context.alignment)
            context.state_store.set_context("alignment_decision", context.alignment_decision)
            context.state_store.set_context("inference", context.inference)
            return True
        return False

    def _record_fingerprint(self, record: SequenceRecord | None) -> tuple[object, ...]:
        if record is None:
            return ()
        return (
            record.identifier,
            record.sequence,
            record.organism,
            (record.annotations or {}).get("protein_name"),
            (record.annotations or {}).get("entity_summary"),
        )

    def _build_evidence_quality(self, context: WorkflowContext) -> dict[str, object]:
        strict_hits = list((context.homology or {}).get("hits", []))
        relaxed_hits = list((context.homology or {}).get("relaxed_hits", []))
        ranked_hits = list((context.analysis or {}).get("ranked_hits", []))
        comparable_hits = self._usable_alignment_hits(context)
        blast_environment = self._blast_environment_quality(context)
        return {
            "strict_hit_count": len(strict_hits),
            "relaxed_hit_count": len(relaxed_hits),
            "selected_hit_count": len(ranked_hits),
            "usable_alignment_hit_count": len(comparable_hits),
            "no_filtered_hits": len(strict_hits) == 0,
            "no_relaxed_hits": len(relaxed_hits) == 0,
            "only_placeholder_hits": bool(ranked_hits) and all(is_placeholder_blast_hit(hit) for hit in ranked_hits),
            "smoke_test_environment": blast_environment["smoke_test_environment"],
            "tiny_blast_databases": blast_environment["tiny_blast_databases"],
            "hermes_unavailable": not bool((context.capability_status.get("hermes_inference") or {}).get("ready")),
        }

    def _build_environment_warnings(self, context: WorkflowContext) -> list[dict[str, str]]:
        warnings: list[dict[str, str]] = self._identity_environment_warnings()
        evidence_quality = context.evidence_quality or {}
        if evidence_quality.get("smoke_test_environment"):
            warnings.append(
                {
                    "code": "smoke_test_blast_databases",
                    "message": "BLAST databases appear to be smoke-test seed databases, so homology evidence is incomplete.",
                }
            )
        elif evidence_quality.get("tiny_blast_databases"):
            warnings.append(
                {
                    "code": "tiny_blast_databases",
                    "message": "Configured BLAST databases are very small, so homology evidence may be sparse or misleading.",
                }
            )
        if evidence_quality.get("hermes_unavailable"):
            warnings.append(
                {
                    "code": "hermes_unavailable",
                    "message": "Hermes inference is unavailable, so this run used heuristic inference only.",
                }
            )
        if evidence_quality and (
            evidence_quality.get("no_filtered_hits")
            or evidence_quality.get("only_placeholder_hits")
            or not evidence_quality.get("usable_alignment_hit_count")
        ):
            warnings.append(
                {
                    "code": "weak_biological_support",
                    "message": "The current function statement is not strongly supported by biologically useful homolog evidence.",
                }
            )
        return warnings

    def _identity_environment_warnings(self) -> list[dict[str, str]]:
        settings = getattr(self.pipeline, "settings", None)
        if settings is None or not is_placeholder_email((settings.retrieval.email or "").strip()):
            return []
        return [
            {
                "code": "ncbi_contact_missing",
                "message": (
                    "No real NCBI contact email is configured ([retrieval].email), so PubMed/NCBI "
                    "requests may be throttled and yield placeholder-dominated evidence."
                ),
            }
        ]

    def _blast_environment_quality(self, context: WorkflowContext) -> dict[str, bool]:
        if self._uses_remote_blast_results(context):
            return {"smoke_test_environment": False, "tiny_blast_databases": False}
        statuses = context.capability_status or {}
        blast_entries = [statuses.get("blast_nt") or {}, statuses.get("blast_nr") or {}]
        metadata_items = [entry.get("metadata") or {} for entry in blast_entries if entry.get("configured") and entry.get("ready")]
        return {
            "smoke_test_environment": any(
                metadata.get("scientific_quality") == "seed" or bool(metadata.get("looks_like_smoke_test"))
                for metadata in metadata_items
            ),
            "tiny_blast_databases": any(
                bool(metadata.get("is_tiny"))
                or (
                    metadata.get("scientific_quality") == "unknown"
                    and metadata.get("total_bases_or_residues") is not None
                )
                for metadata in metadata_items
            ),
        }

    def _search_space_limited(self, context: WorkflowContext) -> bool:
        provenance = self._homology_search_provenance(context)
        completed = [entry for entry in provenance if bool(entry.get("completed"))]
        if not completed:
            return False
        has_completed_local_non_publication = any(
            _is_local_similarity_backend(entry.get("backend")) and not bool(entry.get("database_publication_ready"))
            for entry in completed
        )
        has_completed_publication_grade = any(
            _is_remote_similarity_backend(entry.get("backend"))
            or (_is_local_similarity_backend(entry.get("backend")) and bool(entry.get("database_publication_ready")))
            for entry in completed
        )
        return has_completed_local_non_publication and not has_completed_publication_grade

    def _homology_search_provenance(self, context: WorkflowContext) -> list[dict[str, object]]:
        homology = context.homology or {}
        provenance = homology.get("search_provenance", [])
        return [dict(entry) for entry in provenance if isinstance(entry, dict)]

    def _database_scope(self, context: WorkflowContext) -> dict[str, object]:
        provenance = self._homology_search_provenance(context)
        completed = [entry for entry in provenance if bool(entry.get("completed"))]
        scope_entries = completed or provenance
        qualities = [str(entry.get("scientific_quality") or "unknown") for entry in scope_entries]
        publication_ready = [bool(entry.get("database_publication_ready")) for entry in scope_entries]
        hit_counts = [int(entry.get("hit_count") or 0) for entry in scope_entries]
        quality = _summarize_values(qualities, default="unknown")
        record_count = sum(hit_counts)
        scope = {
            "scientific_quality": quality,
            "record_count": record_count,
            "publication_ready": bool(publication_ready) and all(publication_ready),
            "databases": list(dict.fromkeys(str(entry.get("database")) for entry in scope_entries if entry.get("database"))),
        }
        scope["label"] = _database_scope_label(scope)
        return scope

    def _report_provenance(self, context: WorkflowContext) -> dict[str, object]:
        return {
            "function_inference": {"source": getattr(context.inference, "source", "unknown")},
            "report_synthesis": {"source": "template"},
            "homology_backend": self._homology_backends(context),
            "database_scope": self._database_scope(context),
        }

    def _sequence_report_readiness_tiers(self, context: WorkflowContext) -> dict[str, object]:
        database_scope = self._database_scope(context)
        search_space_limited = bool((context.evidence_state or {}).get("search_space_limited") or (context.inference_quality or {}).get("search_space_limited"))
        scope_recorded = bool(database_scope.get("databases") or int(database_scope.get("record_count") or 0))
        scope_publication_ready = bool(database_scope.get("publication_ready"))
        publication_reasons: list[str] = []
        if search_space_limited:
            publication_reasons.append("limited_search_space")
        if scope_recorded and not scope_publication_ready:
            publication_reasons.append("database_scope_not_publication_ready")
        publication_grade = not publication_reasons
        novelty_assessment = assess_novelty(
            novelty_required=False,
            answer_ready=True,
            pipeline_execution_blocked=False,
            novelty_blockers=[],
            novelty_mode="sequence",
            search_space_limited=search_space_limited,
        )
        return {
            "answer_ready": True,
            "publication_grade": publication_grade,
            "novelty_assessed": novelty_assessment["novelty_assessed"],
            "novelty_required": False,
            "novelty_requirements_to_establish": list(novelty_assessment["requirements_to_establish"]),
            "pipeline_execution_blocked": False,
            "publication_blocking_checks": ["resolved_evidence_present"] if publication_reasons else [],
            "publication_blocking_reasons": publication_reasons,
        }

    def _homology_backends(self, context: WorkflowContext) -> list[str]:
        backends = [
            str(entry.get("backend"))
            for entry in self._homology_search_provenance(context)
            if entry.get("backend")
        ]
        return list(dict.fromkeys(backends))

    def _uses_remote_blast_results(self, context: WorkflowContext) -> bool:
        hits: list[object] = []
        analysis = dict(context.analysis or {})
        hits.extend(list(analysis.get("ranked_hits", []) or []))
        homology = dict(context.homology or {})
        for key in ("raw_hits", "hits", "relaxed_hits"):
            hits.extend(list(homology.get(key, []) or []))
        hits_by_program = homology.get("hits_by_program")
        if isinstance(hits_by_program, dict):
            for program_hits in hits_by_program.values():
                hits.extend(list(program_hits or []))
        return any(self._is_remote_blast_hit(hit) for hit in hits)

    def _is_remote_blast_hit(self, hit: object) -> bool:
        return _is_publication_grade_hit(hit)

    def _usable_alignment_hits(self, context: WorkflowContext) -> list[BlastHit]:
        if not context.record or not context.preprocessing or not context.analysis:
            return []
        _, _, _, comparable_hits = self.pipeline._build_alignment_query(
            context.record,
            context.preprocessing,
            context.analysis["ranked_hits"],
        )
        return [hit for hit in comparable_hits if not is_placeholder_blast_hit(hit)]

    def _alignment_skip_reason(self, context: WorkflowContext) -> str | None:
        evidence_quality = context.evidence_quality or {}
        if evidence_quality.get("smoke_test_environment") and evidence_quality.get("only_placeholder_hits"):
            return "smoke_test_environment"
        strict_count = int(evidence_quality.get("strict_hit_count", 0) or 0)
        relaxed_count = int(evidence_quality.get("relaxed_hit_count", 0) or 0)
        usable_count = int(evidence_quality.get("usable_alignment_hit_count", 0) or 0)
        if strict_count == 0 and relaxed_count == 0:
            return "insufficient_homolog_evidence"
        if usable_count == 0:
            return "insufficient_homolog_evidence"
        if evidence_quality.get("only_placeholder_hits"):
            return "smoke_test_environment"
        return None

    def _apply_low_information_guidance(self, context: WorkflowContext) -> None:
        if context.inference is None:
            return
        existing_rationale = list(context.inference.rationale)
        warning_lines = [item["message"] for item in context.environment_warnings if item.get("message")]
        context.inference.rationale = list(dict.fromkeys(existing_rationale + warning_lines))
        if context.alignment is not None:
            return
        evidence_quality = context.evidence_quality or {}
        low_information = bool(
            evidence_quality.get("smoke_test_environment")
            or evidence_quality.get("only_placeholder_hits")
            or evidence_quality.get("no_filtered_hits")
            or not evidence_quality.get("usable_alignment_hit_count")
        )
        if not low_information:
            return
        next_steps: list[str] = []
        if evidence_quality.get("smoke_test_environment") or evidence_quality.get("tiny_blast_databases"):
            next_steps.append("Use completed remote similarity search, an institutional backend, or a user-provided curated database before treating homology results as biologically complete.")
        normalization = (context.record.metadata or {}).get("normalization", {}) if context.record and isinstance(context.record.metadata, dict) else {}
        if isinstance(normalization, dict) and normalization.get("parsed_kind") in {"gene_symbol", "accession"}:
            next_steps.append("Retry with a curated canonical protein accession if you want sequence-first follow-up on a specific product.")
        next_steps.append("Use `research-paper` for literature, pathway, or gene-level biology questions that are broader than sequence evidence.")
        next_steps.append("Inspect domains and conserved motifs only as provisional clues until stronger homolog evidence is available.")
        context.inference.recommended_next_steps = next_steps


def _summarize_values(values: list[str], *, default: str) -> str:
    cleaned = [value for value in values if value]
    if not cleaned:
        return default
    unique = list(dict.fromkeys(cleaned))
    return unique[0] if len(unique) == 1 else "mixed"


def _database_scope_label(scope: dict[str, object]) -> str:
    quality = str(scope.get("scientific_quality") or "unknown")
    record_count = int(scope.get("record_count") or 0)
    publication_ready = bool(scope.get("publication_ready"))
    plural = "" if record_count == 1 else "s"
    readiness = "publication-ready" if publication_ready else "not publication-ready"
    return f"{quality} ({record_count} record{plural}, {readiness})"


def _pipeline_status_banner(run_status: str, execution_decision: dict[str, object]) -> str:
    blocking = [str(item) for item in (execution_decision.get("blocking_issues", []) or []) if str(item)]
    reason = blocking[0] if blocking else "no executable backend was bound"
    if run_status == "PIPELINE_EXECUTED":
        if execution_decision.get("scientific_quality") == "exploratory_local":
            return (
                "> **Run status: PIPELINE_EXECUTED (LOCAL EXPLORATORY).** Differential expression was "
                "computed locally with a lightweight group-mean log2 fold-change method "
                "(analysis_origin: local_normalization_from_uploaded_inputs), not a Galaxy/DESeq2-validated "
                "pipeline; treat magnitudes as exploratory."
            )
        return (
            "> **Run status: PIPELINE_EXECUTED.** A bioinformatics pipeline executed for this run; "
            "see `analysis/galaxy_jobs.json` for execution provenance."
        )
    if run_status == "PIPELINE_BLOCKED":
        return (
            "> **Run status: PIPELINE_BLOCKED - NO COMPUTATIONAL RESULTS.** A pipeline was required but "
            f"could not execute ({reason}). Any quantitative statements below come from literature "
            "synthesis only, not from an executed analysis."
        )
    if run_status == "PIPELINE_SKIPPED":
        return (
            "> **Run status: PIPELINE_SKIPPED.** No bioinformatics pipeline was run for this request; "
            "this document is a literature/design synthesis, not a computational result."
        )
    return (
        "> **Run status: LITERATURE_ONLY.** This is a literature evidence synthesis. "
        "No bioinformatics pipeline was executed."
    )


def _describe_blast_command_safely(controller: object, program: str, database_name: str, sequence: str) -> list[str]:
    describe = getattr(controller, "describe_command", None)
    if not callable(describe):
        return []
    try:
        return list(describe(program, database_name, sequence=sequence))
    except Exception:
        return []


def _blocked_readiness_sections(context: WorkflowContext) -> list[SectionDraft]:
    report = context.validation_report
    blocking_checks = [
        str(item.get("name"))
        for item in ((report.checks if report else []) or [])
        if not bool(item.get("passed")) and item.get("name") not in {"docx_pdf_converter_available", "reproducibility_complete"}
    ]
    evidence_check = dict(context.state_store.state.context.get("evidence_check", {}) or {})
    methods_check = validate_methods(
        context.sources,
        context.database_raw_results,
        execution_decision=context.execution_decision,
        analysis_summary=context.analysis,
        capability_status=context.capability_status,
    )
    decision = dict(context.execution_decision or {})
    required_prerequisites = [str(item) for item in decision.get("required_prerequisites", []) or []]
    blocking_issues = [str(item) for item in decision.get("blocking_issues", []) or []]

    lines = [
        "## Preprint readiness blocked",
        "",
        "Godsgate did not produce a preprint-level manuscript because the run failed one or more readiness gates.",
        "",
        "Blocking checks:",
    ]
    if blocking_checks:
        lines.extend(f"- {item}" for item in blocking_checks)
    else:
        lines.append("- readiness_not_confirmed")

    lines.extend(
        [
            "",
            "Evidence status:",
            f"- Relevant resolved sources: {evidence_check.get('relevant_resolved_source_count', 0)}",
            f"- Minimum relevant resolved sources: {evidence_check.get('minimum_relevant_resolved_sources', 'not recorded')}",
            f"- Placeholder sources: {len(list(evidence_check.get('placeholder_sources', []) or []))}",
            f"- Off-topic resolved sources: {len(list(evidence_check.get('off_topic_resolved_sources', []) or []))}",
        ]
    )
    evidence_blockers = [str(item) for item in evidence_check.get("readiness_blockers", []) or []]
    if evidence_blockers:
        lines.extend(["", "Evidence blockers:", *[f"- {item}" for item in evidence_blockers]])

    method_blockers = [str(item) for item in methods_check.get("readiness_blockers", []) or []]
    method_blockers.extend(str(item) for item in methods_check.get("non_publication_blast_databases", []) or [])
    if method_blockers:
        lines.extend(["", "Method and execution blockers:", *[f"- {item}" for item in method_blockers]])

    lines.extend(
        [
            "",
            "Execution status:",
            f"- Execution mode: {decision.get('execution_mode', 'not recorded')}",
            f"- Execution branch: {decision.get('branch', 'not recorded')}",
            f"- Pipeline mode: {decision.get('pipeline_mode', 'not recorded')}",
            f"- Executable analysis available: {'yes' if decision.get('executable') else 'no'}",
        ]
    )
    if required_prerequisites or blocking_issues:
        lines.extend(["", "Execution blockers:"])
        lines.extend(f"- {item}" for item in (blocking_issues or required_prerequisites))
    contract_status = str(decision.get("execution_contract_status") or "")
    violated_contracts = [str(item) for item in decision.get("violated_execution_contracts", []) or [] if str(item)]
    if contract_status or violated_contracts:
        lines.extend(
            [
                "",
                "Execution contract:",
                f"- Status: {contract_status or 'not recorded'}",
                f"- Violated contracts: {', '.join(violated_contracts) if violated_contracts else 'not recorded'}",
            ]
        )

    lines.extend(
        [
            "",
            "Next steps:",
            "- Add topic-specific resolved evidence before requesting a preprint-style manuscript.",
            "- Provide real pipeline inputs and a completed remote, institutional, or user-provided backend when computational sequence evidence is required.",
            "- Re-run validation after the evidence and execution blockers are cleared.",
        ]
    )
    return [SectionDraft(section_name="Readiness", content="\n".join(lines).strip() + "\n")]


def _readiness_and_novelty_section(context: WorkflowContext, run_status: str) -> SectionDraft:
    report = context.validation_report
    readiness_tiers = dict((report.readiness_tiers if report else {}) or {})
    state_context = dict(getattr(getattr(context.state_store, "state", None), "context", {}) or {})
    evidence_check = dict(state_context.get("evidence_check", {}) or {})
    evidence_state = dict(getattr(context, "evidence_state", {}) or {})
    database_scope = evidence_state.get("database_scope") or state_context.get("database_scope") or {}
    database_scope_label = _database_scope_label(database_scope if isinstance(database_scope, dict) else {})
    novelty_annotation = _novelty_annotation_for_tiers(
        readiness_tiers,
        evidence_state=evidence_state,
        novelty_check=getattr(context, "novelty_check", None),
    )
    novelty_check_payload = getattr(context, "novelty_check", None)
    novelty_check = novelty_check_payload if isinstance(novelty_check_payload, dict) else {}
    publication_reasons = _string_list(readiness_tiers.get("publication_blocking_reasons"))
    novelty_reasons = _string_list(readiness_tiers.get("novelty_blocking_reasons"))
    novelty_requirements = _string_list(readiness_tiers.get("novelty_requirements_to_establish")) or _string_list(
        novelty_check.get("requirements_to_establish")
    )
    answer_ready = bool(readiness_tiers.get("answer_ready", bool(report.passed if report else False)))
    publication_grade = bool(readiness_tiers.get("publication_grade", False))
    novelty_status = str(readiness_tiers.get("novelty_assessed") or novelty_annotation.get("status") or "not_requested")
    decision = dict(getattr(context, "execution_decision", {}) or {})
    lines = [
        "## Readiness & novelty",
        "",
        "Readiness labels:",
        f"- Answer ready: `{_bool_label(answer_ready)}`",
        f"- Publication grade: `{_bool_label(publication_grade)}`",
        f"- Preprint ready: `{_bool_label(publication_grade)}`",
        f"- Novelty: `{novelty_status}`",
        "",
        "Evidence & scope:",
        f"- Pipeline run status: `{run_status}`",
        f"- Execution mode: `{decision.get('execution_mode', 'not recorded')}`",
        f"- Execution branch: `{decision.get('branch', 'not recorded')}`",
        f"- Database scope: `{database_scope_label}`",
        f"- Search space limited: `{_bool_label(evidence_state.get('search_space_limited'))}`",
        f"- Relevant resolved sources: `{evidence_check.get('relevant_resolved_source_count', 'not recorded')}`",
        f"- Minimum relevant resolved sources: `{evidence_check.get('minimum_relevant_resolved_sources', 'not recorded')}`",
    ]
    if publication_reasons:
        lines.extend(["", "Publication-grade gaps:", *[f"- {item}" for item in publication_reasons]])
    if novelty_reasons:
        lines.extend(["", "Novelty gaps:", *[f"- {item}" for item in novelty_reasons]])
    if novelty_requirements:
        lines.extend(["", "To establish publication-grade novelty:", *[f"- {item}" for item in novelty_requirements]])
    if novelty_annotation:
        lines.extend(
            [
                "",
                "Scoped novelty annotation:",
                f"- Status: `{novelty_annotation.get('status', 'not_recorded')}`",
                f"- Scope: {novelty_annotation.get('scope', 'not recorded')}",
                f"- Note: {novelty_annotation.get('note', 'not recorded')}",
            ]
        )
    return SectionDraft(section_name="Readiness", content="\n".join(lines).strip() + "\n")


def _novelty_annotation_for_tiers(
    readiness_tiers: dict[str, object],
    *,
    evidence_state: dict[str, object] | None = None,
    novelty_check: dict[str, object] | None = None,
) -> dict[str, object]:
    evidence_state = evidence_state or {}
    novelty_check = novelty_check or {}
    status = str(readiness_tiers.get("novelty_assessed") or "not_requested")
    search_space_limited = bool(evidence_state.get("search_space_limited"))
    if status == "not_requested" and search_space_limited:
        status = "candidate_within_scope"
    database_scope = evidence_state.get("database_scope") if isinstance(evidence_state, dict) else {}
    scope = _database_scope_label(database_scope if isinstance(database_scope, dict) else {})
    blockers = _string_list(readiness_tiers.get("novelty_blocking_reasons")) or _string_list(novelty_check.get("readiness_blockers"))
    requirements = _string_list(readiness_tiers.get("novelty_requirements_to_establish")) or _string_list(
        novelty_check.get("requirements_to_establish")
    )
    if status in {"candidate_within_scope", "not_established_publication_grade"} or search_space_limited:
        note = (
            "Any novelty signal is bounded by the recorded search scope; this is not a publication-grade novelty claim. "
            "Establishing novelty requires broader resolved literature/sequence evidence and publication-grade search provenance."
        )
    elif status == "supported":
        note = "Publication-grade novelty support was recorded for the requested novelty assessment."
    elif status == "blocked":
        note = "Novelty cannot be assessed until hard readiness blockers are resolved."
    else:
        note = "Novelty was not requested for this answer."
    return {
        "status": status,
        "scope": scope,
        "note": note,
        "blocking_reasons": blockers,
        "requirements_to_establish": requirements,
    }


def _string_list(value: object) -> list[str]:
    return [str(item) for item in list(value or []) if str(item)]


def _bool_label(value: object) -> str:
    return "true" if bool(value) else "false"


def _execution_contract_status(decision: dict[str, object], issues: list[str], required: list[str]) -> str:
    text = " ".join([*(issues or []), *(required or [])]).lower()
    result_mode = str(decision.get("result_mode") or "").lower()
    if "review_required" in result_mode or "review_required" in text:
        return "review_required"
    return "not_executable"


def _violated_execution_contracts(decision: dict[str, object], issues: list[str], required: list[str]) -> list[str]:
    text = " ".join([*(issues or []), *(required or [])]).lower()
    contracts: list[str] = []
    analysis_subtype = str(decision.get("analysis_subtype") or "")
    if analysis_subtype:
        contracts.append(analysis_subtype)
    if "missing required runtime option" in text or "runtime inputs are incomplete" in text or "missing input" in text:
        contracts.append("complete_input_role_binding")
    if "blocked_missing_public_data" in text or "public dataset" in text or "downloadable file hints" in text:
        contracts.append("public_data_staging")
    if "raw integer count matrix" in text or "tpm" in text or "negative" in text:
        contracts.append("raw_integer_count_matrix")
    if "workflow_review_required" in text:
        contracts.append("trusted_workflow_or_promoted_review")
    if "galaxy api unavailable" in text or "galaxy server" in text:
        contracts.append("galaxy_api_available")
    return list(dict.fromkeys(item for item in contracts if item))


def _update_execution_summary_with_validation(
    output_dir: str | Path,
    *,
    report: PaperValidationReport,
    claim_check: dict[str, object] | None = None,
    evidence_check: dict[str, object],
    methods_check: dict[str, object],
    results_check: dict[str, object],
    novelty_check: dict[str, object] | None = None,
    intent_check: dict[str, object] | None = None,
    required_gates: list[str] | None = None,
) -> None:
    summary_path = Path(output_dir) / "analysis" / "execution_summary.json"
    if not summary_path.is_file():
        return
    try:
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return
    if not isinstance(summary, dict):
        return
    if "execution_result_mode" not in summary:
        summary["execution_result_mode"] = summary.get("result_mode")
    readiness_tiers = dict(report.readiness_tiers or {})
    legacy_blocking_reasons = collect_blocking_reasons(
        report.checks,
        claim_check=claim_check or {},
        evidence_check=evidence_check,
        methods_check=methods_check,
        results_check=results_check,
        novelty_check=novelty_check or {},
        intent_check=intent_check or {},
        required_gates=required_gates,
    )
    blocking_reasons = list(readiness_tiers.get("hard_blocking_reasons", legacy_blocking_reasons if not report.passed else []))
    answer_ready = bool(readiness_tiers.get("answer_ready", report.passed))
    publication_grade = bool(readiness_tiers.get("publication_grade", report.passed))
    summary["answer_ready"] = answer_ready
    summary["publication_grade"] = publication_grade
    summary["novelty_assessed"] = str(readiness_tiers.get("novelty_assessed", "not_requested"))
    summary["pipeline_execution_blocked"] = bool(readiness_tiers.get("pipeline_execution_blocked", False))
    summary["preprint_ready"] = publication_grade
    summary["publication_blocking_checks"] = list(readiness_tiers.get("publication_blocking_checks", []))
    summary["publication_blocking_reasons"] = list(readiness_tiers.get("publication_blocking_reasons", []))
    summary["novelty_blocking_checks"] = list(readiness_tiers.get("novelty_blocking_checks", []))
    summary["novelty_blocking_reasons"] = list(readiness_tiers.get("novelty_blocking_reasons", []))
    summary["novelty_requirements_to_establish"] = list(readiness_tiers.get("novelty_requirements_to_establish", []))
    summary["format_blocking_checks"] = list(readiness_tiers.get("format_blocking_checks", []))
    summary["format_blocking_reasons"] = list(readiness_tiers.get("format_blocking_reasons", []))
    summary["readiness_tiers"] = readiness_tiers
    summary["required_gates"] = list(required_gates or [])
    summary["validation_result_mode"] = "answer_ready" if report.passed else "blocked"
    summary["validation_blocking_reasons"] = blocking_reasons
    if report.passed:
        execution_result_mode = summary.get("execution_result_mode") or summary.get("result_mode")
        summary["result_mode"] = "completed" if execution_result_mode == "validation_blocked" else (execution_result_mode or "completed")
        summary["blocking_issues"] = []
    else:
        summary["result_mode"] = "validation_blocked"
        existing = [str(item) for item in summary.get("blocking_issues", []) or []]
        merged: list[str] = []
        seen: set[str] = set()
        for item in [*existing, *blocking_reasons]:
            if item and item not in seen:
                merged.append(item)
                seen.add(item)
        summary["blocking_issues"] = merged
    summary_path.write_text(json.dumps(to_jsonable(summary), indent=2), encoding="utf-8")


def _evaluate_condition(expression: str, values: dict[str, Any]) -> bool:
    tree = ast.parse(expression, mode="eval")
    return bool(_SafeEvaluator(values).visit(tree.body))


_LOCAL_SIMILARITY_BACKENDS = {"local_blast", "diamond_local", "mmseqs_local"}
_REMOTE_SIMILARITY_BACKENDS = {"ncbi_remote_blast", "ncbi_blast_api"}


def _is_local_similarity_backend(value: object) -> bool:
    backend = str(value or "").strip()
    return backend in _LOCAL_SIMILARITY_BACKENDS or backend.endswith("_local")


def _is_remote_similarity_backend(value: object) -> bool:
    backend = str(value or "").strip()
    return backend in _REMOTE_SIMILARITY_BACKENDS or backend.startswith("ncbi_")


class _SafeEvaluator(ast.NodeVisitor):
    def __init__(self, values: dict[str, Any]) -> None:
        self.values = values

    def visit_Name(self, node: ast.Name) -> Any:
        return self.values.get(node.id)

    def visit_Constant(self, node: ast.Constant) -> Any:
        return node.value

    def visit_Compare(self, node: ast.Compare) -> bool:
        left = self.visit(node.left)
        for operator, comparator in zip(node.ops, node.comparators):
            right = self.visit(comparator)
            if isinstance(operator, ast.Eq):
                result = left == right
            elif isinstance(operator, ast.NotEq):
                result = left != right
            elif isinstance(operator, ast.Lt):
                result = left < right
            elif isinstance(operator, ast.LtE):
                result = left <= right
            elif isinstance(operator, ast.Gt):
                result = left > right
            elif isinstance(operator, ast.GtE):
                result = left >= right
            else:
                raise ValueError("Unsupported comparator in workflow rule.")
            if not result:
                return False
            left = right
        return True

    def visit_BoolOp(self, node: ast.BoolOp) -> bool:
        values = [bool(self.visit(item)) for item in node.values]
        if isinstance(node.op, ast.And):
            return all(values)
        if isinstance(node.op, ast.Or):
            return any(values)
        raise ValueError("Unsupported boolean operator in workflow rule.")

    def visit_UnaryOp(self, node: ast.UnaryOp) -> Any:
        value = self.visit(node.operand)
        if isinstance(node.op, ast.Not):
            return not bool(value)
        raise ValueError("Unsupported unary operator in workflow rule.")

    def generic_visit(self, node: ast.AST) -> Any:
        raise ValueError(f"Unsupported syntax in workflow rule: {node.__class__.__name__}")


def _latest_step_statuses(state: PipelineState) -> dict[str, str]:
    latest: dict[str, str] = {}
    for step in state.steps:
        latest[step.name] = step.status
    return latest
