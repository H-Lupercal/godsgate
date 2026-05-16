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

    def infer(
        self,
        record: SequenceRecord,
        hits: list[BlastHit],
        domains: list[DomainAnnotation],
        consensus_terms: list[str],
        entity_evidence: EntityEvidence | None = None,
        alignment_summary: AlignmentSummary | None = None,
    ) -> FunctionHypothesis | None:
        if not self.settings.enabled:
            return None
        body = json.dumps(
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
        ).encode("utf-8")
        base_url = self.settings.base_url.rstrip("/")
        inference_path = "/" + self.settings.inference_path.lstrip("/")
        request = urllib.request.Request(
            f"{base_url}{inference_path}",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.settings.timeout_seconds) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except Exception:
            return None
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
