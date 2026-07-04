from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re

from bioagent.config import AlphaMissenseSettings
from bioagent.models import MissensePrediction


REQUIRED_COLUMNS = ("uniprot_id", "protein_variant", "am_pathogenicity", "am_class")
VARIANT_PATTERN = re.compile(r"^[A-Za-z]\d+[A-Za-z]$")


class AlphaMissenseUnavailableError(RuntimeError):
    """Raised when AlphaMissense lookup is disabled or local predictions are unavailable."""


class AlphaMissenseNotFoundError(RuntimeError):
    """Raised when an accession or variant is absent from AlphaMissense."""


@dataclass
class AlphaMissenseClient:
    settings: AlphaMissenseSettings

    def available(self) -> bool:
        path = str(self.settings.predictions_path or "").strip()
        return bool(self.settings.enabled and path and Path(path).exists())

    def lookup(self, accession: str, protein_variant: str) -> MissensePrediction:
        self._ensure_available()
        normalized_accession = str(accession or "").strip().upper()
        normalized_variant = _normalize_variant(protein_variant)
        index_path = self._index_path()
        if not index_path.exists():
            self.build_index()

        index = json.loads(index_path.read_text(encoding="utf-8"))
        if normalized_accession not in index:
            raise AlphaMissenseNotFoundError(f"no AlphaMissense predictions for accession {normalized_accession}")
        offset, length = index[normalized_accession]
        columns = self._header_columns()
        with self._predictions_path().open("rb") as handle:
            handle.seek(int(offset))
            block = handle.read(int(length)).decode("utf-8")
        for raw_line in block.splitlines():
            if not raw_line.strip():
                continue
            parts = raw_line.rstrip("\n").split("\t")
            if len(parts) <= max(columns.values()):
                continue
            if parts[columns["protein_variant"]].strip().upper() != normalized_variant:
                continue
            try:
                pathogenicity = float(parts[columns["am_pathogenicity"]])
            except ValueError as exc:
                raise AlphaMissenseUnavailableError(
                    f"AlphaMissense row for {normalized_accession} {normalized_variant} has invalid am_pathogenicity."
                ) from exc
            return MissensePrediction(
                uniprot_accession=parts[columns["uniprot_id"]].strip(),
                protein_variant=normalized_variant,
                am_pathogenicity=pathogenicity,
                am_class=parts[columns["am_class"]].strip(),
                dataset_version=str(self.settings.dataset_version or ""),
                source_url=str(self.settings.source_url or ""),
            )
        raise AlphaMissenseNotFoundError(f"variant {normalized_variant} not found for {normalized_accession}")

    def build_index(self) -> str:
        self._ensure_available()
        path = self._predictions_path()
        columns = self._header_columns()
        index: dict[str, list[int]] = {}
        current_accession: str | None = None
        current_start = 0
        current_length = 0
        with path.open("rb") as handle:
            handle.readline()
            offset = handle.tell()
            while True:
                raw_line = handle.readline()
                if not raw_line:
                    break
                line_start = offset
                offset = handle.tell()
                if not raw_line.strip():
                    continue
                parts = raw_line.decode("utf-8").rstrip("\n").split("\t")
                if len(parts) <= columns["uniprot_id"]:
                    continue
                accession = parts[columns["uniprot_id"]].strip().upper()
                if not accession:
                    continue
                if current_accession is None:
                    current_accession = accession
                    current_start = line_start
                    current_length = len(raw_line)
                    continue
                if accession == current_accession:
                    current_length += len(raw_line)
                    continue
                index[current_accession] = [current_start, current_length]
                current_accession = accession
                current_start = line_start
                current_length = len(raw_line)
        if current_accession is not None:
            index[current_accession] = [current_start, current_length]
        index_path = self._index_path()
        index_path.parent.mkdir(parents=True, exist_ok=True)
        index_path.write_text(json.dumps(index, indent=2, sort_keys=True), encoding="utf-8")
        return str(index_path)

    def _ensure_available(self) -> None:
        if self.available():
            return
        raise AlphaMissenseUnavailableError(_unavailable_message(self.settings))

    def _predictions_path(self) -> Path:
        return Path(str(self.settings.predictions_path or "").strip())

    def _index_path(self) -> Path:
        configured = str(self.settings.index_path or "").strip()
        if configured:
            return Path(configured)
        return Path(str(self.settings.predictions_path or "").strip() + ".uindex.json")

    def _header_columns(self) -> dict[str, int]:
        path = self._predictions_path()
        try:
            with path.open("rb") as handle:
                header = handle.readline().decode("utf-8").strip()
        except UnicodeDecodeError as exc:
            raise AlphaMissenseUnavailableError(
                "AlphaMissense predictions_path must point to the uncompressed TSV, not the bgzip .gz file."
            ) from exc
        columns = {name: index for index, name in enumerate(header.split("\t")) if name}
        missing = [name for name in REQUIRED_COLUMNS if name not in columns]
        if missing:
            raise AlphaMissenseUnavailableError(
                "AlphaMissense predictions file is missing required column(s): " + ", ".join(missing)
            )
        return columns


def _normalize_variant(protein_variant: str) -> str:
    value = str(protein_variant or "").strip().upper()
    if not VARIANT_PATTERN.match(value):
        raise ValueError("protein_variant must use AlphaMissense short form like V2L.")
    return value


def _unavailable_message(settings: AlphaMissenseSettings) -> str:
    path = str(settings.predictions_path or "").strip()
    reason = "disabled" if not settings.enabled else "missing predictions_path" if not path else f"file not found: {path}"
    return (
        f"AlphaMissense lookup is unavailable ({reason}). Enable alphamissense.enabled, download "
        "AlphaMissense_aa_substitutions.tsv.gz from gs://dm_alphamissense/ "
        "(or https://storage.googleapis.com/dm_alphamissense/AlphaMissense_aa_substitutions.tsv.gz), "
        "decompress it to an uncompressed TSV, and set alphamissense.predictions_path to that file."
    )
