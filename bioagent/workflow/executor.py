from __future__ import annotations

import ast
from dataclasses import dataclass, field
from typing import Any
from pathlib import Path

from bioagent.integrations.alignment import AlignmentUnavailableError
from bioagent.models import AlignmentSummary, BlastHit, DomainAnnotation, FunctionHypothesis, PipelineState, SequenceRecord
from bioagent.pipeline.alignment_analysis import summarize_alignment_output
from bioagent.pipeline.hit_analysis import analyze_hits
from bioagent.pipeline.input_parser import parse_input
from bioagent.pipeline.preprocessing import preprocess_sequence
from bioagent.pipeline.reporting import write_report
from bioagent.pipeline.state import StateStore
from bioagent.workflow.schema import WorkflowConfig, WorkflowRule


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
    ) -> dict[str, object]:
        context = self._build_context(
            raw_input,
            resume_state_path=resume_state_path,
            resume_allow_input_mismatch=resume_allow_input_mismatch,
        )
        context.report_formats = report_formats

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
        try:
            attempts, details = self._call_with_retries(step_name, handler, context)
            details["attempts"] = attempts
            context.step_attempts[step_name] = attempts
            context.state_store.finish_step(step_name, details)
            context.state_store.persist()
        except Exception as exc:
            context.state_store.fail_step(step_name, f"{step_name}: {exc}")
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
