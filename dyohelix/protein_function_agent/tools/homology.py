from __future__ import annotations

import re
import time
import xml.etree.ElementTree as ET
from typing import Any

from protein_function_agent.app.config import AgentConfig
from protein_function_agent.models.schemas import ToolResult, ToolSpec
from protein_function_agent.tools.base import Tool
from protein_function_agent.utils.http import request_text
from protein_function_agent.utils.labels import canonical_protein_name, extract_accession, extract_organism, first_blast_title


NCBI_BLAST_URL = "https://blast.ncbi.nlm.nih.gov/Blast.cgi"


class RunHomologySearchTool(Tool):
    spec = ToolSpec(
        name="run_homology_search",
        description="Run an online NCBI BLAST homology search and return ranked sequence hits.",
        input_schema={
            "sequence": "string",
            "sequence_type": "protein|dna|rna",
            "organism_scope": "string|null",
            "search_strategy": "string",
        },
        output_schema={"hits": "array", "search_metadata": "object"},
    )

    def __init__(self, config: AgentConfig | None = None) -> None:
        self.config = config or AgentConfig.from_env()

    def run(self, **kwargs: Any) -> ToolResult:
        sequence = str(kwargs.get("sequence", "")).strip()
        sequence_type = str(kwargs.get("sequence_type", "protein"))
        search_strategy = str(kwargs.get("search_strategy", "swissprot"))
        if not sequence:
            return ToolResult(name=self.spec.name, ok=False, content={}, error="sequence is required")
        program = "blastp" if sequence_type == "protein" else "blastx"
        attempts = max(0, self.config.blast_retry_count) + 1
        trace_events: list[dict[str, Any]] = []
        providers = _provider_sequence(search_strategy)
        runs: list[dict[str, Any]] = []
        final_error = "BLAST completed with no hits"
        failure_category = "insufficient_homology"

        for provider_index, provider in enumerate(providers):
            if provider_index:
                trace_events.append(
                    _trace_event(
                        "search_fallback_started",
                        f"Fallback triggered from {providers[provider_index - 1]['database']} to {provider['database']}.",
                        provider=provider["provider"],
                        database=provider["database"],
                        search_strategy=provider["search_strategy"],
                    )
                )
                trace_events.append(
                    _trace_event(
                        "search_fallback_triggered",
                        f"Fallback triggered from {providers[provider_index - 1]['database']} to {provider['database']}.",
                        provider=provider["provider"],
                        database=provider["database"],
                        search_strategy=provider["search_strategy"],
                    )
                )
            for attempt in range(1, attempts + 1):
                trace_events.append(
                    _trace_event(
                        "search_started",
                        (
                            f"Started BLAST search attempt {attempt}/{attempts} against "
                            f"{provider['database']} using {provider['search_strategy']}."
                        ),
                        program=program,
                        provider=provider["provider"],
                        database=provider["database"],
                        search_strategy=provider["search_strategy"],
                        attempt=attempt,
                    )
                )
                try:
                    rid, rtoe = self._submit(
                        program=program,
                        database=provider["database"],
                        sequence=sequence,
                        hitlist_size=provider["hitlist_size"],
                        expect=provider["expect"],
                    )
                    xml_text, poll_events = self._poll_and_fetch(rid, estimated_seconds=rtoe)
                    trace_events.extend(poll_events)
                    hits = _parse_blast_xml(xml_text)
                    partial = any(item.get("event") == "search_partial_results" for item in poll_events)
                    runs.append(
                        {
                            "attempt": attempt,
                            "provider": provider["provider"],
                            "database": provider["database"],
                            "search_strategy": provider["search_strategy"],
                            "rid": rid,
                            "estimated_seconds": rtoe,
                            "outcome": "partial_success" if partial and hits else "success" if hits else "no_hits",
                        }
                    )
                    if hits:
                        trace_events.append(
                            _trace_event(
                                "search_completed",
                                f"BLAST search completed with {len(hits)} hit(s) from {provider['database']}.",
                                rid=rid,
                                provider=provider["provider"],
                                database=provider["database"],
                                attempt=attempt,
                                partial=partial,
                            )
                        )
                        if provider_index:
                            trace_events.append(
                                _trace_event(
                                    "search_fallback_completed",
                                    f"Fallback search completed with {len(hits)} usable hit(s).",
                                    provider=provider["provider"],
                                    database=provider["database"],
                                    attempt=attempt,
                                    partial=partial,
                                )
                            )
                        return ToolResult(
                            name=self.spec.name,
                            ok=True,
                            content={
                                "hits": hits,
                                "trace_events": trace_events,
                                "search_metadata": {
                                    "rid": rid,
                                    "estimated_seconds": rtoe,
                                    "program": program,
                                    "provider": provider["provider"],
                                    "database": provider["database"],
                                    "search_strategy": provider["search_strategy"],
                                    "url": NCBI_BLAST_URL,
                                    "runs": runs,
                                    "final_outcome": "partial_success" if partial else "success",
                                    "provider_sequence": [item["provider"] for item in providers[: provider_index + 1]],
                                },
                            },
                            error=None,
                        )
                    final_error = "BLAST completed with no hits"
                    failure_category = "insufficient_homology"
                except TimeoutError as exc:
                    final_error = str(exc)
                    failure_category = "search_timeout"
                    runs.append(
                        {
                            "attempt": attempt,
                            "provider": provider["provider"],
                            "database": provider["database"],
                            "search_strategy": provider["search_strategy"],
                            "outcome": "timeout",
                        }
                    )
                    trace_events.append(
                        _trace_event(
                            "search_timeout",
                            f"BLAST timeout reached on attempt {attempt}/{attempts} for {provider['database']}.",
                            provider=provider["provider"],
                            database=provider["database"],
                            search_strategy=provider["search_strategy"],
                            attempt=attempt,
                            error=str(exc),
                        )
                    )
                    trace_events.append(
                        _trace_event(
                            "search_timeout_reached",
                            f"BLAST timeout reached on attempt {attempt}/{attempts} for {provider['database']}.",
                            provider=provider["provider"],
                            database=provider["database"],
                            search_strategy=provider["search_strategy"],
                            attempt=attempt,
                            error=str(exc),
                        )
                    )
                    if attempt < attempts:
                        trace_events.append(
                            _trace_event(
                                "search_retry",
                                f"Retry triggered for BLAST attempt {attempt + 1}/{attempts} on {provider['database']}.",
                                provider=provider["provider"],
                                database=provider["database"],
                                search_strategy=provider["search_strategy"],
                                next_attempt=attempt + 1,
                            )
                        )
                        trace_events.append(
                            _trace_event(
                                "search_retry_triggered",
                                f"Retry triggered for BLAST attempt {attempt + 1}/{attempts} on {provider['database']}.",
                                provider=provider["provider"],
                                database=provider["database"],
                                search_strategy=provider["search_strategy"],
                                next_attempt=attempt + 1,
                            )
                        )
                        if self.config.blast_poll_seconds > 0:
                            time.sleep(min(float(self.config.blast_poll_seconds), float(attempt)))
                        continue
                    trace_events.append(
                        _trace_event(
                            "search_provider_exhausted",
                            f"Provider {provider['database']} exhausted after timeout on {attempt} attempt(s).",
                            provider=provider["provider"],
                            database=provider["database"],
                            search_strategy=provider["search_strategy"],
                            attempts=attempts,
                            failure_category=failure_category,
                        )
                    )
                except Exception as exc:
                    final_error = str(exc)
                    failure_category = "infrastructure_failure"
                    runs.append(
                        {
                            "attempt": attempt,
                            "provider": provider["provider"],
                            "database": provider["database"],
                            "search_strategy": provider["search_strategy"],
                            "outcome": "error",
                            "error": str(exc),
                        }
                    )
                    trace_events.append(
                        _trace_event(
                            "search_failed",
                            f"BLAST search failed on attempt {attempt}/{attempts} for {provider['database']}.",
                            provider=provider["provider"],
                            database=provider["database"],
                            search_strategy=provider["search_strategy"],
                            attempt=attempt,
                            error=str(exc),
                        )
                    )
                    break
                break

        if failure_category == "search_timeout":
            trace_events.append(
                _trace_event(
                    "search_inconclusive",
                    "All configured homology providers timed out before returning final hits.",
                    failure_category=failure_category,
                )
            )
        if len(providers) > 1:
            trace_events.append(
                _trace_event(
                    "search_fallback_failed",
                    "All fallback homology providers were exhausted without usable hits.",
                    failure_category=failure_category,
                    providers=[item["provider"] for item in providers[1:]],
                )
            )
        trace_events.append(
            _trace_event(
                "search_final_outcome",
                f"Final BLAST search outcome: {failure_category}.",
                failure_category=failure_category,
            )
        )
        return ToolResult(
            name=self.spec.name,
            ok=False,
            content={
                "hits": [],
                "trace_events": trace_events,
                "failure_category": failure_category,
                "search_metadata": {
                    "program": program,
                    "search_strategy": search_strategy,
                    "url": NCBI_BLAST_URL,
                    "runs": runs,
                    "final_outcome": failure_category,
                    "provider_sequence": [item["provider"] for item in providers],
                },
            },
            error=final_error,
        )

    def _submit(
        self,
        *,
        program: str,
        database: str,
        sequence: str,
        hitlist_size: int,
        expect: float,
    ) -> tuple[str, int | None]:
        response = request_text(
            NCBI_BLAST_URL,
            params={
                "CMD": "Put",
                "PROGRAM": program,
                "DATABASE": database,
                "QUERY": sequence,
                "HITLIST_SIZE": hitlist_size,
                "EXPECT": expect,
                "FORMAT_TYPE": "XML",
                "TOOL": self.config.ncbi_tool,
                "EMAIL": self.config.ncbi_email,
            },
            config=self.config,
            timeout=self.config.http_timeout_seconds,
            attempts=2,
        )
        rid_match = re.search(r"RID\s*=\s*([A-Z0-9-]+)", response)
        rtoe_match = re.search(r"RTOE\s*=\s*(\d+)", response)
        if not rid_match:
            raise RuntimeError(f"BLAST did not return an RID: {response[:300]}")
        return rid_match.group(1), int(rtoe_match.group(1)) if rtoe_match else None

    def _poll_and_fetch(self, rid: str, *, estimated_seconds: int | None = None) -> tuple[str, list[dict[str, Any]]]:
        max_wait = max(
            float(self.config.blast_max_wait_seconds),
            float((estimated_seconds or 0) + (self.config.blast_poll_seconds * 2)),
        )
        deadline = time.time() + max_wait
        poll_events: list[dict[str, Any]] = []
        poll_count = 0
        if estimated_seconds and self.config.blast_poll_seconds > 0:
            time.sleep(min(float(self.config.blast_poll_seconds), max(0.0, float(estimated_seconds) / 2.0)))
        while True:
            poll_count += 1
            try:
                status_text = request_text(
                    NCBI_BLAST_URL,
                    params={"CMD": "Get", "RID": rid, "FORMAT_OBJECT": "SearchInfo"},
                    config=self.config,
                    timeout=self.config.http_timeout_seconds,
                    attempts=2,
                )
            except Exception as exc:
                poll_events.append(
                    _trace_event(
                        "search_poll_error",
                        f"Transient BLAST polling error for RID {rid}; continuing until deadline.",
                        rid=rid,
                        poll_attempt=poll_count,
                        error=str(exc),
                    )
                )
                if time.time() >= deadline:
                    raise TimeoutError(f"BLAST polling did not stabilize within {int(max_wait)} seconds") from exc
                time.sleep(self.config.blast_poll_seconds)
                continue
            poll_events.append(
                _trace_event(
                    "search_poll",
                    f"Polled BLAST RID {rid}; attempt {poll_count}.",
                    rid=rid,
                    poll_attempt=poll_count,
                    status=_status_from_text(status_text),
                )
            )
            if "Status=READY" in status_text:
                if "ThereAreHits=yes" not in status_text:
                    return "<BlastOutput></BlastOutput>", poll_events
                try:
                    return (
                        request_text(
                            NCBI_BLAST_URL,
                            params={"CMD": "Get", "RID": rid, "FORMAT_TYPE": "XML"},
                            config=self.config,
                            timeout=self.config.http_timeout_seconds,
                            attempts=2,
                        ),
                        poll_events,
                    )
                except Exception as exc:
                    poll_events.append(
                        _trace_event(
                            "search_fetch_error",
                            f"Transient BLAST XML fetch error for RID {rid}; continuing until deadline.",
                            rid=rid,
                            poll_attempt=poll_count,
                            error=str(exc),
                        )
                    )
                    if time.time() >= deadline:
                        raise TimeoutError(f"BLAST result retrieval did not stabilize within {int(max_wait)} seconds") from exc
                    time.sleep(self.config.blast_poll_seconds)
                    continue
            if "Status=FAILED" in status_text or "Status=UNKNOWN" in status_text:
                raise RuntimeError(f"BLAST failed or expired for RID {rid}: {status_text[:300]}")
            if time.time() >= deadline:
                partial_xml = self._try_fetch_partial(rid, poll_events, poll_count)
                if partial_xml and "<Hit>" in partial_xml:
                    poll_events.append(
                        _trace_event(
                            "search_partial_results",
                            f"BLAST RID {rid} had usable XML hits available at timeout.",
                            rid=rid,
                            poll_attempt=poll_count,
                        )
                    )
                    return partial_xml, poll_events
                raise TimeoutError(f"BLAST did not finish within {int(max_wait)} seconds")
            time.sleep(self.config.blast_poll_seconds)

    def _try_fetch_partial(self, rid: str, poll_events: list[dict[str, Any]], poll_count: int) -> str | None:
        try:
            return request_text(
                NCBI_BLAST_URL,
                params={"CMD": "Get", "RID": rid, "FORMAT_TYPE": "XML"},
                config=self.config,
                timeout=self.config.http_timeout_seconds,
                attempts=1,
            )
        except Exception as exc:
            poll_events.append(
                _trace_event(
                    "search_partial_fetch_failed",
                    f"No usable partial BLAST XML was available for RID {rid} at timeout.",
                    rid=rid,
                    poll_attempt=poll_count,
                    error=str(exc),
                )
            )
            return None


def _provider_sequence(search_strategy: str) -> list[dict[str, Any]]:
    primary = _strategy_settings(search_strategy)
    fallback_name = "blastp_nr_broad" if primary["database"] == "swissprot" else "blastp_swissprot_broad"
    fallback = _strategy_settings(fallback_name)
    providers = [primary]
    if fallback["database"] != primary["database"]:
        providers.append(fallback)
    return providers


def _strategy_settings(search_strategy: str) -> dict[str, Any]:
    text = search_strategy.lower()
    database = "nr" if "nr" in text else "swissprot"
    fragment = "fragment" in text or "partial" in text
    return {
        "search_strategy": search_strategy,
        "provider": f"NCBI BLAST/{database}",
        "database": database,
        "hitlist_size": 50 if fragment or database == "nr" else 20,
        "expect": 100 if fragment else 10,
    }


def _trace_event(event: str, summary: str, **payload: Any) -> dict[str, Any]:
    return {
        "event": event,
        "summary": summary,
        "parameters": payload,
    }


def _status_from_text(status_text: str) -> str:
    for marker in ("READY", "WAITING", "FAILED", "UNKNOWN"):
        if f"Status={marker}" in status_text:
            return marker.lower()
    return "unknown"


def _parse_blast_xml(xml_text: str) -> list[dict[str, Any]]:
    if "<Hit>" not in xml_text:
        return []
    root = ET.fromstring(xml_text)
    query_length = _find_int(root, ".//Iteration_query-len") or 0
    hits: list[dict[str, Any]] = []
    for rank, hit in enumerate(root.findall(".//Hit"), start=1):
        hsp = hit.find(".//Hsp")
        if hsp is None:
            continue
        hit_id = _child_text(hit, "Hit_id")
        raw_title = _child_text(hit, "Hit_def") or hit_id or ""
        first_title = first_blast_title(raw_title)
        accession = extract_accession(hit_id, _child_text(hit, "Hit_accession"))
        organism = extract_organism(first_title)
        clean_name = canonical_protein_name(first_title or accession or hit_id)
        identity = _child_int(hsp, "Hsp_identity") or 0
        align_len = _child_int(hsp, "Hsp_align-len") or 0
        query_from = _child_int(hsp, "Hsp_query-from") or 0
        query_to = _child_int(hsp, "Hsp_query-to") or 0
        coverage = 0.0
        if query_length:
            coverage = abs(query_to - query_from) + 1
            coverage = min(1.0, coverage / query_length)
        identity_percent = (identity / align_len * 100.0) if align_len else 0.0
        coverage_percent = coverage * 100.0
        evalue = _child_float(hsp, "Hsp_evalue")
        bitscore = _child_float(hsp, "Hsp_bit-score")
        hits.append(
            {
                "rank": rank,
                "id": accession,
                "accession": accession,
                "name": clean_name,
                "organism": organism,
                "raw_title": raw_title,
                "length": _child_int(hit, "Hit_len"),
                "evalue": evalue,
                "e_value": evalue,
                "bitscore": bitscore,
                "bit_score": bitscore,
                "identity_percent": round(identity_percent, 2),
                "identity": round(identity_percent, 2),
                "alignment_length": align_len,
                "query_coverage": round(coverage, 4),
                "coverage": round(coverage_percent, 2),
                "query_range": [query_from, query_to],
                "hit_range": [_child_int(hsp, "Hsp_hit-from"), _child_int(hsp, "Hsp_hit-to")],
            }
        )
    return hits


def _child_text(element: ET.Element, tag: str) -> str | None:
    child = element.find(tag)
    return child.text if child is not None else None


def _child_int(element: ET.Element, tag: str) -> int | None:
    text = _child_text(element, tag)
    if text is None:
        return None
    try:
        return int(text)
    except ValueError:
        return None


def _child_float(element: ET.Element, tag: str) -> float | None:
    text = _child_text(element, tag)
    if text is None:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _find_int(element: ET.Element, path: str) -> int | None:
    child = element.find(path)
    if child is None or child.text is None:
        return None
    try:
        return int(child.text)
    except ValueError:
        return None
