from __future__ import annotations

from dataclasses import dataclass
import urllib.parse
import xml.etree.ElementTree as ET

from bioagent.models import SequenceRecord, SequenceType
from bioagent.pipeline.input_parser import IdentifierKind, classify_identifier_kind, detect_sequence_type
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
            annotations=_header_annotations(header),
            metadata={"database": db},
        )

    def _esummary(self, db: str, identifier: str) -> dict[str, object] | None:
        query = {
            "db": db,
            "id": identifier,
            "retmode": "xml",
        }
        if self.email:
            query["email"] = self.email
        url = f"{self.base_url}/esummary.fcgi?{urllib.parse.urlencode(query)}"
        response = safe_http_call(http_get_text, url, timeout=self.timeout_seconds)
        if not response:
            return None
        root = ET.fromstring(response)
        docsum = root.find(".//DocSum")
        if docsum is None:
            return None
        payload: dict[str, object] = {}
        for item in docsum.findall("Item"):
            name = item.attrib.get("Name")
            if not name:
                continue
            if item.attrib.get("Type") == "List":
                payload[name] = [child.text or "" for child in item.findall("Item")]
            else:
                payload[name] = item.text or ""
        return payload

    def fetch_accession(self, accession: str) -> SequenceRecord | None:
        identifier_kind = classify_identifier_kind(accession)
        if identifier_kind in {IdentifierKind.ENSEMBL_GENE, IdentifierKind.ENSEMBL_TRANSCRIPT, IdentifierKind.ENSEMBL_PROTEIN, IdentifierKind.FREE_TEXT}:
            return None
        if identifier_kind == IdentifierKind.UNIPROT_PROTEIN:
            return None
        if identifier_kind == IdentifierKind.REFSEQ_PROTEIN:
            record = self._efetch_fasta("protein", accession)
            if record:
                return record
        if identifier_kind == IdentifierKind.REFSEQ_NUCLEOTIDE:
            record = self._efetch_fasta("nuccore", accession)
            if record:
                return record
        for database in ("protein", "nuccore"):
            record = self._efetch_fasta(database, accession)
            if record:
                return record
        return None

    def fetch_gene_symbol(self, gene_symbol: str, organism: str = "Homo_sapiens") -> SequenceRecord | None:
        gene_metadata = self._fetch_gene_metadata(gene_symbol, organism)
        terms = [
            ("protein", f'{gene_symbol}[Gene Name] AND "{organism}"[Organism]'),
            ("nuccore", f'{gene_symbol}[Gene Name] AND "{organism}"[Organism]'),
        ]
        for database, term in terms:
            ids = self._esearch(database, term, retmax=10)
            if not ids:
                continue
            best_record: SequenceRecord | None = None
            best_score: tuple[int, int] | None = None
            for candidate_id in ids:
                record = self._efetch_fasta(database, candidate_id)
                if not record:
                    continue
                record.organism = organism.replace("_", " ")
                record.annotations["gene_symbol"] = gene_symbol
                if gene_metadata:
                    record.annotations.update(gene_metadata["annotations"])
                    record.metadata["gene_metadata"] = gene_metadata["metadata"]
                score = _gene_symbol_candidate_score(record)
                if best_score is None or score > best_score:
                    best_record = record
                    best_score = score
            if best_record:
                return best_record
        return None

    def _fetch_gene_metadata(self, gene_symbol: str, organism: str) -> dict[str, object] | None:
        term = f'{gene_symbol}[Gene Name] AND "{organism}"[Organism]'
        ids = self._esearch("gene", term, retmax=1)
        if not ids:
            return None
        summary = self._esummary("gene", ids[0])
        if not summary:
            return None
        aliases = []
        raw_aliases = str(summary.get("OtherAliases", "") or "")
        if raw_aliases:
            aliases = [item.strip() for item in raw_aliases.split(",") if item.strip()]
        description = str(summary.get("Description", "") or "")
        summary_text = str(summary.get("Summary", "") or "")
        name = str(summary.get("Name", gene_symbol) or gene_symbol)
        return {
            "annotations": {
                "gene_symbol": name,
                "protein_name": description or None,
                "aliases": aliases,
                "entity_summary": summary_text or None,
            },
            "metadata": {
                "gene_id": ids[0],
                "summary": summary_text or None,
                "description": description or None,
                "aliases": aliases,
            },
        }


def _gene_symbol_candidate_score(record: SequenceRecord) -> tuple[int, int]:
    header = str(record.annotations.get("header", "")).lower() if isinstance(record.annotations, dict) else ""
    partial_penalty = 0 if "partial" not in header else -1
    return (partial_penalty, len(record.sequence or ""))


def _header_annotations(header: str | None) -> dict[str, object]:
    if not header:
        return {"header": header}
    annotations: dict[str, object] = {"header": header}
    protein_name = header
    if " RecName: Full=" in header:
        protein_name = header.split(" RecName: Full=", 1)[1].split(";", 1)[0].strip()
    elif "[" in header:
        protein_name = header.rsplit("[", 1)[0].strip()
        if " " in protein_name:
            protein_name = protein_name.split(" ", 1)[1].strip()
    annotations["protein_name"] = protein_name or None
    gene_match = header.rfind("(")
    if gene_match != -1 and ")" in header[gene_match:]:
        gene_symbol = header[gene_match + 1 : header.find(")", gene_match)].strip()
        if gene_symbol and len(gene_symbol) <= 16 and " " not in gene_symbol:
            annotations["gene_symbol"] = gene_symbol
    return annotations
