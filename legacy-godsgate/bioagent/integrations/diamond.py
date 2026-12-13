from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import json
import shutil
import subprocess
import tempfile

from bioagent.config import DiamondSettings
from bioagent.models import BlastHit


class DiamondUnavailableError(RuntimeError):
    """Raised when DIAMOND is not installed or configured."""


class DiamondPrerequisiteError(RuntimeError):
    """Raised when DIAMOND prerequisites are missing for a requested run."""


class DiamondTimeoutError(RuntimeError):
    """Raised when a local DIAMOND subprocess exceeds its timeout budget."""


@dataclass
class DiamondController:
    settings: DiamondSettings

    def available(self) -> bool:
        return bool(self.settings.enabled and shutil.which(self.settings.diamond_bin))

    def ensure_database_ready(self, database_name: str) -> None:
        if not self.settings.enabled:
            raise DiamondPrerequisiteError("DIAMOND integration is disabled.")
        if not _diamond_db_present(Path(self.settings.database_root), database_name):
            raise DiamondPrerequisiteError(
                f"No DIAMOND database detected for '{database_name}' under {self.settings.database_root}. "
                f"Run `bioagent datasets diamond --database {database_name} --install` after providing a FASTA source."
            )

    def database_ready(self, database_name: str) -> bool:
        return bool(self.settings.enabled and _diamond_db_present(Path(self.settings.database_root), database_name))

    def database_path(self, database_name: str) -> str:
        candidate = Path(self.settings.database_root) / f"{database_name}.dmnd"
        if candidate.is_file():
            return str(candidate)
        candidate = Path(self.settings.database_root) / database_name
        return str(candidate)

    def describe_command(self, program: str, database_name: str, *, sequence: str = "QUERY") -> list[str]:
        return self.build_command(
            program=program,
            database_name=database_name,
            query_path=Path("<query.fasta>"),
            output_path=Path("<results.tsv>"),
        )

    def build_command(
        self,
        *,
        program: str,
        database_name: str,
        query_path: Path,
        output_path: Path,
    ) -> list[str]:
        if program not in {"blastp", "blastx"}:
            raise DiamondPrerequisiteError(f"DIAMOND backend does not support program '{program}' in this workflow.")
        command = [
            self.settings.diamond_bin,
            program,
            "--query",
            str(query_path),
            "--db",
            self.database_path(database_name),
            "--out",
            str(output_path),
            "--outfmt",
            "6",
            "qseqid",
            "sseqid",
            "pident",
            "length",
            "qcovhsp",
            "evalue",
            "bitscore",
            "stitle",
            "--max-target-seqs",
            str(self.settings.max_target_seqs),
            "--evalue",
            str(self.settings.evalue_threshold),
        ]
        sensitivity = str(self.settings.sensitivity or "").strip()
        if sensitivity:
            command.append(f"--{sensitivity}")
        return command

    def run(self, sequence: str, program: str, database_name: str, *, timeout_override: int | None = None) -> list[BlastHit]:
        if not self.settings.enabled:
            return []
        if shutil.which(self.settings.diamond_bin) is None:
            raise DiamondUnavailableError(f"{self.settings.diamond_bin} is not available in PATH.")
        self.ensure_database_ready(database_name)
        metadata = inspect_diamond_database(self.settings.database_root, database_name) or {}
        with tempfile.TemporaryDirectory(prefix="bioagent-diamond-") as tempdir:
            query_path = Path(tempdir) / "query.fasta"
            output_path = Path(tempdir) / "results.tsv"
            query_path.write_text(">query\n" + sequence + "\n", encoding="utf-8")
            command = self.build_command(
                program=program,
                database_name=database_name,
                query_path=query_path,
                output_path=output_path,
            )
            timeout = int(timeout_override) if timeout_override is not None else int(self.settings.timeout_seconds)
            try:
                subprocess.run(command, check=True, capture_output=True, text=True, timeout=timeout)
            except subprocess.TimeoutExpired as exc:
                raise DiamondTimeoutError(f"DIAMOND timed out after {timeout}s: {' '.join(command)}") from exc
            if not output_path.exists():
                return []
            return self._parse_results(
                output_path.read_text(encoding="utf-8"),
                program,
                provenance=self._run_provenance(program, database_name, metadata),
            )

    def resolve_backend(self, database_name: str) -> dict[str, object]:
        metadata = inspect_diamond_database(self.settings.database_root, database_name) or {}
        return {
            "backend": "diamond_local",
            "database": database_name,
            "database_publication_ready": bool(metadata.get("publication_ready")),
            "scientific_quality": str(metadata.get("scientific_quality") or "unknown"),
            "database_scope": str(metadata.get("database_scope") or metadata.get("scientific_quality") or "unknown"),
        }

    def _parse_results(self, raw_output: str, program: str, provenance: dict[str, object] | None = None) -> list[BlastHit]:
        hits: list[BlastHit] = []
        source_program = f"diamond_{program}"
        for line in raw_output.splitlines():
            if not line.strip():
                continue
            columns = line.split("\t")
            if len(columns) < 8:
                continue
            annotations = {
                "alignment_length": int(float(columns[3])),
            }
            if provenance:
                annotations.update(provenance)
            hits.append(
                BlastHit(
                    accession=columns[1],
                    description=columns[7],
                    organism="unknown",
                    identity=float(columns[2]),
                    coverage=float(columns[4]),
                    evalue=float(columns[5]),
                    bitscore=float(columns[6]),
                    source_program=source_program,
                    annotations=annotations,
                )
            )
        return hits

    def _run_provenance(self, program: str, database_name: str, metadata: dict[str, object]) -> dict[str, object]:
        return {
            "execution_backend": "diamond_local",
            "remote": False,
            "database": database_name,
            "program": f"diamond_{program}",
            "database_scope": str(metadata.get("database_scope") or metadata.get("scientific_quality") or "unknown"),
            "scientific_quality": str(metadata.get("scientific_quality") or "unknown"),
            "sensitivity": self.settings.sensitivity,
            "evalue_threshold": self.settings.evalue_threshold,
            "max_target_seqs": self.settings.max_target_seqs,
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
        }


def inspect_diamond_database(database_root: str, database_name: str) -> dict[str, object] | None:
    root = Path(database_root)
    sidecar = root / f"{database_name}.diamond.json"
    if not sidecar.is_file():
        return None
    try:
        payload = json.loads(sidecar.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    metadata = dict(payload or {})
    metadata.setdefault("database", database_name)
    metadata.setdefault("backend", "diamond")
    metadata.setdefault("scientific_quality", "curated_public")
    metadata.setdefault("database_scope", metadata.get("scientific_quality", "curated_public"))
    metadata.setdefault("publication_ready", False)
    metadata.setdefault("exhaustive_public_sequence_space", False)
    metadata.setdefault("sequence_count", None)
    metadata.setdefault("residue_count", None)
    metadata["query_ready"] = _diamond_db_present(root, database_name)
    metadata["raw_info"] = f"DIAMOND sidecar from {sidecar}"
    return metadata


def _diamond_db_present(database_root: Path, database_name: str) -> bool:
    return (database_root / f"{database_name}.dmnd").is_file() or (database_root / database_name).is_file()
