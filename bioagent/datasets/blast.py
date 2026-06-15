from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import json
import shutil
import subprocess

from bioagent.integrations.ncbi import NCBIClient
from bioagent.integrations.blast import inspect_blast_database


class BlastDatasetError(RuntimeError):
    pass


@dataclass
class BlastDatasetResult:
    ok: bool
    database: str
    database_root: str
    detail: str
    files: list[str]
    metadata: dict[str, object] | None = None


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


def _removable_db_files(database_root: Path, database: str) -> list[Path]:
    candidates = {path for path in database_root.glob(f"{database}.*") if path.is_file() or path.is_symlink()}
    seed_path = database_root / f"{database}_seed.fasta"
    if seed_path.exists() and (seed_path.is_file() or seed_path.is_symlink()):
        candidates.add(seed_path)
    return sorted(candidates)


def _publication_ready(metadata: dict[str, object] | None) -> bool:
    return bool(
        metadata
        and metadata.get("query_ready")
        and str(metadata.get("scientific_quality", "")).lower() == "full"
        and not metadata.get("looks_like_smoke_test")
        and not metadata.get("is_tiny")
    )


def _move_database_files_to_backup(database_root: Path, database: str) -> tuple[Path, list[tuple[Path, Path]]]:
    backup_dir = database_root / f".{database}.preinstall-backup"
    if backup_dir.exists():
        shutil.rmtree(backup_dir)
    backup_dir.mkdir(parents=True)
    moved: list[tuple[Path, Path]] = []
    for path in _removable_db_files(database_root, database):
        backup_path = backup_dir / path.name
        path.replace(backup_path)
        moved.append((backup_path, path))
    return backup_dir, moved


def _restore_database_files(database_root: Path, database: str, backup: tuple[Path, list[tuple[Path, Path]]]) -> None:
    backup_dir, moved = backup
    moved_names = {target.name for _, target in moved}
    for path in _removable_db_files(database_root, database):
        if path.name in moved_names:
            path.unlink()
    for backup_path, original_path in moved:
        if backup_path.exists():
            backup_path.replace(original_path)
    if backup_dir.exists():
        shutil.rmtree(backup_dir)


def _discard_backup(backup: tuple[Path, list[tuple[Path, Path]]] | None) -> None:
    if backup is None:
        return
    backup_dir, _ = backup
    if backup_dir.exists():
        shutil.rmtree(backup_dir)


def blast_dataset_status(database_root: str, database: str) -> BlastDatasetResult:
    root = Path(database_root)
    root.mkdir(parents=True, exist_ok=True)
    files = _existing_db_files(root, database)
    if files:
        metadata = inspect_blast_database(str(root), database)
        return BlastDatasetResult(
            ok=True,
            database=database,
            database_root=str(root),
            detail=f"Found {len(files)} BLAST database files for '{database}' under {root}.",
            files=[str(path) for path in sorted(files)],
            metadata=metadata,
        )
    return BlastDatasetResult(
        ok=False,
        database=database,
        database_root=str(root),
        detail=f"No BLAST database files found for '{database}' under {root}.",
        files=[],
        metadata=None,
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
    command = [update_blastdb, database]
    if decompress:
        command.append("--decompress")
    try:
        subprocess.run(command, check=True, capture_output=True, text=True, cwd=str(database_root))
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or str(exc)).strip()
        raise BlastDatasetError(f"update_blastdb.pl failed for '{database}': {detail}") from exc


def bootstrap_blast_database(
    database_root: str,
    database: str,
    update_blastdb_path: str | None = None,
    decompress: bool = True,
    force: bool = False,
) -> BlastDatasetResult:
    root = Path(database_root)
    root.mkdir(parents=True, exist_ok=True)

    existing = _existing_db_files(root, database)
    if existing and not force:
        return blast_dataset_status(database_root, database)
    needs_refresh = False
    if existing and force:
        metadata = inspect_blast_database(str(root), database)
        if _publication_ready(metadata):
            return blast_dataset_status(database_root, database)
        needs_refresh = True

    update_blastdb = _resolve_update_blastdb_script(update_blastdb_path)
    if not update_blastdb:
        raise BlastDatasetError(
            "BLAST dataset bootstrap requires NCBI's update_blastdb.pl (not found in PATH). "
            "Install BLAST+ tools, or download prebuilt databases manually and place them under the configured blast.database_root."
        )

    backup: tuple[Path, list[tuple[Path, Path]]] | None = None
    if needs_refresh:
        backup = _move_database_files_to_backup(root, database)
    try:
        _run_update_blastdb(update_blastdb, database, root, decompress=decompress)
    except Exception:
        if backup is not None:
            _restore_database_files(root, database, backup)
        raise
    _discard_backup(backup)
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


def build_curated_blast_database(
    *,
    database_root: str,
    name: str,
    dbtype: str,
    from_fasta: str | None = None,
    from_accessions: list[str] | None = None,
    organism: str | None = None,
    email: str | None = None,
) -> dict[str, object]:
    normalized_name = name.strip()
    normalized_dbtype = dbtype.strip().lower()
    if not normalized_name:
        raise BlastDatasetError("Curated BLAST database name is required.")
    if normalized_dbtype not in {"prot", "nucl"}:
        raise BlastDatasetError("Curated BLAST database dbtype must be 'prot' or 'nucl'.")
    accession_list = [str(item).strip() for item in list(from_accessions or []) if str(item).strip()]
    if bool(from_fasta) == bool(accession_list):
        raise BlastDatasetError("Provide exactly one curated BLAST source: from_fasta or from_accessions.")
    makeblastdb = shutil.which("makeblastdb")
    if not makeblastdb:
        raise BlastDatasetError("Curated BLAST database build requires makeblastdb in PATH.")

    root = Path(database_root)
    root.mkdir(parents=True, exist_ok=True)
    if from_fasta:
        fasta_path = Path(from_fasta)
        if not fasta_path.is_file():
            raise BlastDatasetError(f"Curated FASTA source does not exist: {fasta_path}")
        source = str(fasta_path)
        accessions: list[str] = []
    else:
        fasta_path = root / f"{normalized_name}.curated.fasta"
        records = _fetch_curated_accessions(accession_list, email=email)
        if not records:
            raise BlastDatasetError("No accessions could be fetched for curated BLAST database build.")
        fasta_path.write_text(_records_to_fasta(records), encoding="utf-8")
        source = "accessions"
        accessions = accession_list

    sequence_count = _count_fasta_sequences(fasta_path)
    if sequence_count < 1:
        raise BlastDatasetError("Curated BLAST FASTA source does not contain any sequences.")

    output_prefix = root / normalized_name
    command = [
        makeblastdb,
        "-in",
        str(fasta_path),
        "-dbtype",
        normalized_dbtype,
        "-out",
        str(output_prefix),
        "-title",
        normalized_name,
    ]
    try:
        subprocess.run(command, check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or str(exc)).strip()
        raise BlastDatasetError(f"makeblastdb failed for curated database '{normalized_name}': {detail}") from exc

    marker = {
        "database": normalized_name,
        "scientific_quality": "curated_panel",
        "source": source,
        "sequence_count": sequence_count,
        "accessions": accessions,
        "dbtype": normalized_dbtype,
        "organism": organism,
        "built_at": datetime.now(timezone.utc).isoformat(),
    }
    (root / f"{normalized_name}.curated.json").write_text(json.dumps(marker, indent=2), encoding="utf-8")
    return marker


def _fetch_curated_accessions(accessions: list[str], *, email: str | None = None):
    client = NCBIClient(email=email)
    records = []
    for accession in accessions:
        record = client.fetch_accession(accession)
        if record is not None:
            records.append(record)
    return records


def _records_to_fasta(records) -> str:
    lines: list[str] = []
    for record in records:
        lines.append(f">{record.identifier}")
        sequence = "".join(str(record.sequence).split())
        for index in range(0, len(sequence), 80):
            lines.append(sequence[index : index + 80])
    return "\n".join(lines) + "\n"


def _count_fasta_sequences(path: Path) -> int:
    count = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith(">"):
            count += 1
    return count
