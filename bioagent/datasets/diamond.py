from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import json
import shutil
import subprocess

from bioagent.integrations.diamond import inspect_diamond_database


class DiamondDatasetError(RuntimeError):
    pass


@dataclass
class DiamondDatasetResult:
    ok: bool
    database: str
    database_root: str
    detail: str
    files: list[str]
    metadata: dict[str, object] | None = None


def diamond_dataset_status(database_root: str, database: str) -> DiamondDatasetResult:
    root = Path(database_root)
    root.mkdir(parents=True, exist_ok=True)
    files = _existing_db_files(root, database)
    metadata = inspect_diamond_database(str(root), database) if files else None
    if files:
        return DiamondDatasetResult(
            ok=True,
            database=database,
            database_root=str(root),
            detail=f"Found DIAMOND database for '{database}' under {root}.",
            files=[str(path) for path in files],
            metadata=metadata,
        )
    return DiamondDatasetResult(
        ok=False,
        database=database,
        database_root=str(root),
        detail=f"No DIAMOND database found for '{database}' under {root}.",
        files=[],
        metadata=None,
    )


def build_diamond_database(
    *,
    database_root: str,
    database: str,
    from_fasta: str | None = None,
    diamond_bin: str = "diamond",
) -> dict[str, object]:
    normalized = database.strip()
    if not normalized:
        raise DiamondDatasetError("DIAMOND database name is required.")
    if not from_fasta:
        raise DiamondDatasetError("DIAMOND database build requires --from-fasta in this offline-safe slice.")
    diamond = shutil.which(diamond_bin)
    if not diamond:
        raise DiamondDatasetError("DIAMOND database build requires diamond in PATH.")
    fasta_path = Path(from_fasta)
    if not fasta_path.is_file():
        raise DiamondDatasetError(f"DIAMOND FASTA source does not exist: {fasta_path}")

    root = Path(database_root)
    root.mkdir(parents=True, exist_ok=True)
    output_prefix = root / normalized
    command = [diamond, "makedb", "--in", str(fasta_path), "--db", str(output_prefix)]
    try:
        subprocess.run(command, check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or str(exc)).strip()
        raise DiamondDatasetError(f"diamond makedb failed for '{normalized}': {detail}") from exc

    sequence_count, residue_count = _count_fasta(fasta_path)
    marker = {
        "database": normalized,
        "backend": "diamond",
        "scientific_quality": "curated_public",
        "database_scope": "curated_public",
        "publication_ready": False,
        "exhaustive_public_sequence_space": False,
        "source": str(fasta_path),
        "sequence_count": sequence_count,
        "residue_count": residue_count,
        "built_at": datetime.now(timezone.utc).isoformat(),
        "source_url": "",
        "sensitivity_default": "very-sensitive",
    }
    (root / f"{normalized}.diamond.json").write_text(json.dumps(marker, indent=2), encoding="utf-8")
    return marker


def list_diamond_databases(database_root: str) -> list[str]:
    root = Path(database_root)
    if not root.exists():
        return []
    return sorted(path.stem for path in root.glob("*.dmnd") if path.is_file())


def _existing_db_files(database_root: Path, database: str) -> list[Path]:
    candidates = [database_root / f"{database}.dmnd", database_root / database, database_root / f"{database}.diamond.json"]
    return [path for path in candidates if path.is_file()]


def _count_fasta(path: Path) -> tuple[int, int]:
    count = 0
    residues = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith(">"):
            count += 1
        else:
            residues += len(stripped)
    return count, residues
