from __future__ import annotations

import ast
from dataclasses import dataclass, field
from typing import Any
from pathlib import Path
import json

from bioagent.integrations.alignment import AlignmentUnavailableError
from bioagent.integrations.blast import BlastPrerequisiteError
from bioagent.export.repo_packager import package_repo_export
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
    SectionDraft,
    SequenceRecord,
    SourceRecord,
    TablePlan,
    to_jsonable,
)
from bioagent.pipeline.alignment_analysis import summarize_alignment_output
from bioagent.pipeline.domains import DomainPrerequisiteError
from bioagent.pipeline.hit_analysis import analyze_hits
from bioagent.pipeline.input_parser import parse_input
from bioagent.pipeline.preprocessing import preprocess_sequence
from bioagent.pipeline.reporting import write_report
from bioagent.pipeline.state import StateStore
from bioagent.research import (
    build_citations,
    build_claims_matrix,
    build_database_evidence_bundle,
    build_database_sources,
    build_literature_sources,
    build_research_plan,
    decide_pipeline_need,
    rank_sources,
    summarize_sources,
    write_citation_outputs,
    write_claim_outputs,
    write_source_outputs,
)
from bioagent.research.evidence_graph import write_evidence_artifacts
from bioagent.research.execution import build_capability_status, decide_execution_mode, write_execution_artifacts
from bioagent.research.validators import (
    build_finish_validation_report,
    validate_citations,
    validate_claims,
    validate_limitations,
    validate_methods,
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
    alignment: AlignmentSummary | None = None
    analysis_mode: str = "strict"
    workflow_iterations: int = 1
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
    runtime_options: dict[str, object] = field(default_factory=dict)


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
    ) -> dict[str, object]:
        context = self._build_context(
            raw_input,
            resume_state_path=resume_state_path,
            resume_allow_input_mismatch=resume_allow_input_mismatch,
        )
        context.report_formats = report_formats
        context.runtime_options = dict(runtime_options or {})
        if context.runtime_options:
            context.state_store.set_context("runtime_options", context.runtime_options)
        context.capability_status = build_capability_status(self.pipeline.settings)
        context.state_store.set_context("capability_status", context.capability_status)

        while context.pending_steps:
            step_name = context.pending_steps.pop(0)
            if step_name == "function_refinement" and context.alignment is None:
                continue
            self._execute_step(context, step_name)
            self._apply_rules(context, f"after:{step_name}")

        context.state_store.set_context("workflow_iterations", context.workflow_iterations)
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
                pending_steps=list(self.workflow.execution.steps),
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
        context.decisions = list(restored.get("agent_decisions", []) or [])
        context.analysis_mode = str(restored.get("analysis", {}).get("mode", restored.get("analysis_mode", "strict"))) if isinstance(restored.get("analysis"), dict) else str(restored.get("analysis_mode", "strict"))
        context.workflow_iterations = int(restored.get("workflow_iterations", 1) or 1)
        context.step_attempts = {}

        context.state_store.set_context("agent_runtime", self.agent_name)
        context.state_store.set_context("workflow_name", self.workflow.name)

        completed_by_name = _latest_step_statuses(loaded_state)
        for step_name in list(self.workflow.execution.steps):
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
            context.state_store.fail_step(step_name, f"{step_name}: {exc}")
            context.state_store.append_event("validation_failed", {"step": step_name, "error": str(exc)})
            context.state_store.persist()
            if self._handle_optional_step_failure(context, step_name, exc):
                return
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
            if "alignment_followup" not in context.pending_steps:
                insertion_index = context.pending_steps.index("reporting") if "reporting" in context.pending_steps else len(context.pending_steps)
                context.pending_steps[insertion_index:insertion_index] = ["alignment_followup", "function_refinement"]
                context.workflow_iterations += 1
                context.decisions.append(
                    {
                        "step": "function_inference",
                        "decision": "run_alignment_followup",
                        "reason": "Workflow rule requested alignment follow-up before final reporting.",
                    }
                )
            return

        raise ValueError(f"Unsupported workflow action '{rule.action}'.")

    def _step_parse_input(self, context: WorkflowContext) -> dict[str, object]:
        context.parsed = parse_input(context.raw_input)
        return {"kind": context.parsed.kind.value, "sequence_type": context.parsed.sequence_type.value}

    def _step_resolve_sequence(self, context: WorkflowContext) -> dict[str, object]:
        context.record = self.pipeline.retrieval.resolve(
            context.parsed,
            strategy=context.workflow.retrieval.strategy,
            sources=context.workflow.retrieval.sources,
        )
        context.state_store.set_context("sequence_record", context.record)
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
        self.pipeline.ensure_homology_plan_ready(plan)
        context.homology = self.pipeline.homology.search_plan(plan, context.workflow.homology.relaxed_filters)
        context.state_store.set_context("homology", context.homology)
        return {
            "plan": [item["program"] for item in context.homology["plan"]],
            "filtered_hits": len(context.homology["hits"]),
            "relaxed_hits": len(context.homology.get("relaxed_hits", [])),
            "errors": context.homology["errors"],
        }

    def _step_hit_analysis(self, context: WorkflowContext) -> dict[str, object]:
        homology_hits = list((context.homology or {}).get("hits", []))
        relaxed_hits = list((context.homology or {}).get("relaxed_hits", []))
        selected_hits = relaxed_hits if context.analysis_mode == "relaxed" and relaxed_hits else homology_hits
        context.analysis = analyze_hits(selected_hits)
        context.analysis["mode"] = context.analysis_mode
        context.state_store.set_context("analysis", context.analysis)
        return {
            "top_hits": len(context.analysis["ranked_hits"]),
            "terms": context.analysis["consensus_terms"][:5],
            "mode": context.analysis_mode,
        }

    def _step_domain_annotation(self, context: WorkflowContext) -> dict[str, object]:
        domain_record = self.pipeline._domain_target_record(context.record, context.preprocessing)
        context.domains = self.pipeline.domains.annotate(domain_record, context.analysis["ranked_hits"])
        context.state_store.set_context("domains", context.domains)
        return {"domains": [domain.name for domain in context.domains]}

    def _step_function_inference(self, context: WorkflowContext) -> dict[str, object]:
        context.inference = self.pipeline.inference.infer(
            context.record,
            context.analysis["ranked_hits"],
            context.domains,
            context.analysis["consensus_terms"],
        )
        context.state_store.set_context("inference", context.inference)
        return {"confidence": context.inference.confidence, "source": context.inference.source}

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
            alignment_summary=context.alignment,
        )
        context.state_store.set_context("inference", context.inference)
        return {"confidence": context.inference.confidence, "source": context.inference.source}

    def _step_reporting(self, context: WorkflowContext) -> dict[str, object]:
        context.state_store.set_context("workflow_iterations", context.workflow_iterations)
        context.state_store.set_context("agent_decisions", context.decisions)
        paths = write_report(
            context.state_store.state,
            context.record,
            context.preprocessing,
            context.homology,
            context.analysis,
            context.domains,
            context.inference,
            context.alignment,
            formats=context.report_formats,
        )
        context.state_store.state.report_path = paths["markdown"]
        context.state_store.set_context("report_paths", paths)
        return paths

    def _step_understand_request(self, context: WorkflowContext) -> dict[str, object]:
        memory_snapshot = {
            "topic": context.raw_input,
            "workflow_name": context.workflow.name,
            "policy": context.workflow.policy,
        }
        memory_path = Path(context.state_store.state.output_dir) / "memory_snapshot.json"
        memory_path.write_text(json.dumps(memory_snapshot, indent=2), encoding="utf-8")
        context.state_store.set_context("memory_snapshot", str(memory_path))
        return {"memory_snapshot": str(memory_path), "event_name": "research_request_understood"}

    def _step_build_research_plan(self, context: WorkflowContext) -> dict[str, object]:
        policy = context.workflow.policy
        runtime_options = context.runtime_options or {}
        context.research_plan = build_research_plan(
            context.raw_input,
            target_length=str(runtime_options.get("target_length", policy.get("target_length", "standard"))),
            style_name=str(runtime_options.get("style_name", policy.get("style_name", "final_research_paper"))),
            online_first=bool(runtime_options.get("online_first", policy.get("online_first", True))),
            allow_code_generation=bool(runtime_options.get("allow_code_generation", policy.get("generate_new_code_by_default", False))),
        )
        context.execution_decision = decide_execution_mode(context.raw_input, context.research_plan, self.pipeline.settings)
        context.state_store.set_context("research_plan", context.research_plan)
        context.state_store.set_context("execution_decision", context.execution_decision)
        return {
            "paper_type": context.research_plan.paper_type,
            "target_length": context.research_plan.target_length,
            "execution_mode": context.execution_decision.get("execution_mode"),
            "event_name": "research_plan_created",
        }

    def _step_online_literature_search(self, context: WorkflowContext) -> dict[str, object]:
        context.sources.extend(build_literature_sources(context.raw_input))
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
        context.sources = rank_sources(context.sources)
        context.state_store.set_context("sources", context.sources)
        return {"ranked_sources": len(context.sources), "event_name": "source_ranked"}

    def _step_evidence_extraction(self, context: WorkflowContext) -> dict[str, object]:
        context.source_summaries = summarize_sources(context.raw_input, context.sources)
        output_paths = write_source_outputs(
            context.state_store.state.output_dir,
            context.sources,
            context.source_summaries,
            raw_results=context.database_raw_results or None,
            route_plan=context.database_route_plan or None,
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
        )
        context.citations = build_citations(context.sources, context.claims)
        claim_paths = write_claim_outputs(context.state_store.state.output_dir, context.claims)
        citation_paths = write_citation_outputs(context.state_store.state.output_dir, context.citations)
        evidence_paths = write_evidence_artifacts(
            context.state_store.state.output_dir,
            context.claims,
            context.sources,
            sections=[section.section_name for section in context.section_drafts] if context.section_drafts else None,
        )
        context.state_store.set_context("claims", context.claims)
        context.state_store.set_context("citations", context.citations)
        context.state_store.set_context("claim_output_paths", {**claim_paths, **citation_paths, **evidence_paths})
        return {"claim_count": len(context.claims), "event_name": "claim_extracted"}

    def _step_decide_if_pipeline_needed(self, context: WorkflowContext) -> dict[str, object]:
        if context.execution_decision is None:
            context.execution_decision = decide_execution_mode(
                context.raw_input,
                context.research_plan or build_research_plan(context.raw_input),
                self.pipeline.settings,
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
            "event_name": "pipeline_needed" if context.execution_decision.get("needs_pipeline") else "pipeline_skipped",
        }

    def _step_run_existing_pipeline_if_needed(self, context: WorkflowContext) -> dict[str, object]:
        if not context.execution_decision or not context.execution_decision.get("needs_pipeline"):
            analysis_dir = Path(context.state_store.ensure_subdir("analysis"))
            skipped_path = analysis_dir / "pipeline_state.json"
            skipped_path.write_text(json.dumps({"skipped": True, "reason": context.execution_decision or {}}, indent=2), encoding="utf-8")
            return {"skipped": True, "event_name": "pipeline_skipped"}
        if context.execution_decision.get("execution_mode") == "blocked":
            raise RuntimeError("; ".join(context.execution_decision.get("blocking_issues", [])) or "pipeline blocked by missing prerequisites")
        analysis_dir = Path(context.state_store.ensure_subdir("analysis"))
        if context.execution_decision.get("route") == "galaxy_pipeline":
            handle = self.pipeline.submit_galaxy_job(
                "blastp",
                {"query": context.raw_input},
                str(analysis_dir / "galaxy"),
                history_name=f"godsgate-{context.state_store.state.run_id}",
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
        parsed = parse_input(context.raw_input)
        record = self.pipeline.retrieval.resolve(parsed, strategy=context.workflow.retrieval.strategy, sources=context.workflow.retrieval.sources)
        preprocessing = preprocess_sequence(record)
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
            "record": to_jsonable(record),
            "preprocessing": preprocessing,
            "top_hits": to_jsonable(hits[:5]),
            "domains": to_jsonable(domains),
            "errors": errors,
        }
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
        return {
            "figure_count": len(context.generated_figures),
            "table_count": len(context.generated_tables),
            "event_name": "figure_created",
        }

    def _step_draft_sections(self, context: WorkflowContext) -> dict[str, object]:
        if context.research_plan is None:
            context.research_plan = build_research_plan(context.raw_input)
        context.manuscript_plan = build_manuscript_plan(context.research_plan, context.claims, context.sources)
        context.section_drafts = draft_sections(
            context.research_plan,
            context.manuscript_plan,
            context.claims,
            context.sources,
            context.pipeline_decision or {},
            figure_paths=context.generated_figures + context.generated_tables,
        )
        evidence_paths = write_evidence_artifacts(
            context.state_store.state.output_dir,
            context.claims,
            context.sources,
            sections=[section.section_name for section in context.section_drafts],
        )
        context.state_store.set_context("manuscript_plan", context.manuscript_plan)
        context.state_store.set_context("section_drafts", context.section_drafts)
        context.state_store.set_context("claim_output_paths", {**context.state_store.state.context.get("claim_output_paths", {}), **evidence_paths})
        return {"section_count": len(context.section_drafts), "event_name": "section_drafted"}

    def _step_style_rewrite(self, context: WorkflowContext) -> dict[str, object]:
        reference = context.runtime_options.get("style_reference", self.workflow.policy.get("style_reference", "pipeline_example/final_research_paper.txt"))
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
        context.citation_check = validate_citations(context.citations, context.claims)
        context.state_store.set_context("citation_check", context.citation_check)
        return {"citations_present": bool(context.citation_check.get("passed")), "event_name": "citation_validation_completed"}

    def _step_claim_validation(self, context: WorkflowContext) -> dict[str, object]:
        context.claim_check = validate_claims(context.claims, context.sources)
        methods_check = validate_methods(context.sources, context.database_raw_results)
        results_check = validate_results(context.section_drafts, context.generated_figures, context.generated_tables)
        limitations_check = validate_limitations(context.section_drafts)
        reproducibility_check = validate_reproducibility(context.state_store.state.output_dir)
        style_check = validate_style(context.style_report or {})
        context.validation_report = build_finish_validation_report(
            claim_check=context.claim_check,
            citation_check=context.citation_check or {},
            methods_check=methods_check,
            results_check=results_check,
            limitations_check=limitations_check,
            reproducibility_check=reproducibility_check,
            style_check=style_check,
            converter_error=None,
            converter_required=self._converter_required(context),
        )
        validation_paths = write_validation_outputs(context.state_store.state.output_dir, context.validation_report)
        extended_paths = write_extended_validation_outputs(
            context.state_store.state.output_dir,
            context.validation_report,
            claim_check=context.claim_check,
            citation_check=context.citation_check or {},
            reproducibility_check=reproducibility_check,
        )
        context.state_store.set_context("claim_check", context.claim_check)
        context.state_store.set_context("validation_paths", {**validation_paths, **extended_paths})
        context.paper_outputs["submission_ready"] = bool(context.validation_report.passed)
        context.paper_outputs["execution_mode"] = str((context.execution_decision or {}).get("execution_mode", "literature_only"))
        context.state_store.set_context("paper_outputs", context.paper_outputs)
        return {
            "unsupported_claims": len(context.claim_check.get("unsupported_claims", [])),
            "event_name": "validation_passed" if context.claim_check.get("passed") else "validation_failed",
        }

    def _step_compile_final_paper(self, context: WorkflowContext) -> dict[str, object]:
        references_bib = str(Path(context.state_store.state.output_dir) / "manuscript" / "references.bib")
        outputs = compile_manuscript(
            context.state_store.state.output_dir,
            (context.manuscript_plan.title if context.manuscript_plan else context.raw_input),
            context.section_drafts,
            references_bib_path=references_bib if Path(references_bib).exists() else None,
        )
        if context.validation_report is not None:
            methods_check = validate_methods(context.sources, context.database_raw_results)
            results_check = validate_results(context.section_drafts, context.generated_figures, context.generated_tables)
            limitations_check = validate_limitations(context.section_drafts)
            reproducibility_check = validate_reproducibility(context.state_store.state.output_dir)
            style_check = validate_style(context.style_report or {})
            context.validation_report = build_finish_validation_report(
                claim_check=context.claim_check or {},
                citation_check=context.citation_check or {},
                methods_check=methods_check,
                results_check=results_check,
                limitations_check=limitations_check,
                reproducibility_check=reproducibility_check,
                style_check=style_check,
                converter_error=outputs.get("converter_error"),
                converter_required=self._converter_required(context),
            )
            write_validation_outputs(context.state_store.state.output_dir, context.validation_report)
            write_extended_validation_outputs(
                context.state_store.state.output_dir,
                context.validation_report,
                claim_check=context.claim_check or {},
                citation_check=context.citation_check or {},
                reproducibility_check=reproducibility_check,
            )
        context.paper_outputs.update(outputs)
        context.paper_outputs["submission_ready"] = bool(context.validation_report.passed) if context.validation_report else False
        context.paper_outputs["execution_mode"] = str((context.execution_decision or {}).get("execution_mode", "literature_only"))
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
        )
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
                    "database": context.workflow.homology.databases.get(program, self._default_database(program)),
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

    def _rule_context(self, context: WorkflowContext) -> dict[str, Any]:
        strict_hit_count = len((context.homology or {}).get("hits", []))
        relaxed_hit_count = len((context.homology or {}).get("relaxed_hits", []))
        confidence = context.inference.confidence if context.inference else 0.0
        return {
            "strict_hit_count": strict_hit_count,
            "relaxed_hit_count": relaxed_hit_count,
            "confidence": confidence,
            "analysis_mode": context.analysis_mode,
            "workflow_iterations": context.workflow_iterations,
        }

    def _handle_optional_step_failure(self, context: WorkflowContext, step_name: str, exc: Exception) -> bool:
        if isinstance(exc, (BlastPrerequisiteError, DomainPrerequisiteError)):
            return False
        if step_name == "homology_search":
            context.homology = {"plan": [], "hits_by_program": {}, "raw_hits": [], "hits": [], "relaxed_hits": [], "errors": {"homology_search": str(exc)}}
            context.state_store.set_context("homology", context.homology)
            return True
        if step_name == "domain_annotation":
            context.domains = []
            context.state_store.set_context("domains", context.domains)
            return True
        if step_name == "alignment_followup":
            context.alignment = None
            context.decisions.append(
                {
                    "step": "alignment_followup",
                    "decision": "skip_alignment_followup",
                    "reason": str(exc),
                }
            )
            return True
        return False


def _evaluate_condition(expression: str, values: dict[str, Any]) -> bool:
    tree = ast.parse(expression, mode="eval")
    return bool(_SafeEvaluator(values).visit(tree.body))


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
