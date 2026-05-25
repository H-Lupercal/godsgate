from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import json
import urllib.error
import urllib.request

from bioagent.config import HermesSettings
from bioagent.models import to_jsonable
from bioagent.models import AlignmentSummary, BlastHit, DomainAnnotation, EntityEvidence, FunctionHypothesis, SequenceRecord
from bioagent.agent.prompt import render_system_prompt


@dataclass
class HermesInferenceClient:
    settings: HermesSettings

    def _request_task(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        if not self.settings.enabled:
            return None
        inference_path = "/" + self.settings.inference_path.lstrip("/")
        returned, status_code = self._post_json(inference_path, payload)
        if isinstance(returned, dict):
            return returned
        if status_code == 404:
            return self._request_otto_native(payload)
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

    def _request_otto_native(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        task_name = str(payload.get("task", "function_inference"))
        prompt = (
            "You are the Hermes structured inference adapter for Godsgate. "
            "Return only a JSON object with the fields required by the requested task. "
            "Do not include markdown fences or prose outside JSON.\n\n"
            f"Task: {task_name}\n"
            f"Payload JSON:\n{json.dumps(payload, indent=2)}"
        )
        otto_payload = {
            "task_type": "structured_json",
            "routing_mode": "auto",
            "output_format": "json",
            "input": prompt,
            "metadata": {"source": "godsgate", "hermes_task": task_name},
        }
        returned, _ = self._post_json("/otto/v1/generate", otto_payload)
        if not isinstance(returned, dict) or str(returned.get("status", "ok")).lower() == "error":
            return None
        data = returned.get("data")
        if isinstance(data, dict):
            return data
        content = returned.get("content")
        if isinstance(content, str):
            return _parse_json_content(content)
        return None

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

    def readiness_probe(self) -> dict[str, Any]:
        if not self.settings.enabled:
            return {
                "ok": False,
                "provider": "hermes",
                "detail": "Hermes inference is disabled; heuristic inference will still work.",
            }
        base_url = self.settings.base_url.rstrip("/")
        health_urls = [f"{base_url}/health", base_url]
        last_error = f"Hermes inference service did not respond at {base_url}; heuristic inference will still work."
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


def _parse_json_content(content: str) -> dict[str, Any] | None:
    text = content.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    try:
        parsed = json.loads(text)
    except Exception:
        return None
    return parsed if isinstance(parsed, dict) else None
