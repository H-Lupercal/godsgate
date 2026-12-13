from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import json
import urllib.error
import urllib.request

from bioagent.config import HermesSettings
from bioagent.models import to_jsonable
from bioagent.models import AlignmentSummary, BlastHit, DomainAnnotation, EntityEvidence, FunctionHypothesis, SequenceRecord
from bioagent.research.intent_contract import ManuscriptIntentContract, parse_hermes_intent_contract
from bioagent.agent.prompt import render_system_prompt


@dataclass
class HermesInferenceClient:
    settings: HermesSettings

    def _request_task(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        if not self.settings.enabled:
            return None
        inference_path = "/" + self.settings.inference_path.lstrip("/")
        returned, _ = self._post_json(inference_path, payload)
        if isinstance(returned, dict):
            return returned
        return None

    def _post_json(self, path: str, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, int | None]:
        body = json.dumps(payload).encode("utf-8")
        base_url = self.settings.base_url.rstrip("/")
        request_path = "/" + path.lstrip("/")
        request = urllib.request.Request(
            f"{base_url}{request_path}",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.settings.timeout_seconds) as response:
                returned = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return None, exc.code
        except Exception:
            return None, None
        return (returned, None) if isinstance(returned, dict) else (None, None)

    def infer(
        self,
        record: SequenceRecord,
        hits: list[BlastHit],
        domains: list[DomainAnnotation],
        consensus_terms: list[str],
        entity_evidence: EntityEvidence | None = None,
        alignment_summary: AlignmentSummary | None = None,
    ) -> FunctionHypothesis | None:
        payload = self._request_task(
            {
                "task": "function_inference",
                "runtime": "hermes",
                "sequence_record": to_jsonable(record),
                "top_hits": to_jsonable(hits),
                "domains": to_jsonable(domains),
                "consensus_terms": list(consensus_terms),
                "entity_evidence": to_jsonable(entity_evidence),
                "alignment_summary": to_jsonable(alignment_summary),
                "system_prompt": render_system_prompt("hermes"),
                "temperature": self.settings.temperature,
            }
        )
        if not isinstance(payload, dict) or "hypothesis" not in payload:
            return None
        rationale = payload.get("rationale", [])
        if isinstance(rationale, str):
            rationale = [rationale]
        next_steps = payload.get("recommended_next_steps", [])
        if isinstance(next_steps, str):
            next_steps = [next_steps]
        return FunctionHypothesis(
            summary=str(payload["hypothesis"]),
            confidence=float(payload.get("confidence", 0.5)),
            rationale=list(rationale),
            supporting_terms=list(payload.get("supporting_terms", consensus_terms)),
            recommended_next_steps=list(next_steps),
            source="hermes",
        )

    def select_workflow(
        self,
        *,
        topic: str,
        server_name: str,
        analysis_subtype: str,
        contract_summary: dict[str, Any],
        candidates: list[dict[str, Any]],
    ) -> dict[str, Any] | None:
        payload = self._request_task(
            {
                "task": "workflow_selection",
                "runtime": "hermes",
                "topic": topic,
                "server_name": server_name,
                "analysis_subtype": analysis_subtype,
                "contract_summary": to_jsonable(contract_summary),
                "workflow_candidates": to_jsonable(candidates),
                "system_prompt": render_system_prompt("hermes"),
                "temperature": self.settings.temperature,
            }
        )
        if not isinstance(payload, dict):
            return None
        selected_workflow_id = str(payload.get("selected_workflow_id", "")).strip()
        if not selected_workflow_id:
            return None
        rationale = payload.get("rationale", [])
        if isinstance(rationale, str):
            rationale = [rationale]
        rejected = payload.get("rejected_candidates", [])
        if isinstance(rejected, str):
            rejected = [rejected]
        try:
            confidence = float(payload.get("confidence", 0.0))
        except Exception:
            return None
        return {
            "selected_workflow_id": selected_workflow_id,
            "confidence": confidence,
            "rationale": list(rationale),
            "rejected_candidates": list(rejected),
        }

    def match_workflow_inputs(
        self,
        *,
        topic: str,
        server_name: str,
        analysis_subtype: str,
        contract_summary: dict[str, Any],
        workflow_candidates: list[dict[str, Any]],
    ) -> dict[str, Any] | None:
        payload = self._request_task(
            {
                "task": "workflow_input_mapping",
                "runtime": "hermes",
                "topic": topic,
                "server_name": server_name,
                "analysis_subtype": analysis_subtype,
                "contract_summary": to_jsonable(contract_summary),
                "workflow_candidates": to_jsonable(workflow_candidates),
                "system_prompt": render_system_prompt("hermes"),
                "temperature": self.settings.temperature,
            }
        )
        if not isinstance(payload, dict):
            return None
        selected_workflow_id = str(payload.get("selected_workflow_id", "")).strip()
        input_role_mapping = dict(payload.get("input_role_mapping", {}) or {})
        if not selected_workflow_id or not input_role_mapping:
            return None
        return {
            "selected_workflow_id": selected_workflow_id,
            "input_role_mapping": input_role_mapping,
            "confidence": float(payload.get("confidence", 0.0)),
            "rationale": list(payload.get("rationale", []) or []),
        }

    def interpret_workflow_outputs(
        self,
        *,
        topic: str,
        server_name: str,
        analysis_subtype: str,
        expected_output_roles: list[str],
        workflow_candidate: dict[str, Any],
    ) -> dict[str, Any] | None:
        payload = self._request_task(
            {
                "task": "workflow_output_interpretation",
                "runtime": "hermes",
                "topic": topic,
                "server_name": server_name,
                "analysis_subtype": analysis_subtype,
                "expected_output_roles": list(expected_output_roles),
                "workflow_candidate": to_jsonable(workflow_candidate),
                "system_prompt": render_system_prompt("hermes"),
                "temperature": self.settings.temperature,
            }
        )
        if not isinstance(payload, dict):
            return None
        output_role_mapping = dict(payload.get("output_role_mapping", {}) or {})
        if not output_role_mapping:
            return None
        return {
            "output_role_mapping": output_role_mapping,
            "confidence": float(payload.get("confidence", 0.0)),
            "rationale": list(payload.get("rationale", []) or []),
        }

    def classify_manuscript_intent(
        self,
        *,
        topic: str,
        runtime_options: dict[str, Any] | None = None,
        classification_evidence: dict[str, Any] | None = None,
        phase: str = "initial",
    ) -> ManuscriptIntentContract | None:
        payload = self._request_task(
            {
                "task": "manuscript_intent_classification",
                "runtime": "hermes",
                "topic": topic,
                "runtime_options": to_jsonable(runtime_options or {}),
                "classification_evidence": to_jsonable(classification_evidence or {}),
                "phase": phase,
                "system_prompt": render_system_prompt("hermes"),
                "temperature": self.settings.temperature,
            }
        )
        if payload is None:
            return None
        return parse_hermes_intent_contract(payload)

    def readiness_probe(self) -> dict[str, Any]:
        if not self.settings.enabled:
            return {
                "ok": False,
                "provider": "hermes",
                "detail": (
                    "Hermes inference is disabled. Paper-producing workflows require Hermes manuscript intent "
                    "classification and will block; low-level sequence function inference may still use explicitly "
                    "labeled heuristics."
                ),
            }
        base_url = self.settings.base_url.rstrip("/")
        health_urls = [f"{base_url}/health", base_url]
        last_error = (
            f"Hermes inference service did not respond at {base_url}. Paper-producing workflows require Hermes "
            "manuscript intent classification and will block; low-level sequence function inference may still use "
            "explicitly labeled heuristics."
        )
        for url in health_urls:
            request = urllib.request.Request(url)
            try:
                with urllib.request.urlopen(request, timeout=self.settings.timeout_seconds) as response:
                    response.read()
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError):
                continue
            return {
                "ok": True,
                "provider": "hermes",
                "detail": f"Hermes inference service responded via {url}.",
            }
        return {
            "ok": False,
            "provider": "hermes",
            "detail": last_error,
        }
