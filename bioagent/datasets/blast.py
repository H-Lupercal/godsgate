from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os
import shutil
import subprocess
from typing import Iterable


class BlastDatasetError(RuntimeError):
    pass


@dataclass
class BlastDatasetResult:
    ok: bool
    database: str
    database_root: str
    detail: str
    files: list[str]


def _existing_db_files(database_root: Path, database: str) -> list[Path]:
    # BLAST DBs are usually a family of files like <db>.nhr/nin/nsq or <db>.phr/pin/psq.
    # We treat "present" as any of the known index/data suffixes existing.
    suffixes = [
        ".nhr",
        ".nin",
        ".nsq",
        ".nog",
        ".ndb",
        ".nal",
        ".phr",
        ".pin",
        ".psq",
        ".pog",
        ".pdb",
        ".pal",
    ]
    base = database_root / database
    hits: list[Path] = []
    for suffix in suffixes:
        path = base.with_suffix(suffix)
        if path.exists():
            hits.append(path)
    return hits


def blast_dataset_status(database_root: str, database: str) -> BlastDatasetResult:
    root = Path(database_root)
    root.mkdir(parents=True, exist_ok=True)
    files = _existing_db_files(root, database)
    if files:
        return BlastDatasetResult(
            ok=True,
            database=database,
            database_root=str(root),
            detail=f"Found {len(files)} BLAST database files for '{database}' under {root}.",
            files=[str(path) for path in sorted(files)],
        )
    return BlastDatasetResult(
        ok=False,
        database=database,
        database_root=str(root),
        detail=f"No BLAST database files found for '{database}' under {root}.",
        files=[],
    )


def _resolve_update_blastdb_script(explicit_path: str | None = None) -> str | None:
    if explicit_path:
        return explicit_path if Path(explicit_path).exists() else None
    return shutil.which("update_blastdb.pl")


def _run_update_blastdb(
    update_blastdb: str,
    database: str,
    database_root: Path,
    decompress: bool = True,
) -> None:
    database_root.mkdir(parents=True, exist_ok=True)
    # update_blastdb.pl respects the working directory; also supports -out for download destination.
    command = [update_blastdb, database, "-out", str(database_root)]
    if decompress:
        command.append("-decompress")
    subprocess.run(command, check=True, capture_output=True, text=True)


def bootstrap_blast_database(
    database_root: str,
    database: str,
    update_blastdb_path: str | None = None,
    decompress: bool = True,
) -> BlastDatasetResult:
    root = Path(database_root)
    root.mkdir(parents=True, exist_ok=True)

    existing = _existing_db_files(root, database)
    if existing:
        return blast_dataset_status(database_root, database)

    update_blastdb = _resolve_update_blastdb_script(update_blastdb_path)
    if not update_blastdb:
        raise BlastDatasetError(
            "BLAST dataset bootstrap requires NCBI's update_blastdb.pl (not found in PATH). "
            "Install BLAST+ tools, or download prebuilt databases manually and place them under the configured blast.database_root."
        )

    _run_update_blastdb(update_blastdb, database, root, decompress=decompress)
    return blast_dataset_status(database_root, database)


def list_blast_databases(database_root: str) -> list[str]:
    root = Path(database_root)
    if not root.exists():
        return []
    names: set[str] = set()
    for path in root.iterdir():
        if not path.is_file():
            continue
        if path.suffix in {".nhr", ".nin", ".nsq", ".phr", ".pin", ".psq"}:
            names.add(path.stem)
    return sorted(names)

