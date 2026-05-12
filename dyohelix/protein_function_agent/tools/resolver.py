from __future__ import annotations

import re
from typing import Any

from protein_function_agent.app.config import AgentConfig
from protein_function_agent.models.schemas import ToolResult, ToolSpec
from protein_function_agent.tools.base import Tool
from protein_function_agent.utils.http import request_json, request_text
from protein_function_agent.utils.labels import canonical_protein_name
from protein_function_agent.utils.parsing import parse_fasta_records


UNIPROT_BASE = "https://rest.uniprot.org/uniprotkb"
NCBI_EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
UNIPROT_ACCESSION_RE = re.compile(r"^[A-Z][A-Z0-9]{5,9}(?:-\d+)?$")


class ResolveIdentifierTool(Tool):
    spec = ToolSpec(
        name="resolve_identifier",
        description="Resolve gene/transcript/protein/nucleotide identifiers to candidate biological records.",
        input_schema={"identifier": "string", "organism_hint": "string|null"},
        output_schema={"candidate_records": "array", "resolved_ids": "array", "metadata": "object"},
    )

    def __init__(self, config: AgentConfig | None = None) -> None:
        self.config = config or AgentConfig.from_env()

    def run(self, **kwargs: Any) -> ToolResult:
        identifier = str(kwargs.get("identifier", "")).strip()
        organism_hint = kwargs.get("organism_hint")
        if not identifier:
            return ToolResult(name=self.spec.name, ok=False, content={}, error="identifier is required")
        candidates: list[dict[str, Any]] = []
        candidates.extend(self._uniprot_candidates(identifier, organism_hint))
        candidates.extend(self._ncbi_candidates(identifier))
        seen: set[tuple[str, str]] = set()
        deduped: list[dict[str, Any]] = []
        for candidate in candidates:
            key = (candidate.get("source", ""), candidate.get("primary_id", ""))
            if key in seen:
                continue
            seen.add(key)
            deduped.append(candidate)
        return ToolResult(
            name=self.spec.name,
            ok=bool(deduped),
            content={
                "candidate_records": deduped,
                "resolved_ids": [item.get("primary_id") for item in deduped if item.get("primary_id")],
                "metadata": {"identifier": identifier, "organism_hint": organism_hint},
            },
            error=None if deduped else "no candidate records found",
        )

    def _uniprot_candidates(self, identifier: str, organism_hint: str | None) -> list[dict[str, Any]]:
        candidates: list[dict[str, Any]] = []
        if UNIPROT_ACCESSION_RE.match(identifier):
            try:
                data = request_json(f"{UNIPROT_BASE}/{identifier}.json", config=self.config)
                candidates.append(_parse_uniprot_record(data, rank=1, query=identifier))
            except Exception:
                pass
        query = identifier
        if organism_hint:
            query = f"{identifier} AND {organism_hint}"
        try:
            data = request_json(
                f"{UNIPROT_BASE}/search",
                params={"query": query, "format": "json", "size": 5},
                config=self.config,
            )
        except Exception:
            return candidates
        for index, record in enumerate(data.get("results", []), start=1):
            parsed = _parse_uniprot_record(record, rank=index, query=query)
            if parsed:
                candidates.append(parsed)
        return candidates

    def _ncbi_candidates(self, identifier: str) -> list[dict[str, Any]]:
        candidates: list[dict[str, Any]] = []
        for database in ("protein", "nuccore"):
            ids = self._ncbi_search(database, identifier)
            if not ids:
                continue
            fasta_records = self._ncbi_fetch_fasta(database, ids[:3])
            for rank, (header, sequence) in enumerate(fasta_records, start=1):
                accession = _accession_from_fasta_header(header or ids[rank - 1])
                candidates.append(
                    {
                        "source": f"NCBI {database}",
                        "primary_id": accession,
                        "name": header,
                        "organism": _organism_from_fasta_header(header),
                        "symbol": None,
                        "sequence_type": "protein" if database == "protein" else "dna",
                        "protein_sequence": sequence if database == "protein" else None,
                        "nucleotide_sequence": sequence if database == "nuccore" else None,
                        "type": "protein" if database == "protein" else "transcript",
                        "coding_status": "coding" if database == "protein" else "uncertain",
                        "rank": rank,
                        "query": identifier,
                    }
                )
        return candidates

    def _ncbi_search(self, database: str, term: str) -> list[str]:
        params: dict[str, Any] = {
            "db": database,
            "term": term,
            "retmode": "json",
            "retmax": 5,
            "tool": self.config.ncbi_tool,
            "email": self.config.ncbi_email,
            "api_key": self.config.ncbi_api_key,
        }
        try:
            data = request_json(f"{NCBI_EUTILS}/esearch.fcgi", params=params, config=self.config)
        except Exception:
            return []
        return list(data.get("esearchresult", {}).get("idlist", []))

    def _ncbi_fetch_fasta(self, database: str, ids: list[str]) -> list[tuple[str | None, str]]:
        if not ids:
            return []
        params = {
            "db": database,
            "id": ",".join(ids),
            "rettype": "fasta",
            "retmode": "text",
            "tool": self.config.ncbi_tool,
            "email": self.config.ncbi_email,
            "api_key": self.config.ncbi_api_key,
        }
        try:
            text = request_text(f"{NCBI_EUTILS}/efetch.fcgi", params=params, config=self.config)
        except Exception:
            return []
        return parse_fasta_records(text)


def _parse_uniprot_record(record: dict[str, Any], rank: int, query: str) -> dict[str, Any]:
    accession = record.get("primaryAccession")
    sequence = record.get("sequence", {}).get("value")
    name = _uniprot_protein_name(record)
    genes = record.get("genes") or []
    symbol = None
    if genes:
        symbol = (
            genes[0].get("geneName", {}).get("value")
            or (genes[0].get("synonyms") or [{}])[0].get("value")
        )
    reviewed = record.get("entryType", "").lower().find("reviewed") >= 0
    return {
        "source": "UniProtKB",
        "primary_id": accession,
        "name": canonical_protein_name(name),
        "organism": record.get("organism", {}).get("scientificName"),
        "symbol": symbol,
        "sequence_type": "protein",
        "protein_sequence": sequence,
        "nucleotide_sequence": None,
        "type": "protein",
        "coding_status": "coding",
        "rank": rank,
        "query": query,
        "reviewed": reviewed,
        "taxon_id": record.get("organism", {}).get("taxonId"),
        "function_comments": _uniprot_comments(record, "FUNCTION"),
        "keywords": [item.get("name") for item in record.get("keywords", []) if item.get("name")],
        "go_terms": _uniprot_go_terms(record),
    }


def _uniprot_protein_name(record: dict[str, Any]) -> str | None:
    description = record.get("proteinDescription", {})
    recommended = description.get("recommendedName", {})
    full = recommended.get("fullName", {})
    if full.get("value"):
        return full["value"]
    submission_names = description.get("submissionNames") or []
    if submission_names:
        return submission_names[0].get("fullName", {}).get("value")
    return None


def _uniprot_comments(record: dict[str, Any], comment_type: str) -> list[str]:
    comments: list[str] = []
    for comment in record.get("comments", []) or []:
        if comment.get("commentType") != comment_type:
            continue
        for text_item in comment.get("texts", []) or []:
            value = text_item.get("value")
            if value:
                comments.append(value)
    return comments


def _uniprot_go_terms(record: dict[str, Any]) -> list[dict[str, Any]]:
    terms: list[dict[str, Any]] = []
    for xref in record.get("uniProtKBCrossReferences", []) or []:
        if xref.get("database") != "GO":
            continue
        properties = {
            prop.get("key"): prop.get("value")
            for prop in xref.get("properties", []) or []
            if prop.get("key")
        }
        terms.append({"id": xref.get("id"), "term": properties.get("GoTerm"), "evidence": properties.get("GoEvidenceType")})
    return terms


def _accession_from_fasta_header(header: str) -> str:
    token = header.split()[0]
    if "|" in token:
        pieces = [piece for piece in token.split("|") if piece]
        if len(pieces) >= 2:
            return pieces[1]
    return token


def _organism_from_fasta_header(header: str | None) -> str | None:
    if not header:
        return None
    match = re.search(r"\[([^\]]+)\]\s*$", header)
    return match.group(1) if match else None
