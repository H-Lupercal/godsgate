from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess
import tempfile

from bioagent.config import AlignmentSettings
from bioagent.integrations.galaxy_tool_executor import GalaxyToolExecutor


class AlignmentUnavailableError(RuntimeError):
    """Raised when alignment tools are not installed or configured."""


@dataclass
class AlignmentController:
    settings: AlignmentSettings
    executor: GalaxyToolExecutor | None = None

    def run(self, sequences: list[tuple[str, str]], program: str | None = None) -> str:
        if not self.settings.enabled:
            raise AlignmentUnavailableError("Alignment support is disabled in configuration.")
        selected = (program or self.settings.preferred_program).lower()
        if self.executor is not None:
            if selected == "clustalo":
                raise AlignmentUnavailableError(
                    "No exact hosted Clustal Omega contract is configured; "
                    "Godsgate will not silently substitute MAFFT."
                )
            if selected != "mafft":
                raise AlignmentUnavailableError(
                    f"Unsupported hosted alignment program '{selected}'."
                )
            fasta = "".join(
                f">{identifier}\n{sequence}\n" for identifier, sequence in sequences
            )
            return self.executor.execute("mafft", {"sequences": fasta})["alignment"]
        if selected == "mafft":
            binary = self.settings.mafft_bin
            command_builder = self._mafft_command
        else:
            binary = self.settings.clustalo_bin
            command_builder = self._clustalo_command
        if shutil.which(binary) is None:
            raise AlignmentUnavailableError(f"{binary} is not available in PATH.")

        with tempfile.TemporaryDirectory(prefix="bioagent-align-") as tempdir:
            fasta_path = Path(tempdir) / "alignment_input.fasta"
            fasta_path.write_text(
                "".join(f">{identifier}\n{sequence}\n" for identifier, sequence in sequences),
                encoding="utf-8",
            )
            command = command_builder(binary, fasta_path)
            result = subprocess.run(command, check=True, capture_output=True, text=True)
            return result.stdout

    def _mafft_command(self, binary: str, fasta_path: Path) -> list[str]:
        return [binary, "--auto", str(fasta_path)]

    def _clustalo_command(self, binary: str, fasta_path: Path) -> list[str]:
        return [binary, "--force", "--infile", str(fasta_path), "--outfile", "-", "--outfmt", "fasta"]
