from __future__ import annotations

from dataclasses import dataclass
import urllib.parse

from bioagent.models import SequenceRecord
from bioagent.pipeline.input_parser import detect_sequence_type
from bioagent.utils import http_get_json, safe_http_call


@dataclass
class UniProtClient:
    timeout_seconds: int = 20
    base_url: str = "https://rest.uniprot.org"

    def fetch_gene_symbol(self, gene_symbol: str, organism: str = "Homo_sapiens") -> SequenceRecord | None:
        query = f"gene_exact:{gene_symbol} AND organism_name:{organism.replace('_', ' ')}"
        url = (
            f"{self.base_url}/uniprotkb/search?"
            f"{urllib.parse.urlencode({'query': query, 'size': 1, 'format': 'json'})}"
        )
        payload = safe_http_call(http_get_json, url, timeout=self.timeout_seconds)
        results = payload.get("results", []) if payload else []
        if not results:
            return None
        return self._record_from_result(results[0], gene_symbol)

    def fetch_accession(self, accession: str) -> SequenceRecord | None:
        normalized = accession.strip().upper()
        if not normalized or "." in normalized:
            return None
        url = f"{self.base_url}/uniprotkb/{urllib.parse.quote(accession)}.json"
        payload = safe_http_call(http_get_json, url, timeout=self.timeout_seconds)
        if not payload:
            return None
        return self._record_from_result(payload)

    def _record_from_result(self, payload: dict, gene_symbol: str | None = None) -> SequenceRecord | None:
        sequence = payload.get("sequence", {}).get("value")
        if not sequence:
            return None
        organism = payload.get("organism", {}).get("scientificName")
        accession = payload.get("primaryAccession", payload.get("uniProtkbId", "uniprot_record"))
        protein_name = (
            payload.get("proteinDescription", {})
            .get("recommendedName", {})
            .get("fullName", {})
            .get("value")
        )
        gene_names = payload.get("genes", []) or []
        aliases: list[str] = []
        for item in gene_names:
            if not isinstance(item, dict):
                continue
            primary = item.get("geneName", {})
            synonyms = item.get("synonyms", []) or []
            if isinstance(primary, dict) and primary.get("value"):
                aliases.append(str(primary["value"]))
            for synonym in synonyms:
                if isinstance(synonym, dict) and synonym.get("value"):
                    aliases.append(str(synonym["value"]))
        return SequenceRecord(
            identifier=accession,
            sequence=sequence,
            sequence_type=detect_sequence_type(sequence),
            organism=organism,
            source="UniProt",
            annotations={
                "gene_symbol": gene_symbol,
                "protein_name": protein_name,
                "aliases": aliases,
                "reviewed": payload.get("entryType") == "UniProtKB reviewed (Swiss-Prot)",
            },
            metadata=payload,
        )
