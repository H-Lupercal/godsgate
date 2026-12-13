from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import re
from typing import Any

from bioagent.config import AlphaMissenseSettings
from bioagent.integrations.modal_gateway import ModalGatewayClient
from bioagent.integrations.model_service import ModelBlocker, ModelServiceRequestError
from bioagent.models import MissensePrediction


REQUIRED_COLUMNS = ("uniprot_id", "protein_variant", "am_pathogenicity", "am_class")
VALID_CLASSES = frozenset({"likely_benign", "likely_pathogenic", "ambiguous"})
INDEX_SCHEMA_VERSION = 1
VARIANT_PATTERN = re.compile(r"^[A-Za-z]\d+[A-Za-z]$")


class AlphaMissenseUnavailableError(RuntimeError):
    """Raised when AlphaMissense lookup is disabled or local predictions are unavailable."""


class AlphaMissenseNotFoundError(RuntimeError):
    """Raised when an accession or variant is absent from AlphaMissense."""


@dataclass(frozen=True)
class _HeaderInfo:
    columns: dict[str, int]
    header_sha256: str
    data_offset: int


@dataclass
class AlphaMissenseClient:
    settings: AlphaMissenseSettings
    gateway: ModalGatewayClient | None = None

    def available(self) -> bool:
        path = str(self.settings.predictions_path or "").strip()
        return bool(self.settings.enabled and path and Path(path).is_file())

    def status(self) -> dict[str, object]:
        """Return a bounded dataset check suitable for normal doctor runs."""

        path_text = str(self.settings.predictions_path or "").strip()
        path = Path(path_text) if path_text else None
        payload: dict[str, object] = {
            "configured_path": path_text,
            "exists": bool(path and path.is_file()),
            "uncompressed": False,
            "schema_valid": False,
            "index_valid": False,
            "dataset_version": self._dataset_version(path) if path and path.is_file() else str(self.settings.dataset_version or ""),
            "file_size": path.stat().st_size if path and path.is_file() else 0,
            "source_url": str(self.settings.source_url or ""),
            "license": str(self.settings.license or ""),
        }
        if not path or not path.is_file():
            return payload
        try:
            with path.open("rb") as handle:
                payload["uncompressed"] = handle.read(2) != b"\x1f\x8b"
        except OSError as exc:
            payload["detail"] = f"AlphaMissense predictions file could not be read: {exc}."
            return payload
        if not payload["uncompressed"]:
            payload["detail"] = "AlphaMissense predictions_path must point to the uncompressed TSV, not the .gz file."
            return payload
        try:
            header = self._header_info()
        except AlphaMissenseUnavailableError as exc:
            payload["detail"] = str(exc)
            return payload
        payload["schema_valid"] = True
        envelope = self._load_index()
        payload["index_valid"] = bool(envelope and self._index_is_current(envelope, header))
        if envelope and isinstance(envelope.get("dataset_version"), str):
            payload["indexed_dataset_version"] = envelope["dataset_version"]
        return payload

    def lookup(self, accession: str, protein_variant: str) -> MissensePrediction:
        if self.gateway is not None:
            normalized_accession = str(accession or "").strip().upper()
            normalized_variant = _normalize_variant(protein_variant)
            payload = self.gateway.execute(
                "alphamissense",
                {
                    "accession": normalized_accession,
                    "protein_variant": normalized_variant,
                },
            )
            try:
                returned_accession = str(payload["uniprot_accession"]).strip().upper()
                returned_variant = _normalize_variant(str(payload["protein_variant"]))
                pathogenicity = float(payload["am_pathogenicity"])
                am_class = str(payload["am_class"]).strip().lower()
            except (KeyError, TypeError, ValueError) as exc:
                raise ModelServiceRequestError(
                    "Hosted AlphaMissense response schema changed.",
                    blocker=ModelBlocker.RESPONSE_SCHEMA_CHANGED.value,
                ) from exc
            if (
                returned_accession != normalized_accession
                or returned_variant != normalized_variant
                or not math.isfinite(pathogenicity)
                or not 0.0 <= pathogenicity <= 1.0
                or am_class not in VALID_CLASSES
            ):
                raise ModelServiceRequestError(
                    "Hosted AlphaMissense response did not match the request or valid score bounds.",
                    blocker=ModelBlocker.OUTPUT_INVALID.value,
                )
            return MissensePrediction(
                uniprot_accession=returned_accession,
                protein_variant=returned_variant,
                am_pathogenicity=pathogenicity,
                am_class=am_class,
                dataset_version=str(payload.get("dataset_version") or ""),
                source_url=str(payload.get("source_url") or self.settings.source_url),
            )
        self._ensure_available()
        normalized_accession = str(accession or "").strip().upper()
        normalized_variant = _normalize_variant(protein_variant)
        header = self._header_info()
        envelope = self._load_index()
        if envelope is None or not self._index_is_current(envelope, header):
            self.build_index()
            envelope = self._load_index()
        if envelope is None or not self._index_is_current(envelope, header):
            raise AlphaMissenseUnavailableError("AlphaMissense index could not be built or validated.")
        accessions = envelope["accessions"]
        if normalized_accession not in accessions:
            raise AlphaMissenseNotFoundError(f"no AlphaMissense predictions for accession {normalized_accession}")
        block = accessions[normalized_accession]
        if (
            not isinstance(block, list)
            or len(block) != 2
            or not all(isinstance(value, int) and value >= 0 for value in block)
        ):
            raise AlphaMissenseUnavailableError(
                f"AlphaMissense index block for {normalized_accession} is invalid; rebuild the index."
            )
        offset, length = block
        columns = header.columns
        with self._predictions_path().open("rb") as handle:
            handle.seek(int(offset))
            try:
                block = handle.read(int(length)).decode("utf-8")
            except UnicodeDecodeError as exc:
                raise AlphaMissenseUnavailableError("AlphaMissense indexed rows are not valid UTF-8.") from exc
        for raw_line in block.splitlines():
            if not raw_line.strip():
                continue
            parts = raw_line.rstrip("\n").split("\t")
            if len(parts) <= max(columns.values()):
                continue
            if parts[columns["protein_variant"]].strip().upper() != normalized_variant:
                continue
            pathogenicity, am_class = _validate_row(parts, columns, normalized_accession, normalized_variant)
            return MissensePrediction(
                uniprot_accession=parts[columns["uniprot_id"]].strip(),
                protein_variant=normalized_variant,
                am_pathogenicity=pathogenicity,
                am_class=am_class,
                dataset_version=self._dataset_version(),
                source_url=str(self.settings.source_url or ""),
            )
        raise AlphaMissenseNotFoundError(f"variant {normalized_variant} not found for {normalized_accession}")

    def build_index(self) -> str:
        self._ensure_available()
        path = self._predictions_path()
        header = self._header_info()
        columns = header.columns
        index: dict[str, list[int]] = {}
        completed_accessions: set[str] = set()
        current_accession: str | None = None
        current_start = 0
        current_length = 0
        with path.open("rb") as handle:
            handle.seek(header.data_offset)
            offset = header.data_offset
            line_number = 1
            while True:
                raw_line = handle.readline()
                if not raw_line:
                    break
                line_number += 1
                line_start = offset
                offset = handle.tell()
                if not raw_line.strip():
                    continue
                try:
                    parts = raw_line.decode("utf-8").rstrip("\r\n").split("\t")
                except UnicodeDecodeError as exc:
                    raise AlphaMissenseUnavailableError(
                        f"AlphaMissense row {line_number} is not valid UTF-8."
                    ) from exc
                if len(parts) <= max(columns.values()):
                    raise AlphaMissenseUnavailableError(
                        f"AlphaMissense row {line_number} has fewer columns than the header."
                    )
                accession = parts[columns["uniprot_id"]].strip().upper()
                if not accession:
                    raise AlphaMissenseUnavailableError(f"AlphaMissense row {line_number} has an empty uniprot_id.")
                variant = parts[columns["protein_variant"]].strip().upper()
                _validate_row(parts, columns, accession, variant, line_number=line_number)
                if current_accession is None:
                    current_accession = accession
                    current_start = line_start
                    current_length = len(raw_line)
                    continue
                if accession == current_accession:
                    current_length += len(raw_line)
                    continue
                index[current_accession] = [current_start, current_length]
                completed_accessions.add(current_accession)
                if accession in completed_accessions:
                    raise AlphaMissenseUnavailableError(
                        f"AlphaMissense accession {accession} appears in non-contiguous blocks; sort the source by accession."
                    )
                current_accession = accession
                current_start = line_start
                current_length = len(raw_line)
        if current_accession is not None:
            index[current_accession] = [current_start, current_length]
        if not index:
            raise AlphaMissenseUnavailableError("AlphaMissense predictions file contains no prediction rows.")
        stat = path.stat()
        envelope: dict[str, object] = {
            "schema_version": INDEX_SCHEMA_VERSION,
            "source_size": stat.st_size,
            "source_mtime_ns": stat.st_mtime_ns,
            "header_sha256": header.header_sha256,
            "columns": columns,
            "dataset_version": self._dataset_version(),
            "accessions": index,
        }
        index_path = self._index_path()
        index_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = index_path.with_suffix(index_path.suffix + ".tmp")
        temporary_path.write_text(json.dumps(envelope, indent=2, sort_keys=True), encoding="utf-8")
        temporary_path.replace(index_path)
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

    def _header_info(self) -> _HeaderInfo:
        path = self._predictions_path()
        try:
            with path.open("rb") as handle:
                if handle.read(2) == b"\x1f\x8b":
                    raise AlphaMissenseUnavailableError(
                        "AlphaMissense predictions_path must point to the uncompressed TSV, not the .gz file."
                    )
                handle.seek(0)
                while True:
                    raw_header = handle.readline()
                    if not raw_header:
                        raise AlphaMissenseUnavailableError("AlphaMissense predictions file has no TSV header.")
                    stripped = raw_header.strip()
                    if stripped and not stripped.startswith(b"#"):
                        break
                header = stripped.decode("utf-8")
                data_offset = handle.tell()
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
        return _HeaderInfo(
            columns=columns,
            header_sha256=hashlib.sha256(stripped).hexdigest(),
            data_offset=data_offset,
        )

    def _load_index(self) -> dict[str, Any] | None:
        path = self._index_path()
        if not path.is_file():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            return None
        return payload if isinstance(payload, dict) else None

    def _index_is_current(self, envelope: dict[str, Any], header: _HeaderInfo) -> bool:
        try:
            stat = self._predictions_path().stat()
            accessions = envelope.get("accessions")
            return bool(
                envelope.get("schema_version") == INDEX_SCHEMA_VERSION
                and envelope.get("source_size") == stat.st_size
                and envelope.get("source_mtime_ns") == stat.st_mtime_ns
                and envelope.get("header_sha256") == header.header_sha256
                and envelope.get("columns") == header.columns
                and envelope.get("dataset_version") == self._dataset_version()
                and isinstance(accessions, dict)
                and _valid_accession_blocks(accessions, header.data_offset, stat.st_size)
            )
        except OSError:
            return False

    def _dataset_version(self, path: Path | None = None) -> str:
        configured = str(self.settings.dataset_version or "").strip()
        if configured:
            return configured
        target = path or self._predictions_path()
        try:
            stat = target.stat()
        except OSError:
            return ""
        return f"file-size-{stat.st_size}-mtime-ns-{stat.st_mtime_ns}"


def _valid_accession_blocks(accessions: dict[object, object], data_offset: int, file_size: int) -> bool:
    if not accessions:
        return False
    intervals: list[tuple[int, int]] = []
    for accession, block in accessions.items():
        if not isinstance(accession, str) or not accession or accession != accession.upper():
            return False
        if not isinstance(block, list) or len(block) != 2:
            return False
        offset, length = block
        if type(offset) is not int or type(length) is not int:
            return False
        if offset < data_offset or length <= 0 or offset + length > file_size:
            return False
        intervals.append((offset, offset + length))
    intervals.sort()
    return all(previous_end <= start for (_, previous_end), (start, _) in zip(intervals, intervals[1:]))


def _validate_row(
    parts: list[str],
    columns: dict[str, int],
    accession: str,
    variant: str,
    *,
    line_number: int | None = None,
) -> tuple[float, str]:
    location = f"row {line_number}" if line_number is not None else f"row for {accession} {variant}"
    if not VARIANT_PATTERN.fullmatch(variant):
        raise AlphaMissenseUnavailableError(f"AlphaMissense {location} has invalid protein_variant {variant!r}.")
    try:
        pathogenicity = float(parts[columns["am_pathogenicity"]])
    except (ValueError, IndexError) as exc:
        raise AlphaMissenseUnavailableError(f"AlphaMissense {location} has invalid am_pathogenicity.") from exc
    if not math.isfinite(pathogenicity) or not 0.0 <= pathogenicity <= 1.0:
        raise AlphaMissenseUnavailableError(
            f"AlphaMissense {location} has am_pathogenicity outside [0, 1]."
        )
    am_class = parts[columns["am_class"]].strip()
    if am_class not in VALID_CLASSES:
        raise AlphaMissenseUnavailableError(f"AlphaMissense {location} has unknown am_class {am_class!r}.")
    return pathogenicity, am_class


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
