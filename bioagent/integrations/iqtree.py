from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from bioagent.config import IqtreeSettings
from bioagent.models import PhylogenyResult
from bioagent.integrations.galaxy_tool_executor import GalaxyToolExecutor


IQTREE_FALLBACK_BINS = ["iqtree2", "iqtree"]


class IqtreeUnavailableError(RuntimeError):
    """Raised when IQ-TREE is not installed or is disabled."""


class IqtreePrerequisiteError(RuntimeError):
    """Raised when IQ-TREE inputs or outputs are insufficient."""


@dataclass
class IqtreeController:
    settings: IqtreeSettings
    executor: GalaxyToolExecutor | None = None

    def resolve_binary(self) -> str | None:
        for name in [self.settings.iqtree_bin, *IQTREE_FALLBACK_BINS]:
            if name and shutil.which(name):
                return name
        return None

    def available(self) -> bool:
        return bool(self.settings.enabled and self.resolve_binary() is not None)

    def run(self, alignment_fasta: str, model: str | None = None) -> PhylogenyResult:
        if not self.settings.enabled:
            raise IqtreeUnavailableError("IQ-TREE is disabled in settings.")

        n_taxa = _count_fasta_records(alignment_fasta)
        if n_taxa < self.settings.min_sequences:
            raise IqtreePrerequisiteError(f"IQ-TREE requires at least {self.settings.min_sequences} sequences; got {n_taxa}.")

        if self.executor is not None:
            outputs = self.executor.execute(
                "iqtree",
                {"alignment": alignment_fasta},
                {"modelling_parameters|automatic_model|cond_model|m": model or self.settings.model},
            )
            newick = outputs["tree"].strip()
            if not newick.endswith(";") or "(" not in newick or ")" not in newick:
                raise IqtreePrerequisiteError("Galaxy IQ-TREE produced invalid Newick output.")
            return PhylogenyResult(
                program="Galaxy IQ-TREE",
                newick=newick,
                best_model=_parse_best_model_text(outputs.get("report", "")),
                n_taxa=n_taxa,
                ufboot_replicates=int(self.settings.ufboot_replicates),
                support_values_present=int(self.settings.ufboot_replicates) > 0,
            )

        binary = self.resolve_binary()
        if binary is None:
            raise IqtreeUnavailableError("IQ-TREE binary not found in PATH.")

        with tempfile.TemporaryDirectory(prefix="bioagent-iqtree-") as tempdir:
            root = Path(tempdir)
            fasta_path = root / "aln.fasta"
            prefix = root / "tree"
            fasta_path.write_text(alignment_fasta, encoding="utf-8")
            command = [
                binary,
                "-s",
                str(fasta_path),
                "-m",
                model or self.settings.model,
                "-T",
                str(self.settings.threads),
                "--prefix",
                str(prefix),
                "-redo",
            ]
            if int(self.settings.ufboot_replicates) > 0:
                command.extend(["-B", str(self.settings.ufboot_replicates)])
            subprocess.run(command, check=True, capture_output=True, text=True, timeout=self.settings.timeout_seconds)

            tree_path = prefix.with_suffix(".treefile")
            if not tree_path.is_file():
                raise IqtreePrerequisiteError("IQ-TREE produced no tree file.")
            newick = tree_path.read_text(encoding="utf-8").strip()
            best_model = _parse_best_model(prefix.with_suffix(".iqtree"))
            return PhylogenyResult(
                program=Path(binary).name,
                newick=newick,
                best_model=best_model,
                n_taxa=n_taxa,
                ufboot_replicates=int(self.settings.ufboot_replicates),
                support_values_present=int(self.settings.ufboot_replicates) > 0,
            )


def _count_fasta_records(text: str) -> int:
    return sum(1 for line in str(text or "").splitlines() if line.startswith(">"))


def _parse_best_model(path: Path) -> str:
    if not path.is_file():
        return ""
    match = re.search(r"Best-fit model according to BIC:\s*(\S+)", path.read_text(encoding="utf-8", errors="replace"))
    return match.group(1) if match else ""


def _parse_best_model_text(text: str) -> str:
    match = re.search(r"Best-fit model according to BIC:\s*(\S+)", str(text or ""))
    return match.group(1) if match else ""
