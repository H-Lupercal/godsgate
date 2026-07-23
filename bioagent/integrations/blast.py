from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import json
import shutil
import subprocess
import tempfile

from bioagent.config import BlastSettings
from bioagent.models import BlastHit
from bioagent.pipeline.input_parser import detect_sequence_type
from bioagent.integrations.galaxy_tool_executor import GalaxyToolExecutor


_REMOTE_PROBE_PROTEIN_QUERY = (
    "MVHLTPEEKSAVTALWGKVNVDEVGGEALGRLLVVYPWTQRFFESFGDLSTPDAVMGNPKVKAHGKKVLG"
    "AFSDGLAHLDNLKGTFATLSELHCDKLHVDPENFRLLGNVLVCVLAHHFGKEFTPPVQAAYQKVVAGVANA"
    "LAHKYH"
)

_REMOTE_PROBE_NUCLEOTIDE_QUERY = (
    "ATGGTGCACCTGACTCCTGAGGAGAAGTCTGCCGTTACTGCCCTGTGGGGCAAGGTGAACGTGGATGAAGTT"
    "GGTGGTGAGGCCCTGGGCAGGTTGGTATCAAGGTTACAAGACAGGTTTAAGGAGACCAATAGAAACTGGGCA"
    "TGTGGAGACAGAGAAGACTCTTGGGTTTCTGATAGGCACTGACTCTCTCTGCCTATTGGTCTATTTTCCCACC"
    "CTTAGGCTGCTGGTGGTCTACCCTTGGACCCAGAGGTTCTTTGAGTCCTTTGGGGATCTGTCCACTCCTGATG"
    "CTGTTATGGGCAACCCTAAGGTGAAGGCTCATGGCAAGAAAGTGCTCGGTGCCTTTAGTGATGGCCTGGCTCA"
    "CCTGGACAACCTCAAGGGCACCTTTGCCACACTGAGTGAGCTGCACTGTGACAAGCTGCACGTGGATCCTGAG"
    "AACTTCAGGCTCCTGGGCAACGTGCTGGTCTGTGTGCTGGCCCATCACTTTGGCAAAGAATTCACCCCACCAG"
    "TGCAGGCTGCCTATCAGAAAGTGGTGGCTGGTGTGGCTAATGCCCTGGCCCACAAGTATCACTAA"
)


class BlastUnavailableError(RuntimeError):
    """Raised when BLAST is not installed or configured."""


class BlastPrerequisiteError(RuntimeError):
    """Raised when BLAST prerequisites are missing for a requested run."""


class BlastRemoteTimeoutError(RuntimeError):
    """Raised when a remote BLAST subprocess exceeds its timeout budget."""

    def __init__(self, command: list[str], timeout_seconds: int) -> None:
        self.command = list(command)
        self.timeout_seconds = int(timeout_seconds)
        super().__init__(f"Remote BLAST timed out after {timeout_seconds}s: {' '.join(command)}")


@dataclass
class BlastController:
    settings: BlastSettings
    executor: GalaxyToolExecutor | None = None

    def _binary_for_program(self, program: str) -> str:
        mapping = {
            "blastn": self.settings.blastn_bin,
            "blastp": self.settings.blastp_bin,
            "blastx": self.settings.blastx_bin,
            "tblastn": self.settings.tblastn_bin,
        }
        binary = mapping[program]
        if shutil.which(binary) is None:
            raise BlastUnavailableError(f"{binary} is not available in PATH.")
        return binary

    def _database_path(self, database_name: str) -> str:
        candidate = Path(self.settings.database_root) / database_name
        if candidate.exists() or _blast_db_present(candidate):
            return str(candidate)
        return database_name

    def ensure_database_ready(self, database_name: str) -> None:
        candidate = Path(self.settings.database_root) / database_name
        if candidate.exists() or _blast_db_present(candidate):
            return
        if self._remote_blast_allowed() and self._remote_blast_available():
            return
        raise BlastPrerequisiteError(
            f"No BLAST database files detected for '{database_name}' under {self.settings.database_root}. "
            f"Run `bioagent datasets blast --database {database_name} --install` to bootstrap when update_blastdb.pl is available."
        )

    def run(self, sequence: str, program: str, database_name: str, *, timeout_override: int | None = None) -> list[BlastHit]:
        if not self.settings.enabled:
            return []
        if self.executor is not None:
            fasta = ">query\n" + str(sequence).strip() + "\n"
            galaxy_database = _galaxy_database(program, database_name)
            outputs = self.executor.execute(
                program,
                {"query": fasta},
                {
                    "db_opts|db|database": galaxy_database,
                    "evalue_cutoff": self.settings.evalue_threshold,
                    "adv_opts|advanced|max_hits": self.settings.max_target_seqs,
                },
            )
            return self._parse_galaxy_results(
                outputs["results"],
                program,
                sequence_length=len("".join(str(sequence).split())),
                database=galaxy_database,
            )
        binary = self._binary_for_program(program)
        remote = self._should_use_remote(database_name)
        timeout = (int(timeout_override) if timeout_override is not None else self.settings.remote_timeout_seconds) if remote else None
        if not remote:
            self.ensure_database_ready(database_name)
        with tempfile.TemporaryDirectory(prefix="bioagent-blast-") as tempdir:
            query_path = Path(tempdir) / "query.fasta"
            output_path = Path(tempdir) / "results.tsv"
            query_path.write_text(">query\n" + sequence + "\n", encoding="utf-8")
            command = self.build_command(
                sequence=sequence,
                program=program,
                database_name=database_name,
                query_path=query_path,
                output_path=output_path,
                binary=binary,
                remote=remote,
            )
            try:
                subprocess.run(
                    command,
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                )
            except subprocess.TimeoutExpired as exc:
                if remote:
                    raise BlastRemoteTimeoutError(command, int(timeout or 0)) from exc
                raise
            if not output_path.exists():
                return []
            return self._parse_results(output_path.read_text(encoding="utf-8"), program, provenance=self._run_provenance(program, database_name, remote))

    def build_command(
        self,
        *,
        sequence: str,
        program: str,
        database_name: str,
        query_path: Path,
        output_path: Path,
        binary: str | None = None,
        remote: bool = False,
    ) -> list[str]:
        command = [
            binary or self._binary_for_program(program),
            "-query",
            str(query_path),
            "-db",
            database_name if remote else self._database_path(database_name),
            "-outfmt",
            "6 sacc stitle pident length qcovs evalue bitscore staxids sscinames",
            "-max_target_seqs",
            str(self.settings.max_target_seqs),
        ]
        command.extend(self._program_specific_args(sequence, program))
        if remote:
            command.append("-remote")
        command.extend(["-out", str(output_path)])
        return command

    def describe_command(self, program: str, database_name: str, *, sequence: str = "QUERY") -> list[str]:
        """Build the BLAST command line for provenance without executing it."""
        remote = self._should_use_remote(database_name)
        return self.build_command(
            sequence=sequence,
            program=program,
            database_name=database_name,
            query_path=Path("<query.fasta>"),
            output_path=Path("<results.tsv>"),
            binary=self._binary_for_program(program),
            remote=remote,
        )

    def _program_specific_args(self, sequence: str, program: str) -> list[str]:
        if program != "blastn":
            return []
        normalized = "".join(sequence.split()).upper()
        if not normalized:
            return []
        if detect_sequence_type(normalized).value not in {"DNA", "RNA"}:
            return []
        if len(normalized) >= self.settings.short_query_threshold:
            return []
        return [
            "-task",
            "blastn-short",
            "-word_size",
            str(self.settings.short_query_word_size),
        ]

    def _parse_results(self, raw_output: str, program: str, provenance: dict[str, object] | None = None) -> list[BlastHit]:
        hits: list[BlastHit] = []
        for line in raw_output.splitlines():
            if not line.strip():
                continue
            columns = line.split("\t")
            if len(columns) < 9:
                continue
            annotations = {"alignment_length": int(float(columns[3]))}
            if provenance:
                annotations.update(provenance)
            hit = BlastHit(
                accession=columns[0],
                description=columns[1],
                identity=float(columns[2]),
                coverage=float(columns[4]),
                evalue=float(columns[5]),
                bitscore=float(columns[6]),
                taxonomy_id=columns[7] if len(columns) > 7 else None,
                organism=columns[8] if len(columns) > 8 else "unknown",
                source_program=program,
                annotations=annotations,
            )
            hits.append(hit)
        return hits

    def default_database_for_sequence(self, sequence: str, program: str | None = None) -> str:
        sequence_type = detect_sequence_type(sequence)
        selected_program = program
        if not selected_program:
            if sequence_type.value == "PROTEIN":
                selected_program = "blastp"
            else:
                selected_program = "blastn"
        return _database_for_program(self.settings, selected_program)

    def resolve_backend(self, database_name: str) -> dict[str, object]:
        if self.executor is not None:
            return {
                "backend": "galaxy",
                "database": database_name,
                "database_publication_ready": True,
                "scientific_quality": "hosted_public_snapshot",
            }
        metadata = inspect_blast_database(self.settings.database_root, database_name)
        database_publication_ready = _blast_metadata_publication_ready(metadata)
        return {
            "backend": "ncbi_remote_blast" if self._should_use_remote(database_name) else "local_blast",
            "database": database_name,
            "database_publication_ready": database_publication_ready,
            "scientific_quality": str((metadata or {}).get("scientific_quality", "unknown")),
        }

    def _should_use_remote(self, database_name: str) -> bool:
        mode = _remote_blast_mode(self.settings)
        if mode == "never":
            return False
        if mode == "always":
            return True
        metadata = inspect_blast_database(self.settings.database_root, database_name)
        if metadata and str(metadata.get("scientific_quality", "")).lower() == "curated_panel":
            return False
        return not _local_blast_database_publication_ready(self.settings.database_root, database_name)

    def _remote_blast_allowed(self) -> bool:
        return _remote_blast_mode(self.settings) != "never"

    def _remote_blast_available(self) -> bool:
        return remote_blast_available(self.settings)

    def _run_provenance(self, program: str, database_name: str, remote: bool) -> dict[str, object]:
        return {
            "execution_backend": "ncbi_remote_blast" if remote else "local_blast",
            "database": database_name,
            "program": program,
            "remote": remote,
            "max_target_seqs": self.settings.max_target_seqs,
            "evalue_threshold": self.settings.evalue_threshold,
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
        }

    def _parse_galaxy_results(
        self,
        raw_output: str,
        program: str,
        *,
        sequence_length: int,
        database: str,
    ) -> list[BlastHit]:
        hits: list[BlastHit] = []
        for line in str(raw_output or "").splitlines():
            columns = line.split("\t")
            if len(columns) < 12:
                continue
            try:
                alignment_length = int(float(columns[3]))
                coverage = (
                    min(100.0, 100.0 * alignment_length / sequence_length)
                    if sequence_length
                    else 0.0
                )
                hits.append(
                    BlastHit(
                        accession=columns[1],
                        description="",
                        identity=float(columns[2]),
                        coverage=coverage,
                        evalue=float(columns[10]),
                        bitscore=float(columns[11]),
                        taxonomy_id=None,
                        organism="unknown",
                        source_program=program,
                        annotations={
                            "alignment_length": alignment_length,
                            "execution_backend": "galaxy",
                            "remote": True,
                            "database": database,
                            "program": program,
                            "retrieved_at": datetime.now(timezone.utc).isoformat(),
                        },
                    )
                )
            except (TypeError, ValueError):
                continue
        return hits


def _galaxy_database(program: str, database_name: str) -> str:
    normalized = str(database_name or "").strip().lower()
    if program in {"blastp", "blastx"}:
        return "nr_2023-09-03"
    if program in {"blastn", "tblastn"}:
        return "nt_2023-09-01"
    return normalized


def remote_blast_available(settings: BlastSettings) -> bool:
    if not settings.enabled or _remote_blast_mode(settings) == "never":
        return False
    required = [settings.blastn_bin, settings.blastp_bin, settings.blastx_bin, settings.tblastn_bin]
    return all(shutil.which(binary) is not None for binary in required)


def probe_remote_blast_database(settings: BlastSettings, program: str, database_name: str) -> dict[str, object]:
    """Run a bounded live NCBI remote BLAST probe for one program/database pair."""
    timeout_seconds = int(getattr(settings, "homology_remote_timeout_seconds", settings.remote_timeout_seconds) or settings.remote_timeout_seconds)
    configured = bool(settings.enabled and _remote_blast_mode(settings) != "never")
    result = {
        "program": program,
        "database": database_name,
        "provider": "NCBI BLAST",
        "configured": configured,
        "verified": False,
        "probe_status": "not_configured" if not configured else "pending",
        "failure_category": "not_configured" if not configured else "",
        "hit_count": 0,
        "timeout_seconds": timeout_seconds,
        "detail": "NCBI remote BLAST is disabled for this configuration." if not configured else "",
    }
    if not configured:
        return result

    binary = _binary_name_for_program(settings, program)
    if binary is None:
        result.update(
            {
                "probe_status": "unsupported_program",
                "failure_category": "unsupported_program",
                "detail": f"Unsupported BLAST program for remote probe: {program}.",
            }
        )
        return result

    resolved_binary = shutil.which(binary)
    if resolved_binary is None:
        result.update(
            {
                "probe_status": "missing_binary",
                "failure_category": "missing_binary",
                "detail": f"Binary '{binary}' is not available in PATH; remote BLAST probe was not run.",
            }
        )
        return result

    query = _remote_probe_query_for_program(program)
    with tempfile.TemporaryDirectory(prefix="bioagent-remote-blast-probe-") as tempdir:
        query_path = Path(tempdir) / "query.fasta"
        query_path.write_text(">remote_probe\n" + query + "\n", encoding="utf-8")
        command = [
            resolved_binary,
            "-remote",
            "-db",
            database_name,
            "-query",
            str(query_path),
            "-max_target_seqs",
            "5",
            "-outfmt",
            "6 qseqid sseqid pident length evalue bitscore",
        ]
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
            )
        except subprocess.TimeoutExpired:
            result.update(
                {
                    "probe_status": "timeout",
                    "failure_category": "timeout",
                    "detail": f"Remote BLAST probe for {database_name} with {program} timed out after {timeout_seconds}s.",
                }
            )
            return result
        except OSError as exc:
            failure_category = _classify_remote_probe_failure(str(exc))
            result.update(
                {
                    "probe_status": "failed",
                    "failure_category": failure_category,
                    "detail": _bounded_probe_detail(f"Remote BLAST probe for {database_name} with {program} could not start: {exc}"),
                }
            )
            return result

    if completed.returncode == 0:
        hit_count = len([line for line in completed.stdout.splitlines() if line.strip()])
        result.update(
            {
                "verified": True,
                "probe_status": "ok",
                "failure_category": "",
                "hit_count": hit_count,
                "detail": f"Remote BLAST probe for {database_name} with {program} completed; {hit_count} tabular hits returned.",
            }
        )
        return result

    combined_output = "\n".join(item for item in (completed.stderr, completed.stdout) if item).strip()
    failure_category = _classify_remote_probe_failure(combined_output)
    result.update(
        {
            "probe_status": "failed",
            "failure_category": failure_category,
            "detail": _bounded_probe_detail(
                f"Remote BLAST probe for {database_name} with {program} exited with status {completed.returncode}: {combined_output}"
            ),
        }
    )
    return result


def _remote_blast_mode(settings: BlastSettings) -> str:
    mode = str(getattr(settings, "remote_mode", "fallback") or "fallback").strip().lower()
    if mode not in {"never", "fallback", "always"}:
        mode = "fallback"
    if not bool(getattr(settings, "remote_fallback", True)) and mode == "fallback":
        return "never"
    return mode


def _binary_name_for_program(settings: BlastSettings, program: str) -> str | None:
    mapping = {
        "blastn": settings.blastn_bin,
        "blastp": settings.blastp_bin,
        "blastx": settings.blastx_bin,
        "tblastn": settings.tblastn_bin,
    }
    return mapping.get(program)


def _remote_probe_query_for_program(program: str) -> str:
    if program in {"blastp", "tblastn"}:
        return _REMOTE_PROBE_PROTEIN_QUERY
    return _REMOTE_PROBE_NUCLEOTIDE_QUERY


def _classify_remote_probe_failure(message: str) -> str:
    lowered = message.lower()
    rpc_signatures = (
        "blast4-request",
        "crpc",
        "rpc",
        "connection stream is in bad state",
    )
    network_signatures = (
        "name or service not known",
        "temporary failure in name resolution",
        "could not resolve",
        "network is unreachable",
        "no route to host",
        "connection refused",
        "failed to connect",
        "connection reset",
        "timed out",
    )
    if any(signature in lowered for signature in rpc_signatures):
        return "rpc_error"
    if any(signature in lowered for signature in network_signatures):
        return "dns_or_network_error"
    return "subprocess_error"


def _bounded_probe_detail(detail: str, limit: int = 800) -> str:
    if len(detail) <= limit:
        return detail
    return detail[: limit - 3].rstrip() + "..."


def _local_blast_database_publication_ready(database_root: str, database_name: str) -> bool:
    metadata = inspect_blast_database(database_root, database_name)
    return _blast_metadata_publication_ready(metadata)


def _blast_metadata_publication_ready(metadata: dict[str, object] | None) -> bool:
    return bool(
        metadata
        and metadata.get("query_ready")
        and str(metadata.get("scientific_quality", "")).lower() == "full"
        and not metadata.get("looks_like_smoke_test")
        and not metadata.get("is_tiny")
    )


def inspect_blast_database(database_root: str, database_name: str) -> dict[str, object] | None:
    resolved = _resolve_database_path(database_root, database_name)
    if resolved is None:
        curated = _inspect_curated_database_sidecar(database_root, database_name)
        if curated:
            return curated
        return None
    curated = _inspect_curated_database_sidecar(database_root, database_name)
    if curated:
        return curated
    blastdbcmd = _resolve_blastdbcmd_binary()
    if blastdbcmd is None:
        return _inspect_seed_database_fallback(database_root, database_name)
    try:
        completed = subprocess.run(
            [blastdbcmd, "-db", str(resolved), "-info"],
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return _inspect_seed_database_fallback(database_root, database_name)
    return _parse_blastdb_info(completed.stdout, database_name)


def _database_for_program(settings: BlastSettings, program: str | None) -> str:
    if program in {"blastp", "blastx"}:
        return str(getattr(settings, "curated_protein_database", "") or settings.nr_database)
    return str(getattr(settings, "curated_nucleotide_database", "") or settings.nt_database)


def _inspect_curated_database_sidecar(database_root: str, database_name: str) -> dict[str, object] | None:
    sidecar_candidates = [
        Path(database_root) / f"{database_name}.curated.json",
        Path(database_name).with_suffix(".curated.json"),
    ]
    for sidecar in sidecar_candidates:
        if not sidecar.is_file():
            continue
        try:
            payload = json.loads(sidecar.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        metadata = dict(payload or {})
        metadata.setdefault("database", database_name)
        metadata.setdefault("source", str(sidecar))
        metadata["raw_info"] = f"Curated BLAST panel sidecar from {sidecar}"
        metadata["query_ready"] = True
        metadata["scientific_quality"] = "curated_panel"
        metadata.setdefault("sequence_count", None)
        metadata.setdefault("residue_count", metadata.get("total_bases_or_residues"))
        metadata.setdefault("total_bases_or_residues", metadata.get("residue_count"))
        metadata["looks_like_smoke_test"] = False
        metadata["is_tiny"] = False
        return metadata
    return None


def _resolve_blastdbcmd_binary() -> str | None:
    resolved = shutil.which("blastdbcmd")
    if resolved:
        return resolved
    for binary in ("blastn", "blastp", "blastx", "tblastn", "makeblastdb", "update_blastdb.pl"):
        sibling_source = shutil.which(binary)
        if not sibling_source:
            continue
        candidate = Path(sibling_source).resolve().parent / "blastdbcmd"
        if candidate.is_file():
            return str(candidate)
    return None


def _resolve_database_path(database_root: str, database_name: str) -> Path | None:
    candidate = Path(database_root) / database_name
    if candidate.exists() or _blast_db_present(candidate):
        return candidate
    literal = Path(database_name)
    if literal.exists() or _blast_db_present(literal):
        return literal
    return None


def _parse_blastdb_info(raw_output: str, database_name: str) -> dict[str, object]:
    metadata: dict[str, object] = {
        "database": database_name,
        "raw_info": raw_output.strip(),
        "query_ready": True,
        "scientific_quality": "unknown",
        "sequence_count": None,
        "residue_count": None,
        "total_bases_or_residues": None,
        "looks_like_smoke_test": False,
        "is_tiny": False,
    }
    for line in raw_output.splitlines():
        stripped = line.strip()
        if stripped.startswith("Database:"):
            metadata["source"] = stripped.split(":", 1)[1].strip()
            if "seed.fasta" in stripped or "smoke_test" in stripped.lower():
                metadata["looks_like_smoke_test"] = True
        elif "sequences;" in stripped and "total" in stripped:
            left, right = stripped.split(";", 1)
            seq_token = left.split()[0]
            total_token = right.strip().split()[0]
            try:
                metadata["sequence_count"] = int(seq_token.replace(",", ""))
                metadata["residue_count"] = int(total_token.replace(",", ""))
                metadata["total_bases_or_residues"] = metadata["residue_count"]
            except ValueError:
                continue
    sequence_count = metadata.get("sequence_count")
    residue_count = metadata.get("residue_count")
    metadata["is_tiny"] = bool(
        (isinstance(sequence_count, int) and sequence_count <= 10)
        or (isinstance(residue_count, int) and residue_count <= 5000)
    )
    if metadata["looks_like_smoke_test"]:
        metadata["scientific_quality"] = "seed"
    elif metadata["is_tiny"]:
        metadata["scientific_quality"] = "unknown"
    else:
        metadata["scientific_quality"] = "full"
    return metadata


def _inspect_seed_database_fallback(database_root: str, database_name: str) -> dict[str, object] | None:
    seed_path = Path(database_root) / f"{database_name}_seed.fasta"
    if not seed_path.exists():
        return None
    db_files = list(Path(database_root).glob(f"{database_name}.*"))
    if db_files and sum(path.stat().st_size for path in db_files if path.is_file()) > 1_000_000:
        return None
    sequence_count = 0
    total_letters = 0
    current_sequence: list[str] = []
    for raw_line in seed_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith(">"):
            if current_sequence:
                sequence_count += 1
                total_letters += len("".join(current_sequence))
                current_sequence = []
            continue
        current_sequence.append(line)
    if current_sequence:
        sequence_count += 1
        total_letters += len("".join(current_sequence))
    return {
        "database": database_name,
        "source": str(seed_path),
        "raw_info": f"Fallback seed database inspection from {seed_path}",
        "query_ready": True,
        "scientific_quality": "seed",
        "sequence_count": sequence_count,
        "residue_count": total_letters,
        "total_bases_or_residues": total_letters,
        "looks_like_smoke_test": True,
        "is_tiny": True,
    }


def _blast_db_present(base: Path) -> bool:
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
    return any(base.with_suffix(suffix).exists() for suffix in suffixes)
