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
        record = self._record_from_lookup_payload(payload, organism=organism)
        if record is None:
            return None
        record.annotations["gene_symbol"] = gene_symbol
        return record

    def fetch_accession(self, accession: str) -> SequenceRecord | None:
        normalized = accession.strip().upper()
        if not normalized.startswith(("ENSG", "ENST", "ENSP")):
            return None
        lookup_url = f"{self.base_url}/lookup/id/{urllib.parse.quote(accession)}?expand=1"
        payload = safe_http_call(http_get_json, lookup_url, timeout=self.timeout_seconds, headers=self._headers())
        if payload is None and normalized.startswith("ENSP"):
            lookup_url = f"{self.base_url}/lookup/id/{urllib.parse.quote(accession)}"
            payload = safe_http_call(http_get_json, lookup_url, timeout=self.timeout_seconds, headers=self._headers())
        if not payload or "id" not in payload:
            return None
        if normalized.startswith("ENSP"):
            payload = self._enrich_translation_payload(payload)
        return self._record_from_lookup_payload(payload)

    def _record_from_lookup_payload(self, payload: dict[str, object], organism: str | None = None) -> SequenceRecord | None:
        object_type = str(payload.get("object_type", "")).lower()
        if object_type == "gene":
            protein_id = self._canonical_protein_id(payload)
            if protein_id:
                return self._fetch_sequence_record(
                    protein_id,
                    sequence_type="protein",
                    source_payload=payload,
                    annotations={
                        "display_name": payload.get("display_name"),
                        "gene_symbol": payload.get("display_name"),
                        "canonical_transcript": payload.get("canonical_transcript"),
                        "object_type": payload.get("object_type"),
                    },
                    organism=organism,
                )
            return self._fetch_sequence_record(
                str(payload["id"]),
                sequence_type="genomic",
                source_payload=payload,
                annotations={"display_name": payload.get("display_name"), "gene_symbol": payload.get("display_name"), "object_type": payload.get("object_type")},
                organism=organism,
            )
        if object_type == "transcript":
            translation = payload.get("Translation") or {}
            protein_id = translation.get("id") if isinstance(translation, dict) else None
            if protein_id:
                return self._fetch_sequence_record(
                    str(protein_id),
                    sequence_type="protein",
                    source_payload=payload,
                    annotations={
                        "display_name": payload.get("display_name"),
                        "gene_symbol": _gene_symbol_from_display_name(payload.get("display_name")),
                        "canonical_transcript": payload.get("id"),
                        "object_type": payload.get("object_type"),
                    },
                    organism=organism,
                )
            return self._fetch_sequence_record(
                str(payload["id"]),
                sequence_type="cdna",
                source_payload=payload,
                annotations={
                    "display_name": payload.get("display_name"),
                    "gene_symbol": _gene_symbol_from_display_name(payload.get("display_name")),
                    "object_type": payload.get("object_type"),
                },
                organism=organism,
            )
        if object_type == "translation":
            return self._fetch_sequence_record(
                str(payload["id"]),
                sequence_type="protein",
                source_payload=payload,
                annotations={
                    "display_name": payload.get("display_name"),
                    "gene_symbol": _gene_symbol_from_display_name(payload.get("display_name")),
                    "canonical_transcript": payload.get("Parent"),
                    "object_type": payload.get("object_type"),
                },
                organism=organism,
            )
        return self._fetch_sequence_record(
            str(payload["id"]),
            sequence_type="genomic",
            source_payload=payload,
            annotations={"display_name": payload.get("display_name"), "gene_symbol": payload.get("display_name"), "object_type": payload.get("object_type")},
            organism=organism,
        )

    def _enrich_translation_payload(self, payload: dict[str, object]) -> dict[str, object]:
        parent = str(payload.get("Parent", "") or "").strip()
        if not parent:
            return payload
        lookup_url = f"{self.base_url}/lookup/id/{urllib.parse.quote(parent)}?expand=1"
        parent_payload = safe_http_call(http_get_json, lookup_url, timeout=self.timeout_seconds, headers=self._headers())
        if not parent_payload or "id" not in parent_payload:
            return payload
        enriched = dict(payload)
        if not enriched.get("display_name") and parent_payload.get("display_name"):
            enriched["display_name"] = parent_payload.get("display_name")
        enriched.setdefault("Parent_lookup", parent_payload)
        return enriched

    def _canonical_protein_id(self, payload: dict[str, object]) -> str | None:
        canonical = str(payload.get("canonical_transcript", "") or "").split(".", 1)[0]
        transcripts = payload.get("Transcript") or []
        if not isinstance(transcripts, list):
            return None
        for transcript in transcripts:
            if not isinstance(transcript, dict):
                continue
            transcript_id = str(transcript.get("id", "")).split(".", 1)[0]
            if canonical and transcript_id != canonical:
                continue
            translation = transcript.get("Translation") or {}
            if isinstance(translation, dict) and translation.get("id"):
                return str(translation["id"])
        for transcript in transcripts:
            if not isinstance(transcript, dict):
                continue
            translation = transcript.get("Translation") or {}
            if isinstance(translation, dict) and translation.get("id"):
                return str(translation["id"])
        return None

    def _fetch_sequence_record(
        self,
        identifier: str,
        *,
        sequence_type: str,
        source_payload: dict[str, object],
        annotations: dict[str, object],
        organism: str | None = None,
    ) -> SequenceRecord | None:
        sequence_url = f"{self.base_url}/sequence/id/{urllib.parse.quote(identifier)}?type={urllib.parse.quote(sequence_type)}"
        sequence_payload = safe_http_call(http_get_json, sequence_url, timeout=self.timeout_seconds, headers=self._headers())
        if not sequence_payload or "seq" not in sequence_payload:
            return None
        sequence = str(sequence_payload["seq"])
        record_annotations = dict(annotations)
        record_annotations["sequence_request_type"] = sequence_type
        organism_name = organism.replace("_", " ") if organism else source_payload.get("species")
        return SequenceRecord(
            identifier=identifier,
            sequence=sequence,
            sequence_type=detect_sequence_type(sequence),
            organism=str(organism_name).replace("_", " ") if organism_name else None,
            source="Ensembl",
            annotations=record_annotations,
            metadata=dict(source_payload),
        )


def _gene_symbol_from_display_name(display_name: object) -> str | None:
    text = str(display_name or "").strip()
    if not text:
        return None
    candidate = text
    if "-" in text:
        prefix, suffix = text.rsplit("-", 1)
        if suffix.isdigit():
            candidate = prefix.strip()
    if candidate and " " not in candidate and len(candidate) <= 24:
        return candidate
    return None
