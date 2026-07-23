from __future__ import annotations

import csv
import gzip
from itertools import chain
import json
import math
from pathlib import Path
import re
import sqlite3
from typing import TextIO


SOURCE_URL = "https://storage.googleapis.com/dm_alphamissense/AlphaMissense_hg38.tsv.gz"
ATTRIBUTION = "AlphaMissense Database, Google DeepMind; CC BY-NC-SA 4.0"
VALID_CLASSES = frozenset({"likely_benign", "likely_pathogenic", "ambiguous"})
VARIANT_RE = re.compile(r"^([A-Z])(\d+)([A-Z])$")
REQUIRED_COLUMNS = frozenset(
    {"uniprot_id", "protein_variant", "am_pathogenicity", "am_class"}
)


class AlphaMissenseIndexError(ValueError):
    """The hosted AlphaMissense dataset or lookup request is invalid."""


def build_index(
    source_path: str | Path,
    database_path: str | Path,
    *,
    dataset_version: str,
) -> dict[str, object]:
    source = Path(source_path)
    destination = Path(database_path)
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    temporary.unlink(missing_ok=True)
    destination.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(temporary)
    try:
        connection.executescript(
            """
            PRAGMA journal_mode=OFF;
            PRAGMA synchronous=OFF;
            PRAGMA temp_store=FILE;
            CREATE TABLE predictions (
                accession TEXT NOT NULL,
                variant TEXT NOT NULL,
                reference TEXT NOT NULL,
                position INTEGER NOT NULL,
                alternate TEXT NOT NULL,
                score REAL NOT NULL,
                class TEXT NOT NULL,
                conflicting INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (accession, variant)
            ) WITHOUT ROWID;
            CREATE INDEX prediction_position ON predictions(accession, position, reference);
            CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID;
            """
        )
        row_count = _load_rows(source, connection)
        conflict = connection.execute(
            "SELECT accession, variant FROM predictions WHERE conflicting = 1 LIMIT 1"
        ).fetchone()
        if conflict:
            raise AlphaMissenseIndexError(
                f"AlphaMissense contains conflicting duplicate prediction {conflict[0]} {conflict[1]}."
            )
        unique_count = int(connection.execute("SELECT COUNT(*) FROM predictions").fetchone()[0])
        first = connection.execute(
            "SELECT accession, variant, score, class FROM predictions ORDER BY accession, variant LIMIT 1"
        ).fetchone()
        if first is None:
            raise AlphaMissenseIndexError("AlphaMissense source contains no prediction rows.")
        smoke = _result(first, dataset_version=dataset_version)
        metadata = {
            "dataset_version": str(dataset_version),
            "source_url": SOURCE_URL,
            "attribution": ATTRIBUTION,
            "row_count": row_count,
            "unique_prediction_count": unique_count,
            "smoke_fixture": smoke,
        }
        connection.executemany(
            "INSERT INTO metadata(key, value) VALUES (?, ?)",
            ((key, json.dumps(value, sort_keys=True)) for key, value in metadata.items()),
        )
        connection.commit()
    except Exception:
        connection.close()
        temporary.unlink(missing_ok=True)
        raise
    connection.close()
    temporary.replace(destination)
    return metadata


def _load_rows(source: Path, connection: sqlite3.Connection) -> int:
    statement = """
        INSERT INTO predictions(accession, variant, reference, position, alternate, score, class)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(accession, variant) DO UPDATE SET conflicting = 1
        WHERE predictions.score != excluded.score OR predictions.class != excluded.class
    """
    row_count = 0
    batch: list[tuple[object, ...]] = []
    with gzip.open(source, "rt", encoding="utf-8", newline="") as handle:
        reader = _dict_reader(handle)
        for line_number, row in enumerate(reader, start=2):
            accession = str(row.get("uniprot_id") or "").strip().upper()
            variant = str(row.get("protein_variant") or "").strip().upper()
            match = VARIANT_RE.fullmatch(variant)
            class_name = str(row.get("am_class") or "").strip().lower()
            try:
                score = float(row.get("am_pathogenicity") or "")
            except ValueError as exc:
                raise AlphaMissenseIndexError(f"Invalid score at source row {line_number}.") from exc
            if (
                not accession
                or match is None
                or class_name not in VALID_CLASSES
                or not math.isfinite(score)
                or not 0.0 <= score <= 1.0
            ):
                raise AlphaMissenseIndexError(f"Invalid AlphaMissense row {line_number}.")
            batch.append(
                (
                    accession,
                    variant,
                    match.group(1),
                    int(match.group(2)),
                    match.group(3),
                    score,
                    class_name,
                )
            )
            row_count += 1
            if len(batch) >= 50_000:
                connection.executemany(statement, batch)
                connection.commit()
                batch.clear()
        if batch:
            connection.executemany(statement, batch)
    return row_count


def _dict_reader(handle: TextIO) -> csv.DictReader:
    header = ""
    for line in handle:
        if "\t" in line:
            header = line
            break
    if not header:
        raise AlphaMissenseIndexError("AlphaMissense source has no TSV header.")
    reader = csv.DictReader(chain((header,), handle), delimiter="\t")
    fields = set(reader.fieldnames or ())
    if not REQUIRED_COLUMNS.issubset(fields):
        missing = ", ".join(sorted(REQUIRED_COLUMNS - fields))
        raise AlphaMissenseIndexError(f"AlphaMissense source is missing columns: {missing}.")
    return reader


def lookup_prediction(
    database_path: str | Path,
    *,
    accession: str,
    protein_variant: str,
) -> dict[str, object]:
    normalized_accession = str(accession or "").strip().upper()
    normalized_variant = str(protein_variant or "").strip().upper()
    match = VARIANT_RE.fullmatch(normalized_variant)
    if not normalized_accession or match is None or int(match.group(2)) < 1:
        raise AlphaMissenseIndexError("AlphaMissense requires an accession and one-based substitution.")
    connection = sqlite3.connect(f"file:{Path(database_path)}?mode=ro", uri=True)
    try:
        row = connection.execute(
            "SELECT accession, variant, score, class FROM predictions WHERE accession=? AND variant=?",
            (normalized_accession, normalized_variant),
        ).fetchone()
        if row is None:
            if connection.execute(
                "SELECT 1 FROM predictions WHERE accession=? LIMIT 1", (normalized_accession,)
            ).fetchone() is None:
                raise AlphaMissenseIndexError(
                    f"No AlphaMissense predictions exist for accession {normalized_accession}."
                )
            reference = connection.execute(
                "SELECT reference FROM predictions WHERE accession=? AND position=? LIMIT 1",
                (normalized_accession, int(match.group(2))),
            ).fetchone()
            if reference and reference[0] != match.group(1):
                raise AlphaMissenseIndexError(
                    f"AlphaMissense reference residue is {reference[0]}, not {match.group(1)}."
                )
            raise AlphaMissenseIndexError(
                f"AlphaMissense variant {normalized_variant} was not found for {normalized_accession}."
            )
        version = _metadata(connection, "dataset_version")
        return _result(row, dataset_version=str(version))
    finally:
        connection.close()


def index_manifest(database_path: str | Path) -> dict[str, object]:
    connection = sqlite3.connect(f"file:{Path(database_path)}?mode=ro", uri=True)
    try:
        return {
            key: _metadata(connection, key)
            for key in (
                "dataset_version",
                "source_url",
                "attribution",
                "row_count",
                "unique_prediction_count",
                "smoke_fixture",
            )
        }
    finally:
        connection.close()


def _metadata(connection: sqlite3.Connection, key: str) -> object:
    row = connection.execute("SELECT value FROM metadata WHERE key=?", (key,)).fetchone()
    if row is None:
        raise AlphaMissenseIndexError(f"AlphaMissense index metadata '{key}' is missing.")
    return json.loads(row[0])


def _result(row: tuple[object, ...], *, dataset_version: str) -> dict[str, object]:
    return {
        "uniprot_accession": str(row[0]),
        "protein_variant": str(row[1]),
        "am_pathogenicity": float(row[2]),
        "am_class": str(row[3]),
        "dataset_version": str(dataset_version),
        "source_url": SOURCE_URL,
        "attribution": ATTRIBUTION,
    }
