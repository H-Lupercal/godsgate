from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import json
import re

from bioagent.models import SequenceRecord, SequenceType, to_jsonable
from bioagent.pipeline.input_parser import detect_sequence_type
from bioagent.utils import parse_fasta_text


def _safe_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", value.strip())


@dataclass
class LocalMirrorClient:
    root: str

    def fetch_accession(self, accession: str) -> SequenceRecord | None:
        for path in self._accession_paths(accession):
            record = self._load_record(path, identifier=accession, source="local_mirror")
            if record:
                return record
        return None

    def fetch_gene_symbol(self, gene_symbol: str, organism: str = "Homo_sapiens") -> SequenceRecord | None:
        for path in self._gene_symbol_paths(gene_symbol, organism):
            record = self._load_record(path, identifier=gene_symbol, source="local_mirror")
            if record:
                record.organism = organism.replace("_", " ")
                record.annotations["gene_symbol"] = gene_symbol
                return record
        return None

    def store_accession(self, accession: str, record: SequenceRecord) -> None:
        self._write_record(self._accession_paths(accession)[0], record, overwrite=True)

    def store_gene_symbol(self, gene_symbol: str, organism: str, record: SequenceRecord) -> None:
        self._write_record(self._gene_symbol_paths(gene_symbol, organism)[0], record, overwrite=True)

    def store_accession_snapshot(self, accession: str, record: SequenceRecord) -> None:
        self._write_record(self._accession_paths(accession)[0], record, overwrite=False)

    def store_gene_symbol_snapshot(self, gene_symbol: str, organism: str, record: SequenceRecord) -> None:
        self._write_record(self._gene_symbol_paths(gene_symbol, organism)[0], record, overwrite=False)

    def _load_record(self, path: Path, identifier: str, source: str) -> SequenceRecord | None:
        json_path = path.with_suffix(".json")
        if json_path.exists():
            payload = json.loads(json_path.read_text(encoding="utf-8"))
            sequence_type_name = str(payload.get("sequence_type", "UNKNOWN"))
            sequence_type = SequenceType[sequence_type_name] if sequence_type_name in SequenceType.__members__ else detect_sequence_type(str(payload.get("sequence", "")))
            annotations = dict(payload.get("annotations", {}))
            if annotations.get("header") and "protein_name" not in annotations:
                annotations["protein_name"] = _protein_name_from_header(str(annotations.get("header")))
            annotations["local_path"] = str(path)
            metadata = dict(payload.get("metadata", {}) or {})
            if "cached_at" not in metadata:
                metadata["cached_at"] = _mtime_iso(json_path)
            if "cache_source" not in metadata:
                metadata["cache_source"] = payload.get("source", payload.get("metadata", {}).get("database", "unknown"))
            return SequenceRecord(
                identifier=str(payload.get("identifier", identifier)),
                sequence=str(payload.get("sequence", "")),
                sequence_type=sequence_type,
                organism=payload.get("organism"),
                source=source,
                annotations=annotations,
                metadata=metadata,
            )
        if not path.exists():
            return None
        header, sequence = parse_fasta_text(path.read_text(encoding="utf-8"))
        if not sequence:
            return None
        return SequenceRecord(
            identifier=identifier,
            sequence=sequence,
            sequence_type=detect_sequence_type(sequence),
            source=source,
            annotations={"local_path": str(path), "header": header, "protein_name": _protein_name_from_header(header or "")},
        )

    def _write_record(self, path: Path, record: SequenceRecord, overwrite: bool) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not overwrite and (path.exists() or path.with_suffix(".json").exists()):
            return
        header = record.identifier
        if record.organism:
            header = f"{header} {record.organism}"
        path.write_text(f">{header}\n{record.sequence}\n", encoding="utf-8")
        # ensure basic cache provenance exists
        enriched = SequenceRecord(
            identifier=record.identifier,
            sequence=record.sequence,
            sequence_type=record.sequence_type,
            organism=record.organism,
            source=record.source,
            annotations=dict(record.annotations or {}),
            metadata=dict(record.metadata or {}),
        )
        enriched.metadata.setdefault("cached_at", datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"))
        enriched.metadata.setdefault("cache_source", record.source)
        json_payload = to_jsonable(enriched)
        json_payload["cached_format"] = "sequence_record"
        path.with_suffix(".json").write_text(json.dumps(json_payload, indent=2), encoding="utf-8")

    def _accession_paths(self, accession: str) -> list[Path]:
        safe_accession = _safe_name(accession)
        root = Path(self.root) / "accessions"
        return [root / f"{safe_accession}{suffix}" for suffix in (".fasta", ".fa", ".faa", ".fna", ".txt")]

    def _gene_symbol_paths(self, gene_symbol: str, organism: str) -> list[Path]:
        safe_symbol = _safe_name(gene_symbol)
        safe_organism = _safe_name(organism.replace(" ", "_"))
        root = Path(self.root) / "gene_symbols"
        directories = [root / safe_organism, root / safe_organism.lower(), root]
        paths: list[Path] = []
        for directory in directories:
            for suffix in (".fasta", ".fa", ".faa", ".fna", ".txt"):
                paths.append(directory / f"{safe_symbol}{suffix}")
                paths.append(directory / f"{safe_symbol.lower()}{suffix}")
                paths.append(directory / f"{safe_symbol.upper()}{suffix}")
        return paths


def _mtime_iso(path: Path) -> str:
    ts = path.stat().st_mtime
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _protein_name_from_header(header: str) -> str | None:
    if not header:
        return None
    if " RecName: Full=" in header:
        return header.split(" RecName: Full=", 1)[1].split(";", 1)[0].strip() or None
    trimmed = header.rsplit("[", 1)[0].strip()
    if " " in trimmed:
        trimmed = trimmed.split(" ", 1)[1].strip()
    return trimmed or None
