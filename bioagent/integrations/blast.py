from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess
import tempfile

from bioagent.config import BlastSettings
from bioagent.models import BlastHit
from bioagent.pipeline.input_parser import detect_sequence_type


class BlastUnavailableError(RuntimeError):
    """Raised when BLAST is not installed or configured."""


class BlastPrerequisiteError(RuntimeError):
    """Raised when BLAST prerequisites are missing for a requested run."""


@dataclass
class BlastController:
    settings: BlastSettings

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
        raise BlastPrerequisiteError(
            f"No BLAST database files detected for '{database_name}' under {self.settings.database_root}. "
            f"Run `bioagent datasets blast --database {database_name} --install` to bootstrap when update_blastdb.pl is available."
        )

    def run(self, sequence: str, program: str, database_name: str) -> list[BlastHit]:
        if not self.settings.enabled:
            return []
        binary = self._binary_for_program(program)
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
            )
            subprocess.run(command, check=True, capture_output=True, text=True)
            if not output_path.exists():
                return []
            return self._parse_results(output_path.read_text(encoding="utf-8"), program)

    def build_command(
        self,
        *,
        sequence: str,
        program: str,
        database_name: str,
        query_path: Path,
        output_path: Path,
        binary: str | None = None,
    ) -> list[str]:
        command = [
            binary or self._binary_for_program(program),
            "-query",
            str(query_path),
            "-db",
            self._database_path(database_name),
            "-outfmt",
            "6 sacc stitle pident length qcovs evalue bitscore staxids sscinames",
            "-max_target_seqs",
            str(self.settings.max_target_seqs),
        ]
        command.extend(self._program_specific_args(sequence, program))
        command.extend(["-out", str(output_path)])
        return command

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

    def _parse_results(self, raw_output: str, program: str) -> list[BlastHit]:
        hits: list[BlastHit] = []
        for line in raw_output.splitlines():
            if not line.strip():
                continue
            columns = line.split("\t")
            if len(columns) < 9:
                continue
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
                annotations={"alignment_length": int(float(columns[3]))},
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
        return self.settings.nr_database if selected_program in {"blastp", "blastx"} else self.settings.nt_database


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
