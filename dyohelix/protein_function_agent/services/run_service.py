from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import threading
from typing import Any, Protocol

from protein_function_agent.agent.planner import RuleBasedPlanner
from protein_function_agent.models.schemas import (
    ClosestKnownMatch,
    FinalReport,
    FailureCategory,
    ResolvedEntity,
    RunOptions,
    SampleSummary,
    ToolCall,
    TraceEvent,
    new_uuid,
    now_utc,
)
from protein_function_agent.services.evidence_service import EvidenceStore
from protein_function_agent.services.hypothesis_service import HypothesisService, determine_closest_match
from protein_function_agent.services.identification_service import IdentificationService
from protein_function_agent.services.sequence_artifact_service import TemporarySequenceArtifactService
from protein_function_agent.services.scoring_service import ScoringService
from protein_function_agent.tools.registry import ToolRouter
from protein_function_agent.utils.input_parser import InputValidationError
from protein_function_agent.utils.normalization import normalize_user_input


class RunRepository(Protocol):
    def create(self, run_id: str, status: str = "queued") -> None: ...

    def update_status(self, run_id: str, status: str, error: str | None = None) -> None: ...

    def store_report(self, report: FinalReport) -> None: ...

    def get(self, run_id: str) -> dict[str, Any] | None: ...

    def list(self, limit: int = 25) -> list[dict[str, Any]]: ...

    def delete(self, run_id: str) -> bool: ...

    def create_batch(
        self,
        *,
        batch_id: str,
        submitted_inputs: list[dict[str, Any]],
        run_ids: list[str],
        options: dict[str, Any],
        status: str = "queued",
    ) -> None: ...

    def update_batch_status(self, batch_id: str, status: str, error: str | None = None) -> None: ...

    def get_batch(self, batch_id: str) -> dict[str, Any] | None: ...


class ProteinFunctionAgent:
    def __init__(
        self,
        *,
        router: ToolRouter,
        planner: RuleBasedPlanner | None = None,
        hypothesis_service: HypothesisService | None = None,
        scoring_service: ScoringService | None = None,
    ) -> None:
        self.router = router
        self.planner = planner or RuleBasedPlanner()
        self.identification_service = IdentificationService(router)
        self.hypothesis_service = hypothesis_service or HypothesisService()
        self.scoring_service = scoring_service or ScoringService()

    def analyze(
        self,
        *,
        raw_input: str,
        organism_hint: str | None = None,
        options: RunOptions | None = None,
        run_id: str | None = None,
    ) -> FinalReport:
        options = options or RunOptions()
        run_id = run_id or new_uuid()
        report: FinalReport | None = None
        trace: list[TraceEvent] = [
            TraceEvent(
                timestamp=now_utc(),
                state="RECEIVED",
                event="run_started",
                summary="Input received for protein-function inference.",
            )
        ]
        evidence_store = EvidenceStore()
        artifact_service: TemporarySequenceArtifactService | None = None
        try:
            normalized = normalize_user_input(raw_input, organism_hint=organism_hint)
            artifact_service = TemporarySequenceArtifactService(normalized)
            trace.append(
                TraceEvent(
                    timestamp=now_utc(),
                    state="NORMALIZED",
                    event="input_normalized",
                    summary=(
                        f"Input classified as {normalized.input_mode}; candidate sequence type "
                        f"{normalized.candidate_sequence_type}."
                    ),
                )
            )
            if not options.online and normalized.input_mode == "identifier":
                resolved = ResolvedEntity(
                    type="unknown",
                    primary_id=normalized.normalized_value,
                    organism=organism_hint,
                    symbol=None,
                    sequence_type="unknown",
                    coding_status="uncertain",
                    protein_sequence=None,
                    nucleotide_sequence=None,
                    is_partial=True,
                    resolution_confidence=0.0,
                    name=None,
                    source="input",
                )
                trace.append(
                    TraceEvent(
                        timestamp=now_utc(),
                        state="IDENTIFIED",
                        event="identifier_resolution_skipped",
                        summary="Identifier resolution was skipped because online evidence gathering is disabled.",
                    )
                )
            else:
                resolved = self.identification_service.identify(normalized, evidence_store, trace)
            trace.append(
                TraceEvent(
                    timestamp=now_utc(),
                    state="IDENTIFIED",
                    event="sample_identified",
                    summary=(
                        f"Resolved type {resolved.type}; sequence type {resolved.sequence_type}; "
                        f"coding status {resolved.coding_status}."
                    ),
                )
            )
            if not options.online:
                trace.append(
                    TraceEvent(
                        timestamp=now_utc(),
                        state="INITIAL_EVIDENCE_READY",
                        event="online_disabled",
                        summary="Online evidence gathering was disabled by run options.",
                    )
                )
            hypotheses = []
            executed_tools: set[str] = set()
            for iteration in range(options.max_iterations):
                closest_match = determine_closest_match(resolved_entity=resolved, evidence=evidence_store.all())
                hypotheses = self.hypothesis_service.generate(
                    resolved_entity=resolved,
                    evidence=evidence_store.all(),
                    closest_match=closest_match,
                )
                hypotheses = self.scoring_service.score(
                    hypotheses,
                    evidence=evidence_store.all(),
                    resolved_entity=resolved,
                    threshold=options.confidence_threshold,
                    kind_thresholds=options.kind_thresholds(),
                )
                best = hypotheses[0] if hypotheses else None
                confidence_by_kind = _confidence_by_kind(hypotheses)
                trace.append(
                    TraceEvent(
                        timestamp=now_utc(),
                        state="HYPOTHESES_GENERATED",
                        event="hypotheses_scored",
                        summary=(
                            f"Iteration {iteration + 1}: "
                            f"{len(hypotheses)} hypotheses; best confidence "
                            f"{best.confidence:.2f}; best mechanistic confidence "
                            f"{confidence_by_kind['mechanistic_function']:.2f}"
                            if best
                            else f"Iteration {iteration + 1}: no hypotheses generated."
                        ),
                    )
                )
                if _is_confident_result(hypotheses, options):
                    break
                if not options.online:
                    break
                actions = self.planner.plan(
                    resolved_entity=resolved,
                    evidence=evidence_store.all(),
                    hypotheses=hypotheses,
                    options=options,
                    iteration=iteration,
                    executed_tools=executed_tools,
                )
                if not actions:
                    trace.append(
                        TraceEvent(
                            timestamp=now_utc(),
                            state="ITERATING",
                            event="no_next_action",
                            summary="Planner found no useful next evidence-gathering action.",
                        )
                    )
                    break
                for action in actions:
                    executed_tools.add(action.name)
                    action_arguments = dict(action.arguments)
                    if artifact_service is not None:
                        action_arguments, created_artifact = artifact_service.resolve_action_arguments(action.arguments)
                        if created_artifact:
                            trace.append(
                                TraceEvent(
                                    timestamp=now_utc(),
                                    state="ITERATING",
                                    event="temporary_sequence_artifact_created",
                                    tool_name=action.name,
                                    summary="Created a temporary normalized-sequence artifact for a file-based tool step.",
                                    parameters={"artifact": "normalized_sequence_file"},
                                )
                            )
                    result = self.router.call(action.name, action_arguments)
                    added_evidence = evidence_store.ingest_tool_result(action, result)
                    if action.name == "run_homology_search" and added_evidence and not result.ok:
                        trace.append(
                            TraceEvent(
                                timestamp=now_utc(),
                                state="ITERATING",
                                event="partial_evidence_consumed",
                                tool_name=action.name,
                                parameters={"evidence_count": len(added_evidence)},
                                summary="Consumed usable partial homology evidence from an incomplete search result.",
                                error=result.error,
                            )
                        )
                    trace.extend(_tool_trace_events(action, result))
                    trace.append(
                        TraceEvent(
                            timestamp=now_utc(),
                            state="ITERATING",
                            event="tool_called",
                            tool_name=action.name,
                            parameters=_trace_parameters(action),
                            summary=f"{action.name} {'succeeded' if result.ok else 'failed'}: {action.reason}",
                            error=result.error,
                        )
                    )
                    if (
                        action.name == "run_homology_search"
                        and "run_domain_search" not in executed_tools
                        and resolved.protein_sequence
                        and _homology_needs_domain_fallback(result, resolved)
                    ):
                        fallback_action = ToolCall(
                            name="run_domain_search",
                            arguments={"protein_sequence": resolved.protein_sequence},
                            reason=(
                                "Domain/profile fallback is required because homology search timed out, "
                                "failed, or returned weak fragment evidence."
                            ),
                        )
                        executed_tools.add(fallback_action.name)
                        trace.append(
                            TraceEvent(
                                timestamp=now_utc(),
                                state="ITERATING",
                                event="search_fallback_started",
                                tool_name=fallback_action.name,
                                parameters={
                                    "fallback_type": "domain_search",
                                    "trigger": _fallback_trigger(result, resolved),
                                },
                                summary="Started deterministic domain/profile fallback after homology evidence was weak or unavailable.",
                            )
                        )
                        fallback_result = self.router.call(fallback_action.name, fallback_action.arguments)
                        evidence_store.ingest_tool_result(fallback_action, fallback_result)
                        trace.extend(_tool_trace_events(fallback_action, fallback_result))
                        trace.append(
                            TraceEvent(
                                timestamp=now_utc(),
                                state="ITERATING",
                                event="search_fallback_completed" if fallback_result.ok else "search_fallback_failed",
                                tool_name=fallback_action.name,
                                parameters={
                                    "fallback_type": "domain_search",
                                    "domain_count": len(fallback_result.content.get("domains", []))
                                    if isinstance(fallback_result.content, dict)
                                    else 0,
                                },
                                summary=(
                                    "Domain/profile fallback completed."
                                    if fallback_result.ok
                                    else "Domain/profile fallback failed or returned no usable domains."
                                ),
                                error=fallback_result.error,
                            )
                        )
            closest_match = determine_closest_match(resolved_entity=resolved, evidence=evidence_store.all())
            hypotheses = self.hypothesis_service.generate(
                resolved_entity=resolved,
                evidence=evidence_store.all(),
                closest_match=closest_match,
            )
            hypotheses = self.scoring_service.score(
                hypotheses,
                evidence=evidence_store.all(),
                resolved_entity=resolved,
                threshold=options.confidence_threshold,
                kind_thresholds=options.kind_thresholds(),
            )
            confidence_by_kind = _confidence_by_kind(hypotheses)
            if _needs_near_success_rescue(
                evidence=evidence_store.all(),
                trace=trace,
                resolved=resolved,
                confidence_by_kind=confidence_by_kind,
                options=options,
            ):
                trace.append(
                    TraceEvent(
                        timestamp=now_utc(),
                        state="ITERATING",
                        event="near_success_detected",
                        parameters={
                            "family_confidence": confidence_by_kind.get("family", 0.0),
                            "mechanistic_confidence": confidence_by_kind.get("mechanistic_function", 0.0),
                            "search_evidence_state": _search_evidence_state(trace, evidence_store.all()),
                        },
                        summary="Timeout occurred with promising evidence; starting a bounded rescue phase before finalization.",
                    )
                )
                _run_near_success_rescue(
                    router=self.router,
                    evidence_store=evidence_store,
                    trace=trace,
                    resolved=resolved,
                    executed_tools=executed_tools,
                )
                closest_match = determine_closest_match(resolved_entity=resolved, evidence=evidence_store.all())
                hypotheses = self.hypothesis_service.generate(
                    resolved_entity=resolved,
                    evidence=evidence_store.all(),
                    closest_match=closest_match,
                )
                hypotheses = self.scoring_service.score(
                    hypotheses,
                    evidence=evidence_store.all(),
                    resolved_entity=resolved,
                    threshold=options.confidence_threshold,
                    kind_thresholds=options.kind_thresholds(),
                )
            best = hypotheses[0] if hypotheses else None
            best_mechanistic = _best_hypothesis_for_kind(hypotheses, "mechanistic_function")
            confidence_by_kind = _confidence_by_kind(hypotheses)
            best_by_kind = _best_hypothesis_by_kind(hypotheses)
            status = "confident_result" if _is_confident_result(hypotheses, options) else "abstained"
            failure_category = None if status == "confident_result" else _failure_category(
                evidence=evidence_store.all(),
                trace=trace,
                resolved=resolved,
                confidence_by_kind=confidence_by_kind,
                hypotheses=hypotheses,
            )
            outcome_explanation = _outcome_explanation(
                status=status,
                failure_category=failure_category,
                resolved=resolved,
                confidence_by_kind=confidence_by_kind,
                hypotheses=hypotheses,
            )
            if status == "abstained":
                for hypothesis in hypotheses:
                    hypothesis.status = "abstained"
            sample_summary = SampleSummary(
                input_mode=normalized.input_mode,
                resolved_type=resolved.type,
                organism=resolved.organism,
                coding_status=resolved.coding_status,
                is_partial=resolved.is_partial,
                sequence_type=resolved.sequence_type,
                primary_id=resolved.primary_id,
                name=resolved.name,
            )
            report = FinalReport(
                run_id=run_id,
                status=status,  # type: ignore[arg-type]
                sample_summary=sample_summary,
                closest_known_match=closest_match,
                hypotheses=hypotheses,
                best_hypothesis_id=best_mechanistic.hypothesis_id if best_mechanistic and status == "confident_result" else None,
                best_hypothesis_by_kind=best_by_kind,
                confidence_by_kind=confidence_by_kind,
                acceptance_reason=_acceptance_reason(best_mechanistic, options) if status == "confident_result" else None,
                abstention_reason=(
                    None
                    if status == "confident_result"
                    else _abstention_reason_with_category(
                        best=best,
                        options=options,
                        confidence_by_kind=confidence_by_kind,
                        failure_category=failure_category,
                    )
                ),
                failure_category=failure_category,
                outcome_explanation=outcome_explanation,
                limitations=_limitations(resolved, evidence_store.all(), trace, options),
                next_recommended_evidence=_next_recommended_evidence(evidence_store.all(), resolved),
                trace=trace,
                search_summary=_search_summary(trace, evidence_store.all()),
                fallback_used=_fallback_used(trace),
                search_provider_sequence=_search_provider_sequence(trace),
                search_evidence_state=_search_evidence_state(trace, evidence_store.all()),
            )
            report.trace.append(
                TraceEvent(
                    timestamp=now_utc(),
                    state="CONFIDENT_RESULT" if status == "confident_result" else "ABSTAINED",
                    event="run_finished",
                    summary=f"Run finished with status {status}.",
                )
            )
        except InputValidationError as exc:
            trace.append(
                TraceEvent(
                    timestamp=now_utc(),
                    state="FAILED",
                    event="input_validation_failed",
                    summary="Input validation failed before evidence gathering.",
                    error=exc.message,
                )
            )
            sample_summary = SampleSummary(
                input_mode="sequence",
                resolved_type="unknown",
                organism=organism_hint,
                coding_status="uncertain",
                is_partial=True,
                sequence_type="unknown",
            )
            report = FinalReport(
                run_id=run_id,
                status="failed",
                sample_summary=sample_summary,
                closest_known_match=ClosestKnownMatch(name=None, id=None, summary="No match available."),
                hypotheses=[],
                best_hypothesis_id=None,
                best_hypothesis_by_kind={
                    "family": None,
                    "mechanistic_function": None,
                    "organism_role": None,
                },
                confidence_by_kind={
                    "family": 0.0,
                    "mechanistic_function": 0.0,
                    "organism_role": 0.0,
                },
                acceptance_reason=None,
                abstention_reason=None,
                failure_category="input_validation",
                outcome_explanation=exc.message,
                limitations=[exc.message, *exc.warnings],
                next_recommended_evidence=["Provide a complete DNA, RNA, protein sequence, FASTA record, or accession identifier."],
                trace=trace,
            )
        except Exception as exc:
            trace.append(
                TraceEvent(
                    timestamp=now_utc(),
                    state="FAILED",
                    event="run_failed",
                    summary="Run failed before a report could be produced.",
                    error=str(exc),
                )
            )
            sample_summary = SampleSummary(
                input_mode="identifier",
                resolved_type="unknown",
                organism=organism_hint,
                coding_status="uncertain",
                is_partial=True,
                sequence_type="unknown",
            )
            report = FinalReport(
                run_id=run_id,
                status="failed",
                sample_summary=sample_summary,
                closest_known_match=ClosestKnownMatch(name=None, id=None, summary="No match available."),
                hypotheses=[],
                best_hypothesis_id=None,
                best_hypothesis_by_kind={
                    "family": None,
                    "mechanistic_function": None,
                    "organism_role": None,
                },
                confidence_by_kind={
                    "family": 0.0,
                    "mechanistic_function": 0.0,
                    "organism_role": 0.0,
                },
                acceptance_reason=None,
                abstention_reason=None,
                failure_category="infrastructure_failure",
                outcome_explanation="The run failed before evidence could be gathered and scored.",
                limitations=[str(exc)],
                next_recommended_evidence=[],
                trace=trace,
            )
        finally:
            if artifact_service is not None:
                removed = artifact_service.cleanup()
                if removed:
                    trace.append(
                        TraceEvent(
                            timestamp=now_utc(),
                            state="ITERATING",
                            event="temporary_sequence_artifact_cleaned",
                            summary="Cleaned up temporary normalized-sequence artifact(s).",
                            parameters={"artifact_count": len(removed)},
                        )
                    )
        assert report is not None
        return report


class RunLifecycleService:
    def __init__(self, *, agent: ProteinFunctionAgent, repository: RunRepository) -> None:
        self.agent = agent
        self.repository = repository

    def submit(
        self,
        *,
        raw_input: str,
        organism_hint: str | None = None,
        options: RunOptions | None = None,
    ) -> str:
        run_id = new_uuid()
        self.repository.create(run_id, "queued")
        thread = threading.Thread(
            target=self._run_background,
            args=(run_id, raw_input, organism_hint, options or RunOptions()),
            daemon=True,
        )
        thread.start()
        return run_id

    def _run_background(
        self,
        run_id: str,
        raw_input: str,
        organism_hint: str | None,
        options: RunOptions,
    ) -> None:
        self.repository.update_status(run_id, "running")
        report = self.agent.analyze(
            raw_input=raw_input,
            organism_hint=organism_hint,
            options=options,
            run_id=run_id,
        )
        if report.status == "failed":
            self.repository.update_status(run_id, "failed", report.limitations[0] if report.limitations else None)
        self.repository.store_report(report)

    def get(self, run_id: str) -> dict[str, Any] | None:
        return self.repository.get(run_id)

    def list_runs(self, limit: int = 25) -> list[dict[str, Any]]:
        return self.repository.list(limit)

    def delete(self, run_id: str) -> bool:
        return self.repository.delete(run_id)


class BatchLifecycleService:
    def __init__(
        self,
        *,
        agent: ProteinFunctionAgent,
        repository: RunRepository,
        max_concurrent_runs: int = 4,
    ) -> None:
        self.agent = agent
        self.repository = repository
        self.max_concurrent_runs = max(1, int(max_concurrent_runs))

    def submit(
        self,
        *,
        inputs: list[dict[str, Any]],
        options: RunOptions | None = None,
        shared_organism_hint: str | None = None,
    ) -> str:
        if not inputs:
            raise ValueError("batch inputs must not be empty")
        options = options or RunOptions()
        batch_id = new_uuid()
        normalized_inputs = [_normalize_batch_input(item, shared_organism_hint=shared_organism_hint) for item in inputs]
        run_ids = [new_uuid() for _ in normalized_inputs]
        for run_id in run_ids:
            self.repository.create(run_id, "queued")
        submitted_inputs = [
            {
                "input": item["input"],
                "organism_hint": item.get("organism_hint"),
                "metadata": item.get("metadata", {}),
                "run_id": run_id,
            }
            for item, run_id in zip(normalized_inputs, run_ids)
        ]
        self.repository.create_batch(
            batch_id=batch_id,
            submitted_inputs=submitted_inputs,
            run_ids=run_ids,
            options=options.kind_thresholds()
            | {
                "max_iterations": options.max_iterations,
                "confidence_threshold": options.confidence_threshold,
                "online": options.online,
            },
            status="queued",
        )
        thread = threading.Thread(
            target=self._run_batch_background,
            args=(batch_id, submitted_inputs, options),
            daemon=True,
        )
        thread.start()
        return batch_id

    def _run_batch_background(
        self,
        batch_id: str,
        submitted_inputs: list[dict[str, Any]],
        options: RunOptions,
    ) -> None:
        self.repository.update_batch_status(batch_id, "running")
        try:
            with ThreadPoolExecutor(max_workers=self.max_concurrent_runs) as executor:
                futures = [
                    executor.submit(self._run_one, item=item, options=options)
                    for item in submitted_inputs
                ]
                for future in as_completed(futures):
                    future.result()
        except Exception as exc:
            self.repository.update_batch_status(batch_id, "failed", str(exc))
            return
        self.repository.update_batch_status(batch_id, self._final_status(batch_id))

    def _run_one(self, *, item: dict[str, Any], options: RunOptions) -> None:
        run_id = item["run_id"]
        self.repository.update_status(run_id, "running")
        try:
            report = self.agent.analyze(
                raw_input=item["input"],
                organism_hint=item.get("organism_hint"),
                options=options,
                run_id=run_id,
            )
            if report.status == "failed":
                self.repository.update_status(run_id, "failed", report.limitations[0] if report.limitations else None)
            self.repository.store_report(report)
        except Exception as exc:
            self.repository.update_status(run_id, "failed", str(exc))

    def get(self, batch_id: str) -> dict[str, Any] | None:
        batch = self.repository.get_batch(batch_id)
        if batch is None:
            return None
        return self._batch_report(batch)

    def get_runs(self, batch_id: str) -> dict[str, Any] | None:
        batch = self.repository.get_batch(batch_id)
        if batch is None:
            return None
        return {
            "batch_id": batch_id,
            "runs": [self.repository.get(run_id) for run_id in batch["run_ids"]],
        }

    def _final_status(self, batch_id: str) -> str:
        batch = self.repository.get_batch(batch_id)
        if batch is None:
            return "failed"
        statuses = [
            (self.repository.get(run_id) or {}).get("status", "failed")
            for run_id in batch["run_ids"]
        ]
        if not statuses or all(status == "failed" for status in statuses):
            return "failed"
        if any(status == "failed" for status in statuses):
            return "completed_with_failures"
        return "completed"

    def _batch_report(self, batch: dict[str, Any]) -> dict[str, Any]:
        run_summaries = [
            _batch_run_summary(item, self.repository.get(item["run_id"]))
            for item in batch["submitted_inputs"]
        ]
        accepted = sum(1 for item in run_summaries if item["status"] == "confident_result")
        abstained = sum(1 for item in run_summaries if item["status"] == "abstained")
        failed = sum(1 for item in run_summaries if item["status"] == "failed")
        timeouts = sum(1 for item in run_summaries if item["failure_category"] == "search_timeout")
        status = batch["status"]
        if status == "running" and all(item["status"] not in {"queued", "running"} for item in run_summaries):
            status = self._final_status(batch["batch_id"])
        return {
            "batch_id": batch["batch_id"],
            "status": status,
            "created_at": batch["created_at"],
            "updated_at": batch["updated_at"],
            "total_runs": len(run_summaries),
            "accepted_count": accepted,
            "abstained_count": abstained,
            "failed_count": failed,
            "timeout_count": timeouts,
            "runs": run_summaries,
        }


def _normalize_batch_input(item: dict[str, Any], *, shared_organism_hint: str | None) -> dict[str, Any]:
    if isinstance(item, str):
        return {"input": item, "organism_hint": shared_organism_hint, "metadata": {}}
    raw_input = item.get("input", item.get("raw_input"))
    if raw_input is None:
        raise ValueError("each batch input must include input")
    return {
        "input": str(raw_input),
        "organism_hint": item.get("organism_hint", shared_organism_hint),
        "metadata": dict(item.get("metadata") or {}),
    }


def _batch_run_summary(submitted: dict[str, Any], run: dict[str, Any] | None) -> dict[str, Any]:
    report = run.get("report") if run else None
    confidence = report.get("confidence_by_kind", {}) if report else {}
    return {
        "run_id": submitted["run_id"],
        "input": submitted["input"],
        "status": (run or {}).get("status", "queued"),
        "mechanistic_confidence": confidence.get("mechanistic_function", 0.0),
        "family_confidence": confidence.get("family", 0.0),
        "failure_category": report.get("failure_category") if report else None,
        "acceptance_reason": report.get("acceptance_reason") if report else None,
        "abstention_reason": report.get("abstention_reason") if report else None,
        "metadata": submitted.get("metadata", {}),
    }


def _trace_parameters(action: ToolCall) -> dict[str, Any]:
    params = dict(action.arguments)
    for key in ("sequence", "protein_sequence", "raw_sequence"):
        if key in params and isinstance(params[key], str) and len(params[key]) > 80:
            params[key] = f"{params[key][:40]}...{params[key][-20:]} ({len(params[key])} chars)"
    return params


def _tool_trace_events(action: ToolCall, result: Any) -> list[TraceEvent]:
    events: list[TraceEvent] = []
    for item in result.content.get("trace_events", []) if isinstance(result.content, dict) else []:
        if not isinstance(item, dict):
            continue
        events.append(
            TraceEvent(
                timestamp=now_utc(),
                state="ITERATING",
                event=str(item.get("event") or "tool_trace"),
                summary=str(item.get("summary") or f"{action.name} emitted a trace event."),
                tool_name=action.name,
                parameters=dict(item.get("parameters") or {}),
                error=str(item.get("error")) if item.get("error") else None,
            )
        )
    return events


def _homology_needs_domain_fallback(result: Any, resolved: Any) -> bool:
    if not result.ok:
        return True
    if not isinstance(result.content, dict):
        return True
    hits = result.content.get("hits", [])
    if not hits:
        return True
    strongest = max((_hit_strength(hit, resolved) for hit in hits), default=0.0)
    if resolved.is_partial:
        return strongest < 0.72
    return strongest < 0.55


def _fallback_trigger(result: Any, resolved: Any) -> str:
    if not result.ok:
        category = result.content.get("failure_category") if isinstance(result.content, dict) else None
        return str(category or "homology_failed")
    hits = result.content.get("hits", []) if isinstance(result.content, dict) else []
    if not hits:
        return "no_homology_hits"
    return "weak_fragment_homology" if resolved.is_partial else "weak_homology"


def _hit_strength(hit: dict[str, Any], resolved: Any) -> float:
    identity = _fraction(hit.get("identity", hit.get("identity_percent")), percent=True)
    coverage_value = hit.get("coverage")
    coverage = _fraction(coverage_value, percent=True) if coverage_value is not None else _fraction(
        hit.get("query_coverage"),
        percent=False,
    )
    bits = min(1.0, float(hit.get("bit_score", hit.get("bitscore")) or 0.0) / 500.0)
    if not resolved.is_partial:
        return identity * 0.48 + coverage * 0.36 + bits * 0.16
    alignment_length = min(1.0, float(hit.get("alignment_length") or 0.0) / 180.0)
    return max(identity * 0.50 + alignment_length * 0.32 + bits * 0.18, identity * 0.48 + coverage * 0.34 + bits * 0.18)


def _fraction(value: object, *, percent: bool) -> float:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0.0
    if percent:
        number = number / 100.0
    return max(0.0, min(1.0, number))


def _needs_near_success_rescue(
    *,
    evidence: list[Any],
    trace: list[TraceEvent],
    resolved: Any,
    confidence_by_kind: dict[str, float],
    options: RunOptions,
) -> bool:
    if not any(item.event in {"search_timeout", "search_timeout_reached"} for item in trace):
        return False
    if any(item.event in {"near_success_detected", "rescue_started"} for item in trace):
        return False
    if confidence_by_kind.get("mechanistic_function", 0.0) >= options.threshold_for("mechanistic_function"):
        return False
    mechanistic_close = confidence_by_kind.get("mechanistic_function", 0.0) >= 0.60
    family_promising = confidence_by_kind.get("family", 0.0) >= 0.55
    if not (mechanistic_close or family_promising):
        return False
    return _search_evidence_state(trace, evidence) != "none" or bool(resolved.protein_sequence)


def _run_near_success_rescue(
    *,
    router: ToolRouter,
    evidence_store: EvidenceStore,
    trace: list[TraceEvent],
    resolved: Any,
    executed_tools: set[str],
) -> None:
    actions = _rescue_actions(resolved, evidence_store.all(), executed_tools)
    trace.append(
        TraceEvent(
            timestamp=now_utc(),
            state="ITERATING",
            event="rescue_started",
            parameters={
                "action_count": len(actions),
                "fragment_aware": bool(resolved.is_partial),
                "search_evidence_state": _search_evidence_state(trace, evidence_store.all()),
            },
            summary="Started near-success rescue evidence phase.",
        )
    )
    if not actions:
        trace.append(
            TraceEvent(
                timestamp=now_utc(),
                state="ITERATING",
                event="rescue_failed",
                parameters={"reason": "no_rescue_actions_available"},
                summary="Near-success rescue had no deterministic actions left to run.",
            )
        )
        return
    useful_results = 0
    for action in actions:
        executed_tools.add(action.name)
        result = router.call(action.name, action.arguments)
        added_evidence = evidence_store.ingest_tool_result(action, result)
        if action.name == "run_homology_search" and added_evidence and not result.ok:
            trace.append(
                TraceEvent(
                    timestamp=now_utc(),
                    state="ITERATING",
                    event="partial_evidence_consumed",
                    tool_name=action.name,
                    parameters={"evidence_count": len(added_evidence), "phase": "rescue"},
                    summary="Consumed usable partial homology evidence during rescue.",
                    error=result.error,
                )
            )
        trace.extend(_tool_trace_events(action, result))
        if added_evidence:
            useful_results += len(added_evidence)
        trace.append(
            TraceEvent(
                timestamp=now_utc(),
                state="ITERATING",
                event="rescue_tool_called",
                tool_name=action.name,
                parameters=_trace_parameters(action) | {"evidence_added": len(added_evidence)},
                summary=f"{action.name} {'succeeded' if result.ok else 'failed'} during near-success rescue.",
                error=result.error,
            )
        )
    trace.append(
        TraceEvent(
            timestamp=now_utc(),
            state="ITERATING",
            event="rescue_completed" if useful_results else "rescue_failed",
            parameters={"evidence_added": useful_results},
            summary=(
                f"Near-success rescue added {useful_results} evidence item(s)."
                if useful_results
                else "Near-success rescue completed without adding usable evidence."
            ),
        )
    )


def _rescue_actions(resolved: Any, evidence: list[Any], executed_tools: set[str]) -> list[ToolCall]:
    if not resolved.protein_sequence:
        return []
    evidence_types = {item.entity_type for item in evidence}
    actions: list[ToolCall] = []
    entity_ids, names = _rescue_annotation_targets(resolved, evidence)
    if (entity_ids or names) and "fetch_annotation_context" not in executed_tools:
        actions.append(
            ToolCall(
                name="fetch_annotation_context",
                arguments={"entity_ids": entity_ids, "names": names},
                reason="Near-success rescue: enrich partial top hits with curated annotation.",
            )
        )
    if "domain" not in evidence_types and "run_domain_search" not in executed_tools:
        actions.append(
            ToolCall(
                name="run_domain_search",
                arguments={"protein_sequence": resolved.protein_sequence},
                reason="Near-success rescue: gather domain/profile evidence for mechanism stabilization.",
            )
        )
    if "run_homology_search" in executed_tools:
        strategy = "blastp_fragment_swissprot_rescue" if resolved.is_partial else "blastp_swissprot_rescue"
        actions.append(
            ToolCall(
                name="run_homology_search",
                arguments={
                    "sequence": resolved.protein_sequence,
                    "sequence_type": "protein",
                    "organism_scope": resolved.organism,
                    "search_strategy": strategy,
                },
                reason="Near-success rescue: run a lighter alternate homology strategy.",
            )
        )
    if resolved.is_partial:
        actions.sort(key=lambda action: {"fetch_annotation_context": 0, "run_domain_search": 1, "run_homology_search": 2}.get(action.name, 9))
    return actions[:2]


def _rescue_annotation_targets(resolved: Any, evidence: list[Any]) -> tuple[list[str], list[str]]:
    entity_ids: list[str] = []
    names: list[str] = []
    for item in sorted(evidence, key=lambda evidence_item: evidence_item.relevance_score, reverse=True):
        if item.entity_type != "sequence_hit":
            continue
        hit_id = item.content.get("accession") or item.content.get("id")
        name = item.content.get("name")
        if hit_id and hit_id not in entity_ids:
            entity_ids.append(str(hit_id))
        if name and name not in names:
            names.append(str(name))
    if resolved.primary_id and resolved.source == "UniProtKB" and resolved.primary_id not in entity_ids:
        entity_ids.append(resolved.primary_id)
    return entity_ids[:5], names[:5]


def _abstention_reason(best: Any, options: RunOptions, confidence_by_kind: dict[str, float]) -> str:
    mechanistic_confidence = confidence_by_kind.get("mechanistic_function", 0.0)
    family_confidence = confidence_by_kind.get("family", 0.0)
    mechanistic_threshold = options.threshold_for("mechanistic_function")
    family_threshold = options.threshold_for("family")
    if best is None:
        return "No hypotheses could be generated from the available evidence."
    if family_confidence >= family_threshold and mechanistic_confidence < mechanistic_threshold:
        return (
            f"Family assignment is strong ({family_confidence:.2f}), but mechanistic-function "
            f"confidence is only {mechanistic_confidence:.2f}, below the required "
            f"{mechanistic_threshold:.2f} threshold."
        )
    if mechanistic_confidence == 0.0:
        return "No mechanistic-function hypothesis could be generated from the available evidence."
    return (
        f"The best mechanistic-function confidence was {mechanistic_confidence:.2f}, below the "
        f"required threshold of {mechanistic_threshold:.2f}."
    )


def _abstention_reason_with_category(
    *,
    best: Any,
    options: RunOptions,
    confidence_by_kind: dict[str, float],
    failure_category: FailureCategory | None,
) -> str:
    if failure_category == "search_timeout":
        if _is_near_success_timeout(confidence_by_kind):
            return (
                "Near-success case: mechanistic evidence was promising, but search infrastructure "
                "prevented stabilization above the acceptance threshold."
            )
        return "Homology search timed out before the run could gather enough primary sequence evidence."
    if failure_category == "infrastructure_failure":
        return "An external search or retrieval step failed before the evidence set could stabilize."
    if failure_category == "contradictory_evidence":
        return "Top-supported matches disagree on function, so the run abstained rather than force a label."
    return _abstention_reason(best, options, confidence_by_kind)


def _failure_category(
    *,
    evidence: list[Any],
    trace: list[TraceEvent],
    resolved: Any,
    confidence_by_kind: dict[str, float],
    hypotheses: list[Any],
) -> FailureCategory:
    if any(item.event in {"search_timeout", "search_timeout_reached"} for item in trace):
        return "search_timeout"
    if any(item.event == "search_failed" for item in trace):
        return "infrastructure_failure"
    if _has_material_contradictions(hypotheses):
        return "contradictory_evidence"
    evidence_types = {item.entity_type for item in evidence}
    if "sequence_hit" not in evidence_types:
        return "insufficient_homology"
    return "insufficient_mechanistic_evidence"


def _outcome_explanation(
    *,
    status: str,
    failure_category: FailureCategory | None,
    resolved: Any,
    confidence_by_kind: dict[str, float],
    hypotheses: list[Any],
) -> str:
    if status == "confident_result":
        best = _best_hypothesis_for_kind(hypotheses, "mechanistic_function")
        if best is None:
            return "A mechanistic-function hypothesis met the configured acceptance threshold."
        return (
            f"Mechanistic inference succeeded: {best.label} reached confidence {best.confidence:.2f} "
            "with direct sequence/domain/annotation support."
        )
    if failure_category == "search_timeout":
        if _is_near_success_timeout(confidence_by_kind):
            return (
                "Near-success case: mechanistic or family evidence was promising, but timeout-limited "
                "search infrastructure prevented the evidence set from stabilizing above threshold."
            )
        return (
            "Homology-search infrastructure timed out before primary sequence evidence could be gathered; "
            "the abstention reflects search failure rather than purely ambiguous biology."
        )
    if failure_category == "infrastructure_failure":
        return "A required external search or retrieval step failed before the evidence set could stabilize."
    if failure_category == "contradictory_evidence":
        return "Top-supported matches disagree on function, so the biology remains ambiguous despite usable evidence."
    if failure_category == "insufficient_homology":
        if resolved.is_partial:
            return (
                "The input appears partial, and the available homology evidence was too sparse to support a reliable "
                "mechanistic claim."
            )
        return "The available homology evidence was too weak or sparse to support a reliable mechanistic claim."
    mechanistic = confidence_by_kind.get("mechanistic_function", 0.0)
    if resolved.is_partial:
        return (
            f"Partial-sequence evidence suggested a family context, but mechanistic confidence remained low "
            f"({mechanistic:.2f}) after fragment-aware scoring."
        )
    return (
        f"Family or contextual evidence was available, but mechanistic confidence remained below threshold "
        f"({mechanistic:.2f})."
    )


def _is_confident_result(hypotheses: list[Any], options: RunOptions) -> bool:
    best_mechanistic = _best_hypothesis_for_kind(hypotheses, "mechanistic_function")
    return bool(
        best_mechanistic
        and best_mechanistic.confidence >= options.threshold_for("mechanistic_function")
    )


def _acceptance_reason(best_mechanistic: Any, options: RunOptions) -> str | None:
    if not best_mechanistic:
        return None
    return (
        f"Accepted because a mechanistic-function hypothesis reached confidence "
        f"{best_mechanistic.confidence:.2f}, meeting the "
        f"{options.threshold_for('mechanistic_function'):.2f} threshold."
    )


def _confidence_by_kind(hypotheses: list[Any]) -> dict[str, float]:
    return {
        "family": _best_confidence_for_kind(hypotheses, "family"),
        "mechanistic_function": _best_confidence_for_kind(hypotheses, "mechanistic_function"),
        "organism_role": _best_confidence_for_kind(hypotheses, "organism_role"),
    }


def _best_hypothesis_by_kind(hypotheses: list[Any]) -> dict[str, str | None]:
    return {
        "family": _best_id_for_kind(hypotheses, "family"),
        "mechanistic_function": _best_id_for_kind(hypotheses, "mechanistic_function"),
        "organism_role": _best_id_for_kind(hypotheses, "organism_role"),
    }


def _best_hypothesis_for_kind(hypotheses: list[Any], kind: str) -> Any:
    matches = [hypothesis for hypothesis in hypotheses if hypothesis.kind == kind]
    if not matches:
        return None
    return sorted(matches, key=lambda hypothesis: hypothesis.confidence, reverse=True)[0]


def _best_confidence_for_kind(hypotheses: list[Any], kind: str) -> float:
    best = _best_hypothesis_for_kind(hypotheses, kind)
    return round(best.confidence, 4) if best else 0.0


def _best_id_for_kind(hypotheses: list[Any], kind: str) -> str | None:
    best = _best_hypothesis_for_kind(hypotheses, kind)
    return best.hypothesis_id if best else None


def _limitations(resolved: Any, evidence: list[Any], trace: list[TraceEvent], options: RunOptions) -> list[str]:
    limitations: list[str] = []
    if not options.online:
        limitations.append("Online evidence gathering was disabled for this run.")
    if not resolved.protein_sequence:
        limitations.append("No protein sequence could be confidently derived for protein-centric inference.")
    if resolved.is_partial:
        limitations.append("The resolved sequence appears partial or lacks complete coding boundaries.")
    if resolved.coding_status != "coding":
        limitations.append(f"Coding status is {resolved.coding_status}.")
    evidence_types = {item.entity_type for item in evidence}
    if "sequence_hit" not in evidence_types:
        limitations.append("No homology-search evidence was retrieved.")
    if any(item.event in {"search_timeout", "search_timeout_reached"} for item in trace):
        limitations.append("Homology search timed out before the remote provider returned final results.")
    if "domain" not in evidence_types:
        limitations.append("No domain or motif evidence was retrieved.")
    tool_errors = [item for item in trace if item.error]
    if tool_errors:
        limitations.append(f"{len(tool_errors)} tool or parsing issue(s) were recorded in the trace.")
    return limitations or ["No major limitations were detected from the available trace."]


def _search_summary(trace: list[TraceEvent], evidence: list[Any]) -> dict[str, Any]:
    starts = [item for item in trace if item.event == "search_started"]
    polls = [item for item in trace if item.event == "search_poll"]
    timeouts = [item for item in trace if item.event in {"search_timeout", "search_timeout_reached"}]
    failures = [item for item in trace if item.event in {"search_failed", "search_fallback_failed"}]
    completions = [item for item in trace if item.event in {"search_completed", "search_fallback_completed"}]
    homology_hits = sum(1 for item in evidence if item.entity_type == "sequence_hit")
    domains = [item for item in evidence if item.entity_type == "domain"]
    domain_classes: dict[str, int] = {}
    for item in domains:
        evidence_class = str(item.content.get("evidence_class") or "unclassified")
        domain_classes[evidence_class] = domain_classes.get(evidence_class, 0) + 1
    final_outcome = "not_attempted"
    if completions:
        final_outcome = "completed"
    if timeouts and not homology_hits:
        final_outcome = "search_timeout"
    if failures and not completions and not homology_hits and not domains:
        final_outcome = "fallback_failed" if any(item.event == "search_fallback_failed" for item in failures) else "failed"
    evidence_state = _search_evidence_state(trace, evidence)
    timeout_subtype = None
    if timeouts:
        if any(item.event == "near_success_detected" for item in trace):
            timeout_subtype = "search_timeout_near_success"
        elif evidence_state == "partial":
            timeout_subtype = "search_timeout_partial_evidence"
        elif evidence_state == "none":
            timeout_subtype = "search_timeout_no_evidence"
        else:
            timeout_subtype = "search_timeout_complete_evidence"
    return {
        "attempted": bool(starts),
        "poll_count": len(polls),
        "timeout": bool(timeouts),
        "timeout_subtype": timeout_subtype,
        "search_evidence_state": evidence_state,
        "homology_hit_count": homology_hits,
        "domain_hit_count": len(domains),
        "domain_evidence_classes": domain_classes,
        "fallback_used": _fallback_used(trace),
        "providers_attempted": _search_provider_sequence(trace),
        "final_outcome": final_outcome,
    }


def _fallback_used(trace: list[TraceEvent]) -> bool:
    return any(item.event in {"search_fallback_started", "search_fallback_triggered"} for item in trace)


def _search_evidence_state(trace: list[TraceEvent], evidence: list[Any]) -> str:
    homology_hits = [item for item in evidence if item.entity_type == "sequence_hit"]
    if not homology_hits:
        return "none"
    if any(item.event == "partial_evidence_consumed" for item in trace):
        return "partial"
    if any(item.event == "search_partial_results" for item in trace):
        return "partial"
    if any(item.event in {"search_timeout", "search_timeout_reached"} for item in trace):
        return "partial"
    return "complete"


def _is_near_success_timeout(confidence_by_kind: dict[str, float]) -> bool:
    return (
        confidence_by_kind.get("mechanistic_function", 0.0) >= 0.60
        or confidence_by_kind.get("family", 0.0) >= 0.55
    )


def _search_provider_sequence(trace: list[TraceEvent]) -> list[str]:
    providers: list[str] = []
    for item in trace:
        if item.event not in {"search_started", "search_fallback_started", "search_completed"}:
            continue
        provider = item.parameters.get("provider")
        if not provider and item.tool_name == "run_domain_search":
            provider = "InterProScan/domain"
        if not provider and item.tool_name:
            provider = item.tool_name
        if not provider and item.parameters.get("database"):
            provider = f"NCBI BLAST/{item.parameters['database']}"
        if provider and str(provider) not in providers:
            providers.append(str(provider))
    return providers


def _next_recommended_evidence(evidence: list[Any], resolved: Any) -> list[str]:
    evidence_types = {item.entity_type for item in evidence}
    recommendations: list[str] = []
    if "sequence_hit" not in evidence_types and resolved.protein_sequence:
        recommendations.append("Run a broader homology search against nr/UniRef or a profile-HMM search.")
    if "domain" not in evidence_types and resolved.protein_sequence:
        recommendations.append("Run additional domain/motif tools such as Pfam/HMMER or CDD.")
    if "annotation" not in evidence_types:
        recommendations.append("Fetch curated annotation for the closest sequence hits.")
    if resolved.is_partial and resolved.protein_sequence:
        recommendations.append("Use fragment-aware follow-up such as broader homology, profile/HMM search, or conserved-domain alignment review.")
        recommendations.append("Provide an organism hint to stabilize fragment interpretation when close homologs span multiple taxa.")
        recommendations.append("Add genomic neighborhood or transcript context if the fragment came from a larger locus.")
    if not resolved.organism:
        recommendations.append("Provide an organism hint or genomic neighborhood context for role inference.")
    if not recommendations:
        recommendations.append("Review alignments and domain boundaries manually before wet-lab follow-up.")
    deduped: list[str] = []
    for item in recommendations:
        if item not in deduped:
            deduped.append(item)
    return deduped


def _has_material_contradictions(hypotheses: list[Any]) -> bool:
    for hypothesis in hypotheses:
        if not hypothesis.contradicting_evidence_ids:
            continue
        if hypothesis.kind == "mechanistic_function" or hypothesis.confidence >= 0.45:
            return True
    return False
