from __future__ import annotations

from dataclasses import dataclass
import urllib.parse

from bioagent.models import SequenceRecord
from bioagent.pipeline.input_parser import detect_sequence_type
from bioagent.utils import http_get_json, safe_http_call


@dataclass
class EnsemblClient:
    timeout_seconds: int = 20
    base_url: str = "https://rest.ensembl.org"

    def _headers(self) -> dict[str, str]:
        return {"Content-Type": "application/json", "Accept": "application/json"}

    def fetch_gene_symbol(self, gene_symbol: str, organism: str = "Homo_sapiens") -> SequenceRecord | None:
        lookup_url = f"{self.base_url}/lookup/symbol/{urllib.parse.quote(organism)}/{urllib.parse.quote(gene_symbol)}?expand=1"
        payload = safe_http_call(http_get_json, lookup_url, timeout=self.timeout_seconds, headers=self._headers())
        if not payload or "id" not in payload:
            return None
        sequence_url = f"{self.base_url}/sequence/id/{payload['id']}?type=genomic"
        sequence_payload = safe_http_call(http_get_json, sequence_url, timeout=self.timeout_seconds, headers=self._headers())
        if not sequence_payload or "seq" not in sequence_payload:
            return None
        sequence = sequence_payload["seq"]
        return SequenceRecord(
            identifier=payload["id"],
            sequence=sequence,
            sequence_type=detect_sequence_type(sequence),
            organism=organism.replace("_", " "),
            source="Ensembl",
            annotations={"gene_symbol": gene_symbol},
            metadata=payload,
        )

    def fetch_accession(self, accession: str) -> SequenceRecord | None:
        lookup_url = f"{self.base_url}/lookup/id/{urllib.parse.quote(accession)}?expand=1"
        payload = safe_http_call(http_get_json, lookup_url, timeout=self.timeout_seconds, headers=self._headers())
        if not payload or "id" not in payload:
            return None
        sequence_url = f"{self.base_url}/sequence/id/{payload['id']}?type=genomic"
        sequence_payload = safe_http_call(http_get_json, sequence_url, timeout=self.timeout_seconds, headers=self._headers())
        if not sequence_payload or "seq" not in sequence_payload:
            return None
        sequence = sequence_payload["seq"]
        return SequenceRecord(
            identifier=payload["id"],
            sequence=sequence,
            sequence_type=detect_sequence_type(sequence),
            source="Ensembl",
            annotations={"display_name": payload.get("display_name")},
            metadata=payload,
        )

