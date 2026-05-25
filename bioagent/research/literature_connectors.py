from __future__ import annotations

from dataclasses import dataclass
import hashlib
import re
from typing import Any
import urllib.parse

from bioagent.models import SourceRecord
from bioagent.utils import http_get_json, http_get_text, safe_http_call


def _slug(value: str) -> str:
    return re.sub(r"\s+", "+", value.strip())


def _source_id(name: str, query: str) -> str:
    digest = hashlib.md5(f"{name}:{query}".encode("utf-8")).hexdigest()[:8]
    return f"L-{name.lower()}-{digest}"


@dataclass
class LiteratureConnector:
    name: str
    provider: str
    base_url: str
    source_type: str
    source_tier: str
    trust_score: float
    notes: str
    query_param: str = ""
    evidence_level: str = "literature_statement"
    doi_prefix: str | None = None

    def build_url(self, query: str) -> str:
        slug = _slug(query)
        if self.query_param:
            return f"{self.base_url}{self.query_param}{slug}"
        if "{query}" in self.base_url:
            return self.base_url.format(query=slug)
        return f"{self.base_url}{slug}"

    def fetch(self, query: str) -> dict[str, Any]:
        url = self.build_url(query)
        text = safe_http_call(http_get_text, url, timeout=10)
        snippet = ""
        if text:
            cleaned = re.sub(r"\s+", " ", text)
            snippet = cleaned[:280]
        summary = self._build_summary(query)
        retrieval_mode = "live_preview" if text else "structured_seed"
        evidence_quality = "preview_only" if text else "seed_placeholder"
        return {
            "source_id": _source_id(self.name, query),
            "provider": self.provider,
            "database_name": self.name,
            "title": f"{self.name} evidence for {query}",
            "url": url,
            "source_type": self.source_type,
            "source_tier": self.source_tier,
            "trust_score": self.trust_score,
            "citation": f"{self.provider} search for {query}.",
            "notes": self.notes,
            "evidence_level": self.evidence_level,
            "abstract": summary,
            "evidence_snippet": snippet or summary,
            "retrieval_mode": retrieval_mode,
            "metadata": {
                "query": query,
                "resolution_status": "preview_only" if text else "placeholder",
                "evidence_quality": evidence_quality,
                "reader": {
                    "html": True,
                    "abstract": True,
                    "pdf": self.name in {"PubMed", "Europe PMC", "bioRxiv", "medRxiv", "Research Square"},
                    "tables": True,
                    "figure_captions": True,
                    "references": True,
                    "supplements": self.name in {"bioRxiv", "medRxiv", "Research Square"},
                },
            },
        }

    def fetch_many(self, query: str, max_results: int = 1) -> list[dict[str, Any]]:
        return [self.fetch(query)]

    def to_source_record(self, payload: dict[str, Any]) -> SourceRecord:
        metadata = dict(payload.get("metadata", {}) or {})
        authors = [str(item) for item in list(payload.get("authors", []) or []) if str(item).strip()]
        year = payload.get("year")
        metadata.update(
            {
                "provider": self.provider,
                "abstract": payload.get("abstract", ""),
                "evidence_snippet": payload.get("evidence_snippet", ""),
                "retrieval_mode": payload.get("retrieval_mode", "structured_seed"),
                "resolution_status": metadata.get("resolution_status", "preview_only"),
                "evidence_quality": metadata.get("evidence_quality", "preview_only"),
            }
        )
        if payload.get("doi"):
            metadata["doi"] = str(payload["doi"])
        if self.doi_prefix:
            metadata["doi_hint"] = f"{self.doi_prefix}/{re.sub(r'[^A-Za-z0-9]+', '-', str(metadata.get('query', 'query')).lower())}"
        return SourceRecord(
            source_id=str(payload["source_id"]),
            url=str(payload["url"]),
            title=str(payload["title"]),
            authors=authors or [self.provider],
            year=int(year) if year else 2026,
            source_type=self.source_type,
            trust_score=self.trust_score,
            citation=str(payload["citation"]),
            notes=str(payload["notes"]),
            source_tier=self.source_tier,
            provider=self.provider,
            database_name=self.name,
            evidence_level=self.evidence_level,
            normalized_query=str(metadata.get("query", "")),
            accessions=[str(item) for item in list(metadata.get("accessions", []) or []) if str(item).strip()],
            retrieved_at="2026-01-01T00:00:00Z",
            metadata=metadata,
        )

    def _build_summary(self, query: str) -> str:
        return (
            f"{self.name} is included as a literature discovery surface for '{query}'. "
            f"It contributes {self.source_type.replace('_', ' ')} evidence and citation metadata for grounded manuscript drafting."
        )


class PubMedConnector(LiteratureConnector):
    def fetch(self, query: str) -> dict[str, Any]:
        return self.fetch_many(query, max_results=1)[0]

    def fetch_many(self, query: str, max_results: int = 1) -> list[dict[str, Any]]:
        limit = _result_limit(max_results)
        search_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?" + urllib.parse.urlencode(
            {"db": "pubmed", "term": query, "retmax": str(limit), "retmode": "json"}
        )
        search = safe_http_call(http_get_json, search_url, timeout=10)
        ids = list(((search or {}).get("esearchresult") or {}).get("idlist") or [])
        if not ids:
            return [_placeholder_payload(self, query)]
        summary_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi?" + urllib.parse.urlencode(
            {"db": "pubmed", "id": ",".join(str(item) for item in ids[:limit]), "retmode": "json"}
        )
        summary = safe_http_call(http_get_json, summary_url, timeout=10)
        results: list[dict[str, Any]] = []
        for raw_pmid in ids[:limit]:
            pmid = str(raw_pmid)
            item = dict(((summary or {}).get("result") or {}).get(pmid) or {})
            if not item:
                continue
            results.append(
                _resolved_payload(
                    self,
                    query,
                    title=str(item.get("title") or f"PubMed record {pmid}").rstrip("."),
                    url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                    authors=[str(author.get("name")) for author in list(item.get("authors", []) or []) if isinstance(author, dict) and author.get("name")],
                    year=_extract_year(str(item.get("pubdate", "") or "")),
                    doi=_extract_doi(str(item.get("elocationid", "") or "")),
                    abstract=str(item.get("source", "") or ""),
                    accessions=[pmid],
                    record_key=pmid,
                )
            )
        return results or [_placeholder_payload(self, query)]


class EuropePmcConnector(LiteratureConnector):
    def fetch(self, query: str) -> dict[str, Any]:
        return self.fetch_many(query, max_results=1)[0]

    def fetch_many(self, query: str, max_results: int = 1) -> list[dict[str, Any]]:
        limit = _result_limit(max_results)
        url = "https://www.ebi.ac.uk/europepmc/webservices/rest/search?" + urllib.parse.urlencode(
            {"query": query, "format": "json", "pageSize": str(limit)}
        )
        payload = safe_http_call(http_get_json, url, timeout=10)
        results = list((((payload or {}).get("resultList") or {}).get("result")) or [])
        if not results:
            return [_placeholder_payload(self, query)]
        payloads: list[dict[str, Any]] = []
        for index, raw_item in enumerate(results[:limit], start=1):
            item = dict(raw_item)
            pmid = str(item.get("pmid") or "").strip()
            doi = str(item.get("doi") or "").strip() or None
            payloads.append(
                _resolved_payload(
                    self,
                    query,
                    title=str(item.get("title") or f"Europe PMC evidence for {query}"),
                    url=f"https://europepmc.org/article/MED/{pmid}" if pmid else self.build_url(query),
                    authors=_split_authors(str(item.get("authorString", "") or "")),
                    year=_extract_year(str(item.get("pubYear", "") or "")),
                    doi=doi,
                    abstract=str(item.get("abstractText") or ""),
                    accessions=[pmid] if pmid else [],
                    record_key=pmid or doi or str(index),
                )
            )
        return payloads or [_placeholder_payload(self, query)]


class CrossrefConnector(LiteratureConnector):
    def fetch(self, query: str) -> dict[str, Any]:
        return self.fetch_many(query, max_results=1)[0]

    def fetch_many(self, query: str, max_results: int = 1) -> list[dict[str, Any]]:
        limit = _result_limit(max_results)
        url = "https://api.crossref.org/works?" + urllib.parse.urlencode({"query": query, "rows": str(limit)})
        payload = safe_http_call(http_get_json, url, timeout=10)
        items = list(((payload or {}).get("message") or {}).get("items") or [])
        if not items:
            return [_placeholder_payload(self, query)]
        payloads: list[dict[str, Any]] = []
        for index, raw_item in enumerate(items[:limit], start=1):
            item = dict(raw_item)
            doi = str(item.get("DOI") or "").strip() or None
            year_parts = (((item.get("published-print") or item.get("published-online") or item.get("issued") or {}).get("date-parts")) or [[None]])[0]
            payloads.append(
                _resolved_payload(
                    self,
                    query,
                    title=str((item.get("title") or [f"Crossref evidence for {query}"])[0]),
                    url=str(item.get("URL") or (f"https://doi.org/{doi}" if doi else self.build_url(query))),
                    authors=_crossref_authors(list(item.get("author", []) or [])),
                    year=int(year_parts[0]) if year_parts and year_parts[0] else None,
                    doi=doi,
                    abstract=str(item.get("abstract") or ""),
                    record_key=doi or str(index),
                )
            )
        return payloads or [_placeholder_payload(self, query)]


class OpenAlexConnector(LiteratureConnector):
    def fetch(self, query: str) -> dict[str, Any]:
        return self.fetch_many(query, max_results=1)[0]

    def fetch_many(self, query: str, max_results: int = 1) -> list[dict[str, Any]]:
        limit = _result_limit(max_results)
        url = "https://api.openalex.org/works?" + urllib.parse.urlencode({"search": query, "per-page": str(limit)})
        payload = safe_http_call(http_get_json, url, timeout=10)
        results = list((payload or {}).get("results") or [])
        if not results:
            return [_placeholder_payload(self, query)]
        payloads: list[dict[str, Any]] = []
        for index, raw_item in enumerate(results[:limit], start=1):
            item = dict(raw_item)
            doi = str(item.get("doi") or "").replace("https://doi.org/", "").strip() or None
            record_id = str(item.get("id") or "").strip()
            payloads.append(
                _resolved_payload(
                    self,
                    query,
                    title=str(item.get("title") or f"OpenAlex evidence for {query}"),
                    url=record_id or self.build_url(query),
                    authors=_openalex_authors(list(item.get("authorships", []) or [])),
                    year=None if item.get("publication_year") is None else int(item["publication_year"]),
                    doi=doi,
                    abstract=_openalex_abstract(item.get("abstract_inverted_index")),
                    record_key=doi or record_id or str(index),
                )
            )
        return payloads or [_placeholder_payload(self, query)]


def build_literature_connectors() -> list[LiteratureConnector]:
    return [
        PubMedConnector("PubMed", "NCBI", "https://pubmed.ncbi.nlm.nih.gov/?term=", "paper", "Tier 1", 0.98, "Primary biomedical literature index.", evidence_level="peer_reviewed"),
        EuropePmcConnector("Europe PMC", "EMBL-EBI", "https://europepmc.org/search?query=", "paper", "Tier 1", 0.95, "Literature and full-text metadata index.", evidence_level="peer_reviewed"),
        CrossrefConnector("Crossref", "Crossref", "https://search.crossref.org/?q=", "website", "Tier 2", 0.84, "DOI and citation metadata resolver.", evidence_level="metadata"),
        OpenAlexConnector("OpenAlex", "OpenAlex", "https://openalex.org/works?search=", "website", "Tier 2", 0.82, "Scholarly metadata and citation graph source.", evidence_level="metadata"),
        LiteratureConnector("bioRxiv", "bioRxiv", "https://www.biorxiv.org/search/", "preprint", "Tier 2", 0.78, "Biology preprint evidence.", evidence_level="preprint"),
        LiteratureConnector("medRxiv", "medRxiv", "https://www.medrxiv.org/search/", "preprint", "Tier 2", 0.74, "Clinical preprint evidence.", evidence_level="preprint"),
        LiteratureConnector("Research Square", "Research Square", "https://www.researchsquare.com/search?query=", "preprint", "Tier 2", 0.72, "Fallback preprint and early dissemination source.", evidence_level="preprint"),
    ]


def fetch_literature_sources(query: str, *, max_results_per_connector: int = 3) -> list[SourceRecord]:
    sources: list[SourceRecord] = []
    for connector in build_literature_connectors():
        for payload in connector.fetch_many(query, max_results=max_results_per_connector):
            sources.append(connector.to_source_record(payload))
    return sources


def _placeholder_payload(connector: LiteratureConnector, query: str) -> dict[str, Any]:
    summary = connector._build_summary(query)
    return {
        "source_id": _source_id(connector.name, query),
        "provider": connector.provider,
        "database_name": connector.name,
        "title": f"{connector.name} evidence for {query}",
        "url": connector.build_url(query),
        "source_type": connector.source_type,
        "source_tier": connector.source_tier,
        "trust_score": connector.trust_score,
        "citation": f"{connector.provider} search for {query}.",
        "notes": connector.notes,
        "evidence_level": connector.evidence_level,
        "abstract": summary,
        "evidence_snippet": summary,
        "retrieval_mode": "structured_seed",
        "metadata": {
            "query": query,
            "resolution_status": "placeholder",
            "evidence_quality": "seed_placeholder",
        },
    }


def _resolved_payload(
    connector: LiteratureConnector,
    query: str,
    *,
    title: str,
    url: str,
    authors: list[str] | None = None,
    year: int | None = None,
    doi: str | None = None,
    abstract: str = "",
    accessions: list[str] | None = None,
    record_key: str | None = None,
) -> dict[str, Any]:
    snippet = re.sub(r"\s+", " ", abstract).strip()[:280] if abstract else connector._build_summary(query)
    return {
        "source_id": _source_id(connector.name, f"{query}:{record_key}") if record_key else _source_id(connector.name, query),
        "provider": connector.provider,
        "database_name": connector.name,
        "title": title,
        "url": url,
        "source_type": connector.source_type,
        "source_tier": connector.source_tier,
        "trust_score": connector.trust_score,
        "citation": f"{connector.provider} resolved record for {query}.",
        "notes": connector.notes,
        "evidence_level": connector.evidence_level,
        "abstract": abstract,
        "evidence_snippet": snippet,
        "retrieval_mode": "structured_api",
        "authors": authors or [],
        "year": year,
        "doi": doi,
        "metadata": {
            "query": query,
            "resolution_status": "resolved",
            "evidence_quality": "resolved",
            "accessions": [item for item in list(accessions or []) if item],
        },
    }


def _result_limit(max_results: int) -> int:
    try:
        value = int(max_results)
    except (TypeError, ValueError):
        value = 1
    return max(1, min(value, 10))


def _extract_year(value: str) -> int | None:
    match = re.search(r"(19|20)\d{2}", value)
    return int(match.group(0)) if match else None


def _extract_doi(value: str) -> str | None:
    match = re.search(r"10\.\d{4,9}/\S+", value)
    if not match:
        return None
    return match.group(0).rstrip(".,;)")


def _split_authors(value: str) -> list[str]:
    return [part.strip().rstrip(".") for part in re.split(r"\s*;\s*", value) if part.strip()]


def _crossref_authors(items: list[Any]) -> list[str]:
    authors: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        given = str(item.get("given") or "").strip()
        family = str(item.get("family") or "").strip()
        name = " ".join(part for part in [given, family] if part)
        if name:
            authors.append(name)
    return authors


def _openalex_authors(items: list[Any]) -> list[str]:
    authors: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        author = item.get("author") or {}
        if isinstance(author, dict) and author.get("display_name"):
            authors.append(str(author["display_name"]))
    return authors


def _openalex_abstract(index: Any) -> str:
    if not isinstance(index, dict):
        return ""
    words: list[tuple[int, str]] = []
    for word, positions in index.items():
        if not isinstance(positions, list):
            continue
        for position in positions:
            if isinstance(position, int):
                words.append((position, str(word)))
    return " ".join(word for _, word in sorted(words))
