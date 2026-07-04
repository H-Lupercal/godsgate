from __future__ import annotations

from pathlib import Path
import json
import re
from typing import Any
import urllib.parse

from bioagent.integrations.http_client import ConnectorRequestError, request_json
from bioagent.models import CitationRecord, to_jsonable
from bioagent.research.literature_connectors import NetworkIdentity, _headers
from bioagent.utils import http_get_json


_RESOLUTION_CACHE: dict[str, dict[str, Any] | ConnectorRequestError] = {}


def verify_citations(
    citations: list[CitationRecord],
    *,
    identity: NetworkIdentity | None = None,
    timeout: int = 10,
) -> list[dict[str, object]]:
    """Resolve citation DOIs via Crossref and classify integrity failures."""

    active_identity = identity or NetworkIdentity()
    doi_counts = _doi_counts(citations)
    verdicts: list[dict[str, object]] = []
    for citation in citations:
        doi = _normalize_doi(citation.doi)
        if not doi:
            verdicts.append(_verdict(citation, doi, "unresolved", detail="citation_missing_doi"))
            continue
        if doi_counts.get(doi, 0) > 1:
            verdicts.append(_verdict(citation, doi, "duplicate", detail="duplicate_doi"))
            continue

        try:
            payload = _resolve_doi(doi, identity=active_identity, timeout=timeout)
        except ConnectorRequestError as exc:
            if exc.status == 404:
                verdicts.append(_verdict(citation, doi, "fabricated", detail="crossref_404"))
            else:
                detail = f"connector_request_failed_status_{exc.status}" if exc.status is not None else "connector_request_failed"
                verdicts.append(_verdict(citation, doi, "citation_unverified", detail=detail))
            continue

        resolved_title = _crossref_title(payload)
        expected_title = _citation_title(citation)
        similarity = _title_similarity(expected_title, resolved_title)
        if similarity is None:
            verdicts.append(
                _verdict(
                    citation,
                    doi,
                    "mismatched",
                    resolved_title=resolved_title,
                    title_similarity=0.0,
                    detail="citation_or_crossref_title_missing",
                )
            )
        elif similarity >= 0.6:
            verdicts.append(
                _verdict(
                    citation,
                    doi,
                    "verified",
                    resolved_title=resolved_title,
                    title_similarity=similarity,
                    detail="crossref_title_match",
                )
            )
        else:
            verdicts.append(
                _verdict(
                    citation,
                    doi,
                    "mismatched",
                    resolved_title=resolved_title,
                    title_similarity=similarity,
                    detail="crossref_title_mismatch",
                )
            )
    return verdicts


def write_citation_errors(output_dir: str | Path, verdicts: list[dict[str, object]]) -> str:
    """Write DOI verification verdicts to quality_checks/citation_errors.json."""

    quality_dir = Path(output_dir) / "quality_checks"
    quality_dir.mkdir(parents=True, exist_ok=True)
    path = quality_dir / "citation_errors.json"
    path.write_text(json.dumps(to_jsonable(verdicts), indent=2), encoding="utf-8")
    return str(path)


def citation_verification_passed(verdicts: list[dict[str, object]]) -> bool:
    return bool(verdicts) and all(str(item.get("status")) == "verified" for item in verdicts)


def _resolve_doi(doi: str, *, identity: NetworkIdentity, timeout: int) -> dict[str, Any]:
    cached = _RESOLUTION_CACHE.get(doi)
    if isinstance(cached, ConnectorRequestError):
        raise cached
    if cached is not None:
        return cached
    url = _crossref_work_url(doi, identity)
    try:
        payload = request_json(
            lambda: http_get_json(url, timeout=timeout, headers=_headers(identity)),
            host="api.crossref.org",
            min_interval=0.2,
            raise_on_error=True,
        )
    except ConnectorRequestError as exc:
        _RESOLUTION_CACHE[doi] = exc
        raise
    resolved = dict(payload or {})
    _RESOLUTION_CACHE[doi] = resolved
    return resolved


def _crossref_work_url(doi: str, identity: NetworkIdentity) -> str:
    base = "https://api.crossref.org/works/" + urllib.parse.quote(doi, safe="")
    if identity.email:
        return base + "?" + urllib.parse.urlencode({"mailto": identity.email})
    return base


def _doi_counts(citations: list[CitationRecord]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for citation in citations:
        doi = _normalize_doi(citation.doi)
        if doi:
            counts[doi] = counts.get(doi, 0) + 1
    return counts


def _normalize_doi(value: str | None) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    lowered = text.lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        if lowered.startswith(prefix):
            text = text[len(prefix) :]
            lowered = text.lower()
            break
    return text.strip().lower() or None


def _crossref_title(payload: dict[str, Any]) -> str | None:
    message = payload.get("message") if isinstance(payload, dict) else None
    if not isinstance(message, dict):
        return None
    titles = message.get("title")
    if isinstance(titles, list) and titles:
        return str(titles[0]).strip() or None
    if isinstance(titles, str):
        return titles.strip() or None
    return None


def _citation_title(citation: CitationRecord) -> str | None:
    match = re.search(r"\btitle\s*=\s*[{'\"](.+?)[}'\"]\s*,?\s*$", citation.bibtex, flags=re.IGNORECASE | re.MULTILINE)
    if match:
        return match.group(1).strip() or None
    return None


def _title_similarity(left: str | None, right: str | None) -> float | None:
    left_tokens = _title_tokens(left)
    right_tokens = _title_tokens(right)
    if not left_tokens or not right_tokens:
        return None
    return len(left_tokens & right_tokens) / len(left_tokens | right_tokens)


def _title_tokens(value: str | None) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", str(value or "").lower()))


def _verdict(
    citation: CitationRecord,
    doi: str | None,
    status: str,
    *,
    resolved_title: str | None = None,
    title_similarity: float | None = None,
    detail: str,
) -> dict[str, object]:
    return {
        "source_id": citation.source_id,
        "doi": doi,
        "status": status,
        "resolved_title": resolved_title,
        "title_similarity": title_similarity,
        "detail": detail,
    }
