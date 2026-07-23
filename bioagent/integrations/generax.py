from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess
import tempfile

from bioagent.config import GeneraxSettings
from bioagent.models import ReconciliationResult
from bioagent.integrations.galaxy_tool_executor import GalaxyToolExecutor
import json


class GeneraxUnavailableError(RuntimeError):
    """Raised when GeneRax is not installed or is disabled."""


class GeneraxPrerequisiteError(RuntimeError):
    """Raised when GeneRax inputs or outputs are insufficient."""


@dataclass
class GeneraxController:
    settings: GeneraxSettings
    executor: GalaxyToolExecutor | None = None

    def available(self) -> bool:
        return bool(self.settings.enabled and shutil.which(self.settings.generax_bin))

    def reconcile(
        self,
        alignment_fasta: str,
        species_tree_newick: str,
        gene_to_species: dict[str, str],
        starting_gene_tree_newick: str | None = None,
        family_name: str = "family_1",
    ) -> ReconciliationResult:
        if not str(species_tree_newick or "").strip():
            raise GeneraxPrerequisiteError("species_tree_required")
        if not gene_to_species:
            raise GeneraxPrerequisiteError("gene_to_species_mapping_required")
        if self.executor is not None:
            mapping = "".join(
                f"{gene} {species}\n" for gene, species in gene_to_species.items()
            )
            inputs = {
                "alignment": alignment_fasta,
                "species_tree": species_tree_newick,
                "mapping": mapping,
            }
            if starting_gene_tree_newick:
                inputs["starting_gene_tree"] = starting_gene_tree_newick
            outputs = self.executor.execute(
                "generax",
                inputs,
                {
                    "family_name": family_name,
                    "rec_model": self.settings.rec_model,
                    "strategy": self.settings.strategy,
                },
            )
            tree = outputs["tree"].strip()
            if not tree.endswith(";"):
                raise GeneraxPrerequisiteError("Galaxy GeneRax produced invalid Newick output.")
            try:
                events = json.loads(outputs.get("events", "{}"))
            except json.JSONDecodeError:
                events = {}
            return ReconciliationResult(
                program="Galaxy GeneRax",
                rec_model=self.settings.rec_model,
                family_name=family_name,
                reconciled_gene_tree_newick=tree,
                species_tree_newick=species_tree_newick,
                duplications=_optional_int(events.get("duplications")),
                transfers=_optional_int(events.get("transfers")),
                losses=_optional_int(events.get("losses")),
            )
        if not self.settings.enabled or shutil.which(self.settings.generax_bin) is None:
            raise GeneraxUnavailableError("GeneRax binary not found in PATH.")

        with tempfile.TemporaryDirectory(prefix="bioagent-generax-") as tempdir:
            root = Path(tempdir)
            species_path = root / "species.nwk"
            alignment_path = root / "aln.fasta"
            mapping_path = root / "mapping.link"
            families_path = root / "families.txt"
            prefix = root / "out"
            species_path.write_text(species_tree_newick, encoding="utf-8")
            alignment_path.write_text(alignment_fasta, encoding="utf-8")
            mapping_path.write_text(
                "".join(f"{gene} {species}\n" for gene, species in gene_to_species.items()),
                encoding="utf-8",
            )

            family_lines = [
                "[FAMILIES]",
                f"- {family_name}",
                f"alignment = {alignment_path}",
                f"mapping = {mapping_path}",
            ]
            if starting_gene_tree_newick:
                gene_tree_path = root / "genetree.nwk"
                gene_tree_path.write_text(starting_gene_tree_newick, encoding="utf-8")
                family_lines.append(f"starting_gene_tree = {gene_tree_path}")
            family_lines.append(f"subst_model = {self.settings.subst_model}")
            families_path.write_text("\n".join(family_lines) + "\n", encoding="utf-8")

            subprocess.run(
                [
                    self.settings.generax_bin,
                    "--families",
                    str(families_path),
                    "--species-tree",
                    str(species_path),
                    "--rec-model",
                    self.settings.rec_model,
                    "--strategy",
                    self.settings.strategy,
                    "--prefix",
                    str(prefix),
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=self.settings.timeout_seconds,
            )

            tree_path = prefix / "results" / family_name / "geneTree.newick"
            if not tree_path.is_file():
                tree_path = next(iter(prefix.rglob("geneTree.newick")), None)
            if tree_path is None or not tree_path.is_file():
                raise GeneraxPrerequisiteError("GeneRax produced no reconciled gene tree.")

            duplications: int | None = None
            transfers: int | None = None
            losses: int | None = None
            xml_path = next(iter(prefix.rglob("*_reconciliated.xml")), None)
            if xml_path is not None and xml_path.is_file():
                text = xml_path.read_text(encoding="utf-8", errors="replace")
                duplications = text.count("<duplication")
                transfers = text.count("<transferBack")
                losses = text.count("<loss")

            return ReconciliationResult(
                program="generax",
                rec_model=self.settings.rec_model,
                family_name=family_name,
                reconciled_gene_tree_newick=tree_path.read_text(encoding="utf-8").strip(),
                species_tree_newick=species_tree_newick,
                duplications=duplications,
                transfers=transfers,
                losses=losses,
            )


def _optional_int(value: object) -> int | None:
    try:
        return None if value is None else int(value)
    except (TypeError, ValueError):
        return None
