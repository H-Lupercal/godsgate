from __future__ import annotations

from dataclasses import dataclass
import urllib.parse
import xml.etree.ElementTree as ET

from bioagent.models import SequenceRecord, SequenceType
from bioagent.pipeline.input_parser import detect_sequence_type
from bioagent.utils import http_get_text, parse_fasta_text, safe_http_call


@dataclass
class NCBIClient:
    timeout_seconds: int = 20
    email: str | None = None
    base_url: str = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"

    def _esearch(self, db: str, term: str, retmax: int = 5) -> list[str]:
        query = {
            "db": db,
            "term": term,
            "retmax": str(retmax),
            "retmode": "xml",
        }
        if self.email:
            query["email"] = self.email
        url = f"{self.base_url}/esearch.fcgi?{urllib.parse.urlencode(query)}"
        response = safe_http_call(http_get_text, url, timeout=self.timeout_seconds)
        if not response:
            return []
        root = ET.fromstring(response)
        return [node.text for node in root.findall(".//IdList/Id") if node.text]

    def _efetch_fasta(self, db: str, identifier: str) -> SequenceRecord | None:
        query = {
            "db": db,
            "id": identifier,
            "rettype": "fasta",
            "retmode": "text",
        }
        if self.email:
            query["email"] = self.email
        url = f"{self.base_url}/efetch.fcgi?{urllib.parse.urlencode(query)}"
        response = safe_http_call(http_get_text, url, timeout=self.timeout_seconds)
        if not response:
            return None
        header, sequence = parse_fasta_text(response)
        if not sequence:
            return None
        sequence_type = detect_sequence_type(sequence)
        return SequenceRecord(
            identifier=identifier,
            sequence=sequence,
            sequence_type=sequence_type,
            source="NCBI",
            annotations={"header": header},
            metadata={"database": db},
        )

    def fetch_accession(self, accession: str) -> SequenceRecord | None:
        for database in ("protein", "nuccore"):
            record = self._efetch_fasta(database, accession)
            if record:
                return record
        return None

    def fetch_gene_symbol(self, gene_symbol: str, organism: str = "Homo_sapiens") -> SequenceRecord | None:
        terms = [
            ("protein", f'{gene_symbol}[Gene Name] AND "{organism}"[Organism]'),
            ("nuccore", f'{gene_symbol}[Gene Name] AND "{organism}"[Organism]'),
        ]
        for database, term in terms:
            ids = self._esearch(database, term)
            if not ids:
                continue
            record = self._efetch_fasta(database, ids[0])
            if record:
                record.organism = organism.replace("_", " ")
                record.annotations["gene_symbol"] = gene_symbol
                return record
        return None

