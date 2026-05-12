from __future__ import annotations

import json
import time
from typing import Any

from protein_function_agent.app.config import AgentConfig
from protein_function_agent.models.schemas import ToolResult, ToolSpec
from protein_function_agent.tools.base import Tool
from protein_function_agent.utils.http import post_form, request_text
from protein_function_agent.utils.labels import classify_domain_feature, clean_label


EBI_IPRSCAN_BASE = "https://www.ebi.ac.uk/Tools/services/rest/iprscan5"


class RunDomainSearchTool(Tool):
    spec = ToolSpec(
        name="run_domain_search",
        description="Run online InterProScan domain/motif search through EMBL-EBI Job Dispatcher.",
        input_schema={"protein_sequence": "string"},
        output_schema={"domains": "array", "job": "object"},
    )

    def __init__(self, config: AgentConfig | None = None) -> None:
        self.config = config or AgentConfig.from_env()

    def run(self, **kwargs: Any) -> ToolResult:
        sequence = str(kwargs.get("protein_sequence", "")).strip()
        if not sequence:
            return ToolResult(name=self.spec.name, ok=False, content={}, error="protein_sequence is required")
        job_id = post_form(
            f"{EBI_IPRSCAN_BASE}/run",
            data={
                "email": self.config.ncbi_email,
                "title": "protein-function-agent",
                "sequence": sequence,
                "goterms": "true",
                "pathways": "true",
            },
            config=self.config,
            attempts=2,
        ).strip()
        payload = self._poll_and_fetch(job_id)
        domains = _parse_interpro_payload(payload)
        return ToolResult(
            name=self.spec.name,
            ok=bool(domains),
            content={"domains": domains, "job": {"job_id": job_id, "url": EBI_IPRSCAN_BASE}},
            error=None if domains else "InterProScan completed with no domain/motif matches",
        )

    def _poll_and_fetch(self, job_id: str) -> dict[str, Any]:
        deadline = time.time() + self.config.ebi_max_wait_seconds
        while True:
            status = request_text(f"{EBI_IPRSCAN_BASE}/status/{job_id}", config=self.config, attempts=2).strip()
            if status == "FINISHED":
                text = request_text(f"{EBI_IPRSCAN_BASE}/result/{job_id}/json", config=self.config, attempts=2)
                return json.loads(text)
            if status in {"ERROR", "FAILURE", "NOT_FOUND"}:
                raise RuntimeError(f"InterProScan job {job_id} ended with status {status}")
            if time.time() >= deadline:
                raise TimeoutError(f"InterProScan did not finish within {self.config.ebi_max_wait_seconds} seconds")
            time.sleep(self.config.ebi_poll_seconds)


def _parse_interpro_payload(payload: dict[str, Any]) -> list[dict[str, Any]]:
    domains: list[dict[str, Any]] = []
    results = payload.get("results")
    if not isinstance(results, list):
        results = [payload]
    for result in results:
        for match in result.get("matches", []) or []:
            signature = match.get("signature") or {}
            entry = signature.get("entry") or match.get("entry") or {}
            locations = match.get("locations") or []
            parsed_domain = {
                    "id": entry.get("accession") or signature.get("accession"),
                    "name": clean_label(entry.get("name") or signature.get("name")),
                    "type": entry.get("type") or signature.get("signatureLibraryRelease", {}).get("library"),
                    "description": clean_label(entry.get("description") or signature.get("description"), max_length=220),
                    "signature": signature.get("accession"),
                    "score": _first_value(locations, "score"),
                    "evalue": _first_value(locations, "evalue"),
                    "locations": [
                        {
                            "start": loc.get("start"),
                            "end": loc.get("end"),
                            "score": loc.get("score"),
                            "evalue": loc.get("evalue"),
                        }
                        for loc in locations
                    ],
                    "go_terms": entry.get("goXRefs") or [],
                    "pathways": entry.get("pathwayXRefs") or [],
            }
            parsed_domain["evidence_class"] = classify_domain_feature(parsed_domain)
            domains.append(parsed_domain)
    return [domain for domain in domains if domain.get("id") or domain.get("name")]


def _first_value(items: list[dict[str, Any]], key: str) -> Any:
    for item in items:
        if item.get(key) is not None:
            return item.get(key)
    return None
