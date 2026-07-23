from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import tempfile
from typing import Any

from bioagent.config import Settings
from bioagent.integrations.galaxy import GalaxyClient, GalaxyIntegrationError, GalaxyService


class GalaxyToolUnavailableError(GalaxyIntegrationError):
    """The exact trusted hosted tool contract is not available."""


@dataclass(frozen=True)
class GalaxyToolContract:
    capability: str
    tool_id: str
    version: str
    input_map: dict[str, str]
    output_map: dict[str, str]
    parameters: dict[str, Any]
    validators: tuple[str, ...]
    allow_empty_roles: tuple[str, ...] = ()


CONTRACTS: dict[str, GalaxyToolContract] = {
    "mafft": GalaxyToolContract(
        capability="mafft",
        tool_id="toolshed.g2.bx.psu.edu/repos/rnateam/mafft/rbc_mafft/7.526+galaxy2",
        version="7.526+galaxy2",
        input_map={"sequences": "input|batches_0|inputs"},
        output_map={"alignment": "outputAlignment"},
        parameters={"input|mapping": "implicit", "outputFormat": ""},
        validators=("fasta",),
    ),
    "iqtree": GalaxyToolContract(
        capability="iqtree",
        tool_id="toolshed.g2.bx.psu.edu/repos/iuc/iqtree/iqtree/2.4.0+galaxy2",
        version="2.4.0+galaxy2",
        input_map={"alignment": "general_options|s"},
        output_map={"tree": "treefile", "report": "iqtree"},
        parameters={
            "general_options|seqtype": "AA",
            "general_options|short_alignments": True,
        },
        validators=("newick",),
    ),
    "hmmbuild": GalaxyToolContract(
        capability="hmmbuild",
        tool_id="toolshed.g2.bx.psu.edu/repos/iuc/hmmer_hmmbuild/hmmer_hmmbuild/3.4+galaxy0",
        version="3.4+galaxy0",
        input_map={"alignment": "msafile"},
        output_map={"profile": "hmmout"},
        parameters={},
        validators=("hmm3",),
    ),
    "hmmsearch": GalaxyToolContract(
        capability="hmmsearch",
        tool_id="toolshed.g2.bx.psu.edu/repos/iuc/hmmer_hmmsearch/hmmer_hmmsearch/3.4+galaxy0",
        version="3.4+galaxy0",
        input_map={"profile": "hmmfile", "targets": "seqdb"},
        output_map={"table": "tblout", "report": "output"},
        parameters={},
        validators=("hmmer_tblout",),
    ),
    "interproscan": GalaxyToolContract(
        capability="interproscan",
        tool_id="toolshed.g2.bx.psu.edu/repos/bgruening/interproscan/interproscan/5.59-91.0+galaxy3",
        version="5.59-91.0+galaxy3",
        input_map={"sequence": "input"},
        output_map={"domains": "outfile_tsv"},
        parameters={
            "seqtype": "p",
            "database": "5.59-91.0",
            "applications": ["Pfam"],
            "oformat": "TSV",
            "pathways": False,
            "goterms": True,
        },
        validators=("interpro_tsv",),
        allow_empty_roles=("domains",),
    ),
    # No exact GeneRax tool was visible on usegalaxy.org on 2026-07-21.
    # Keeping an empty ID makes the hosted blocker explicit and prevents fallback.
    "generax": GalaxyToolContract(
        capability="generax",
        tool_id="",
        version="",
        input_map={
            "alignment": "alignment",
            "species_tree": "species_tree",
            "mapping": "mapping",
        },
        output_map={"tree": "geneTree.newick", "events": "events"},
        parameters={},
        validators=("newick",),
    ),
}


for _program, _wrapper in {
    "blastn": "ncbi_blastn_wrapper",
    "blastp": "ncbi_blastp_wrapper",
    "blastx": "ncbi_blastx_wrapper",
    "tblastn": "ncbi_tblastn_wrapper",
}.items():
    CONTRACTS[_program] = GalaxyToolContract(
        capability=_program,
        tool_id=(
            "toolshed.g2.bx.psu.edu/repos/devteam/ncbi_blast_plus/"
            f"{_wrapper}/2.16.0+galaxy0"
        ),
        version="2.16.0+galaxy0",
        input_map={"query": "query"},
        output_map={"results": "output1"},
        parameters={
            "db_opts|db_opts_selector": "db",
            "output|out_format": "ext",
            "adv_opts|adv_opts_selector": "basic",
        },
        validators=("blast_tabular",),
    )


class GalaxyToolExecutor:
    def __init__(
        self,
        settings: Settings,
        *,
        client: GalaxyClient | None = None,
        contracts: dict[str, GalaxyToolContract] | None = None,
    ) -> None:
        self.settings = settings
        self.contracts = dict(contracts or CONTRACTS)
        if client is None:
            _server_name, client = GalaxyService(settings).client_for()
        self.client = client

    def execute(
        self,
        capability: str,
        inputs: dict[str, str],
        parameters: dict[str, object] | None = None,
    ) -> dict[str, str]:
        name = str(capability or "").strip().lower()
        contract = self.contracts.get(name)
        if contract is None or not contract.tool_id:
            raise GalaxyToolUnavailableError(
                f"No exact trusted Galaxy tool contract is available for '{name}'."
            )
        missing = sorted(set(contract.input_map) - set(inputs))
        if missing:
            raise ValueError(f"Galaxy {name} is missing input roles: {', '.join(missing)}")
        with tempfile.TemporaryDirectory(prefix=f"godsgate-galaxy-{name}-") as tempdir:
            root = Path(tempdir)
            input_paths: dict[str, Path] = {}
            for role, content in inputs.items():
                suffix = _input_suffix(role, content)
                path = root / f"{role}{suffix}"
                path.write_text(str(content), encoding="utf-8")
                input_paths[role] = path
            bound_parameters = dict(contract.parameters)
            bound_parameters.update(dict(parameters or {}))
            handle = self.client.submit_tool_run(
                tool_id=contract.tool_id,
                input_paths=input_paths,
                input_bindings=contract.input_map,
                parameter_bindings=bound_parameters,
                output_dir=root / "submitted",
                history_name=f"godsgate-{name}",
            )
            completed = self.client.wait_for_completion(handle)
            downloaded = self.client.collect_tool_outputs(
                completed,
                destination_dir=root / "results",
                output_expectations=contract.output_map,
            )
            outputs = {
                role: Path(path).read_text(encoding="utf-8", errors="replace")
                for role, path in downloaded.items()
            }
            missing_outputs = sorted(set(contract.output_map) - set(outputs))
            if missing_outputs:
                raise GalaxyIntegrationError(
                    f"Galaxy {name} did not produce required outputs: {', '.join(missing_outputs)}"
                )
            invalid_empty = sorted(
                role
                for role, value in outputs.items()
                if not value.strip() and role not in contract.allow_empty_roles
            )
            if invalid_empty:
                raise GalaxyIntegrationError(
                    f"Galaxy {name} returned empty required output artifacts: "
                    + ", ".join(invalid_empty)
                )
            return outputs


def _input_suffix(role: str, content: str) -> str:
    lowered = role.lower()
    if "tree" in lowered:
        return ".nwk"
    if "profile" in lowered or str(content).startswith("HMMER"):
        return ".hmm"
    if "mapping" in lowered:
        return ".txt"
    return ".fasta"
