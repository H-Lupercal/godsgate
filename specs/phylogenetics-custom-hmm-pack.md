# Phylogenetics + Custom-HMM Runner Pack

## Summary

Add three new **local, subprocess-based scientific tool runners** to godsgate that
fill modalities the project currently reports as `BLOCKED`, and wire them into the
existing honesty gate so the project may make the corresponding scientific claims
**only when the tool is actually installed and actually ran**:

1. **IQ-TREE 3** — maximum-likelihood phylogenetic tree inference from a multiple
   sequence alignment. Satisfies the `phylogeny` capability.
2. **HMMER profile build/search** (`hmmbuild` + `hmmsearch`) — build a custom
   profile HMM from an alignment and search a sequence set against it. Satisfies the
   `profile_hmm_build_and_search` capability. (HMMER is already a dependency: the
   project already shells out to `hmmscan` in `bioagent/pipeline/domains.py`.)
3. **GeneRax** — species-tree-aware gene-tree reconciliation (gene duplication,
   transfer, loss). Runs **only** when the caller supplies a species tree and a
   gene→species mapping; otherwise it reports a transparent `BLOCKED` reason. Adds
   reconciliation evidence to the `phylogeny` capability.

All three follow godsgate's established runner pattern (Settings dataclass →
Controller in `bioagent/integrations/` → method on `AutonomousBioPipeline` →
`ToolSpec` in `bioagent/tools/registry.py`), and all three are GPL-licensed,
bioconda-installable, local CLI tools that require **no reference-database
download**.

The central, non-obvious part of this work is the **honesty-gate wiring** in
`bioagent/research/post_run_verification.py`: today, `phylogeny` and
`profile_hmm_build_and_search` are members of `NO_TOOL_CHECKS` and are therefore
unconditionally classified `blocked / "no_local_tool_integration"`. This spec moves
them out of `NO_TOOL_CHECKS` and makes them **capability-conditioned** (a check can
be feasible only when the binary is on `PATH`) and **artifact-conditioned**
(completed iff the run wrote the evidence artifact). Feasibility may still report
`inputs_available=false` when the tool exists but no alignment/homolog evidence is
available. This mirrors exactly how `multiple_sequence_alignment` already behaves.

## Constraints & Assumptions

1. **Planner role only / Codex executes.** This file is the complete instruction
   set. The executor has no other context.

2. **Honesty is mandatory and is the point of the feature.** A capability may be
   classified `feasible` **only** when `build_capability_status()` confirms the
   binary is resolvable on `PATH`; if the binary is present but no usable
   alignment/homolog evidence exists, report the check as not input-ready rather
   than pretending it can run. A capability may be classified `completed` **only**
   when the run produced the evidence artifact. When a binary is absent, the relevant
   check must remain `blocked` with a specific, tool-named `blocked_by` reason — never
   silently feasible. Do not relax any readiness gate. Do not auto-run any tool.

3. **Portability.** No absolute paths, no hardcoded device-specific paths. Every
   binary is referenced by a configurable name that defaults to the bare command
   (resolved via `shutil.which`), exactly like `BlastSettings.blastp_bin`,
   `AlignmentSettings.mafft_bin`, and `DomainSettings.hmmscan_bin`.

4. **No new network calls.** All three tools are local subprocesses. No remote APIs.

5. **No reference databases.** Unlike Pfam, none of these tools require a downloaded
   database. `hmmsearch` searches against a sequence set supplied at call time.

6. **Tools are agent-callable, not auto-run.** This spec adds the runners, the
   registry tools, the capability reporting, and the gate wiring. It does **not**
   change the existing "plan-only in v1; requires user confirmation" policy in
   `post_run_verification.py`, and it does **not** modify `decide_execution_mode` in
   `bioagent/research/execution.py` (the execution router). Whether the agent invokes
   these tools during a manuscript run, and the persistence of their artifacts during
   that run, is governed by the existing agent/workflow layer and is out of scope.
   Consequence: the **guaranteed** v1 behavior change is that `phylogeny` and
   `profile_hmm_build_and_search` move from `blocked → feasible` whenever the binaries
   are installed; the `completed` transition is fully wired and tested via artifacts,
   and fires automatically the moment an artifact is written to the run directory.

7. **GeneRax scope (decided).** v1 GeneRax = reconcile a single gene family against a
   **caller-provided** species tree + caller-provided gene→species mapping. If either
   is missing, raise `GeneraxPrerequisiteError`. SpeciesRax species-tree *inference*
   is explicitly out of scope (future phase).

8. **Binary name resolution.** IQ-TREE 3 may install as `iqtree3`, `iqtree2`, or
   `iqtree` depending on the channel. The IQ-TREE controller resolves the configured
   name first, then a fixed in-code fallback list `["iqtree2", "iqtree"]`. HMMER
   (`hmmbuild`, `hmmsearch`) and `generax` use their bare command names.

9. **Python / style.** Match the existing code: `from __future__ import annotations`,
   `@dataclass` controllers, `subprocess.run(..., check=True, capture_output=True,
   text=True)`, `tempfile.TemporaryDirectory(prefix="bioagent-...")`, raise a
   tool-specific `RuntimeError` subclass when unavailable. Target Python 3.11+
   (`tomllib` is already used in `config.py`).

10. **GeneRax input-format verification (executor action).** The GeneRax families-file
    block, the per-gene `gene species` mapping format, and the `--rec-model` /
    `--strategy` / `--prefix` flags specified below reflect GeneRax's documented
    interface, but GeneRax's exact mapping syntax and output layout vary slightly by
    release. During implementation, run `generax --help` and a tiny smoke reconciliation
    against the **installed** version; if it rejects the mapping/families format or
    writes the reconciled tree to a different relative path, adjust the file generation
    and the output-globbing **inside `GeneraxController` only** — do **not** change the
    `reconcile(...)` signature, the `ReconciliationResult` shape, or any other module.
    The `rglob("geneTree.newick")` / `rglob("*_reconciliated.xml")` fallbacks already
    tolerate layout differences. If GeneRax is not installed in the build environment,
    leave the documented format as written and rely on the install-gated integration
    test to validate it later.

**Open questions:** none. All decisions are fixed above.

## Affected Files

Create:
- `bioagent/integrations/iqtree.py` — IQ-TREE controller.
- `bioagent/integrations/hmmer_profile.py` — HMMER profile build/search controller.
- `bioagent/integrations/generax.py` — GeneRax reconciliation controller.
- `tests/test_integration_iqtree.py` — install-gated integration test.
- `tests/test_integration_hmmer_profile.py` — install-gated integration test.
- `tests/test_integration_generax.py` — install-gated integration test.
- `tests/test_phylogeny_hmm_controllers.py` — mocked-subprocess unit tests.
- `tests/test_phylogeny_hmm_capability_gate.py` — gate behavior tests.

Modify:
- `bioagent/config.py` — add `IqtreeSettings`, `ProfileHmmSettings`, `GeneraxSettings`;
  register them on `Settings`, in `Settings.load`, and in `settings_to_toml`.
- `bioagent/models.py` — add result dataclasses.
- `bioagent/controller.py` — import + instantiate controllers; add pipeline methods.
- `bioagent/tools/registry.py` — register three new `ToolSpec`s.
- `bioagent/research/execution.py` — extend `build_capability_status()` with
  `phylogeny`, `profile_hmm`, `reconciliation` entries; add `import shutil`.
- `bioagent/research/post_run_verification.py` — move two checks out of
  `NO_TOOL_CHECKS`; add capability-conditioned feasibility and artifact-conditioned
  completion; extend `_all_relevant_checks`; add artifact-name mappings; update
  docstring + limitations text.
- `configs/system.example.toml` — add `[iqtree]`, `[profile_hmm]`, `[generax]`
  sections.

Do **not** modify `decide_execution_mode` or any readiness/submission logic.

## Public Interfaces

### `bioagent/config.py` — new settings dataclasses

Add after `AlignmentSettings` (current line ~227), before `HermesSettings`:

```python
@dataclass
class IqtreeSettings:
    enabled: bool = True
    iqtree_bin: str = "iqtree3"
    model: str = "MFP"            # ModelFinder Plus; or a fixed model e.g. "LG+G4"
    ufboot_replicates: int = 1000  # IQ-TREE -B; 0 disables ultrafast bootstrap
    threads: str = "AUTO"          # IQ-TREE -T
    min_sequences: int = 4         # IQ-TREE requires >= 4 taxa for a tree
    timeout_seconds: int = 1800


@dataclass
class ProfileHmmSettings:
    enabled: bool = True
    hmmbuild_bin: str = "hmmbuild"
    hmmsearch_bin: str = "hmmsearch"
    evalue_threshold: float = 1e-5  # hmmsearch -E
    timeout_seconds: int = 600


@dataclass
class GeneraxSettings:
    enabled: bool = True
    generax_bin: str = "generax"
    rec_model: str = "UndatedDTL"  # UndatedDL | UndatedDTL
    subst_model: str = "LG+G"
    strategy: str = "SPR"          # EVAL | SPR
    timeout_seconds: int = 1800
```

On the `Settings` dataclass (current line ~420), add three fields after
`alignment: AlignmentSettings = ...`:

```python
    iqtree: IqtreeSettings = field(default_factory=IqtreeSettings)
    profile_hmm: ProfileHmmSettings = field(default_factory=ProfileHmmSettings)
    generax: GeneraxSettings = field(default_factory=GeneraxSettings)
```

In `Settings.load` (current line ~446), add three constructor kwargs alongside the
existing `alignment=...` line, using the same `_filter_known_keys` helper:

```python
            iqtree=IqtreeSettings(**_filter_known_keys(IqtreeSettings, raw.get("iqtree", {}))),
            profile_hmm=ProfileHmmSettings(**_filter_known_keys(ProfileHmmSettings, raw.get("profile_hmm", {}))),
            generax=GeneraxSettings(**_filter_known_keys(GeneraxSettings, raw.get("generax", {}))),
```

In `settings_to_toml` (current line ~468), add three entries to the `sections` dict
after `"alignment": settings.alignment.__dict__,`:

```python
        "iqtree": settings.iqtree.__dict__,
        "profile_hmm": settings.profile_hmm.__dict__,
        "generax": settings.generax.__dict__,
```

### `bioagent/models.py` — new result dataclasses

Add after `AlignmentSummary`:

```python
@dataclass
class PhylogenyResult:
    program: str                 # e.g. "iqtree3"
    newick: str                  # tree (with branch supports if ufboot ran)
    best_model: str              # e.g. "LG+G4"; "" if not parsed
    n_taxa: int
    ufboot_replicates: int       # 0 if disabled
    support_values_present: bool


@dataclass
class ProfileHmmHit:
    target_name: str
    accession: str | None
    evalue: float
    score: float
    description: str


@dataclass
class ProfileHmmResult:
    profile_name: str
    n_sequences_in_alignment: int
    hmm_path: str | None         # stable path to the built .hmm if persisted; otherwise None
    searched: bool               # whether a hmmsearch was run
    hits: list[ProfileHmmHit] = field(default_factory=list)


@dataclass
class ReconciliationResult:
    program: str                 # "generax"
    rec_model: str               # e.g. "UndatedDTL"
    family_name: str
    reconciled_gene_tree_newick: str
    species_tree_newick: str
    duplications: int | None     # None if event counts could not be parsed
    transfers: int | None
    losses: int | None
```

`field` and `dataclass` are already imported in `models.py`.

### `bioagent/integrations/iqtree.py`

```python
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from bioagent.config import IqtreeSettings
from bioagent.models import PhylogenyResult

IQTREE_FALLBACK_BINS = ["iqtree2", "iqtree"]


class IqtreeUnavailableError(RuntimeError):
    """Raised when IQ-TREE is not installed or is disabled."""


class IqtreePrerequisiteError(RuntimeError):
    """Raised when inputs are insufficient (e.g. too few taxa)."""


@dataclass
class IqtreeController:
    settings: IqtreeSettings

    def resolve_binary(self) -> str | None:
        candidates = [self.settings.iqtree_bin, *IQTREE_FALLBACK_BINS]
        for name in candidates:
            if name and shutil.which(name):
                return name
        return None

    def available(self) -> bool:
        return bool(self.settings.enabled and self.resolve_binary() is not None)

    def run(self, alignment_fasta: str, model: str | None = None) -> PhylogenyResult:
        ...
```

Behavior of `run`:
1. If `not self.settings.enabled` or `resolve_binary() is None`, raise
   `IqtreeUnavailableError("IQ-TREE binary not found in PATH.")`.
2. Count sequences in `alignment_fasta` by counting lines beginning with `>`. If the
   count `< self.settings.min_sequences`, raise
   `IqtreePrerequisiteError(f"IQ-TREE requires at least {min_sequences} sequences; got {n}.")`.
3. In a `tempfile.TemporaryDirectory(prefix="bioagent-iqtree-")`, write
   `alignment_fasta` to `aln.fasta`. Build command:
   `[binary, "-s", "<dir>/aln.fasta", "-m", model or settings.model, "-T", settings.threads, "--prefix", "<dir>/tree", "-redo"]`.
   If `settings.ufboot_replicates > 0`, append `["-B", str(settings.ufboot_replicates)]`.
   (`-B` ultrafast bootstrap is what writes branch supports; it also requires ≥4 taxa,
   already enforced.)
4. `subprocess.run(command, check=True, capture_output=True, text=True, timeout=settings.timeout_seconds)`.
5. Read `<dir>/tree.treefile` → `newick`. If the file is missing, raise
   `IqtreePrerequisiteError("IQ-TREE produced no tree file.")`.
6. Read `<dir>/tree.iqtree` if present and extract the best model with regex
   `re.search(r"Best-fit model according to BIC:\s*(\S+)", text)`; `best_model` is the
   captured group or `""`.
7. Return `PhylogenyResult(program=binary_basename, newick=newick, best_model=...,
   n_taxa=n, ufboot_replicates=settings.ufboot_replicates,
   support_values_present=settings.ufboot_replicates > 0)`.

### `bioagent/integrations/hmmer_profile.py`

```python
class ProfileHmmUnavailableError(RuntimeError):
    """Raised when HMMER (hmmbuild/hmmsearch) is unavailable or disabled."""


@dataclass
class ProfileHmmController:
    settings: ProfileHmmSettings

    def available(self) -> bool:
        return bool(
            self.settings.enabled
            and shutil.which(self.settings.hmmbuild_bin)
            and shutil.which(self.settings.hmmsearch_bin)
        )

    def build_and_search(
        self,
        alignment_fasta: str,
        sequences_fasta: str | None = None,
        profile_name: str = "custom",
    ) -> ProfileHmmResult:
        ...
```

Behavior of `build_and_search`:
1. If `not available()`, raise
   `ProfileHmmUnavailableError("hmmbuild/hmmsearch not found in PATH.")`.
2. In a `tempfile.TemporaryDirectory(prefix="bioagent-hmmprofile-")`:
   - Write `alignment_fasta` to `aln.fasta`. Count `>`-prefixed lines →
     `n_sequences_in_alignment`.
   - Build the profile: `[hmmbuild_bin, "-n", profile_name, "<dir>/profile.hmm", "<dir>/aln.fasta"]`
     via `subprocess.run(..., check=True, capture_output=True, text=True, timeout=...)`.
     (`hmmbuild` auto-detects aligned-FASTA input.)
   - Do not return a dead temp path. Because v1 does not persist the built profile
     outside the temporary directory, set `hmm_path = None`. A future artifact writer
     may copy `profile.hmm` into the run directory and populate this field with that
     stable path.
   - If `sequences_fasta` is `None`: return
     `ProfileHmmResult(profile_name, n_sequences_in_alignment, hmm_path, searched=False, hits=[])`.
   - Else write `sequences_fasta` to `targets.fasta` and run
     `[hmmsearch_bin, "--tblout", "<dir>/hits.tblout", "-E", str(settings.evalue_threshold), "<dir>/profile.hmm", "<dir>/targets.fasta"]`.
   - Parse `hits.tblout` (see parser below) → `list[ProfileHmmHit]`.
   - Return `ProfileHmmResult(..., searched=True, hits=hits)`.

`--tblout` parser (per-sequence table; whitespace-split; skip blank lines and lines
starting with `#`; require `len(columns) >= 19`):
- `target_name = columns[0]`
- `accession = None if columns[1] == "-" else columns[1]`
- `evalue = float(columns[4])`  (full-sequence E-value)
- `score = float(columns[5])`   (full-sequence bit score)
- `description = " ".join(columns[18:])`

### `bioagent/integrations/generax.py`

```python
class GeneraxUnavailableError(RuntimeError):
    """Raised when GeneRax is not installed or disabled."""


class GeneraxPrerequisiteError(RuntimeError):
    """Raised when a required input (species tree / mapping) is missing."""


@dataclass
class GeneraxController:
    settings: GeneraxSettings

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
        ...
```

Behavior of `reconcile`:
1. If `not self.settings.enabled` or `shutil.which(generax_bin) is None`, raise
   `GeneraxUnavailableError("GeneRax binary not found in PATH.")`.
2. If `not species_tree_newick.strip()`, raise
   `GeneraxPrerequisiteError("species_tree_required")`.
3. If `not gene_to_species`, raise
   `GeneraxPrerequisiteError("gene_to_species_mapping_required")`.
4. In a `tempfile.TemporaryDirectory(prefix="bioagent-generax-")` (call it `D`):
   - Write `species_tree_newick` to `D/species.nwk`.
   - Write `alignment_fasta` to `D/aln.fasta`.
   - Write the mapping file `D/mapping.link`, **one gene per line**, format
     `f"{gene} {species}\n"` for each `gene, species` in `gene_to_species.items()`.
     (GeneRax accepts the per-gene `gene species` mapping format.)
   - If `starting_gene_tree_newick`, write it to `D/genetree.nwk`.
   - Write the families file `D/families.txt` with exactly:
     ```
     [FAMILIES]
     - {family_name}
     alignment = {D}/aln.fasta
     mapping = {D}/mapping.link
     subst_model = {settings.subst_model}
     ```
     and, only if a starting gene tree was provided, an additional line
     `starting_gene_tree = {D}/genetree.nwk` placed before `subst_model`.
   - Command:
     `[generax_bin, "--families", "{D}/families.txt", "--species-tree", "{D}/species.nwk", "--rec-model", settings.rec_model, "--strategy", settings.strategy, "--prefix", "{D}/out"]`.
   - `subprocess.run(..., check=True, capture_output=True, text=True, timeout=settings.timeout_seconds)`.
5. Locate the reconciled gene tree by globbing, in order of preference:
   `D/out/results/{family_name}/geneTree.newick`, else the first match of
   `Path(D, "out").rglob("geneTree.newick")`. If none found, raise
   `GeneraxPrerequisiteError("GeneRax produced no reconciled gene tree.")`. Read it →
   `reconciled_gene_tree_newick`.
6. Parse event counts (best-effort; never fatal). Find the first match of
   `Path(D, "out").rglob("*_reconciliated.xml")` (RecPhyloXML). If found, read the
   text and count, case-sensitively, the occurrences of the substrings (count opening
   tags, tolerant of attributes — count `"<duplication"`, `"<transferBack"`,
   `"<loss"`):
   - `duplications = text.count("<duplication")`
   - `transfers = text.count("<transferBack")`
   - `losses = text.count("<loss")`
   If no RecPhyloXML file exists, set all three to `None`.
7. Return `ReconciliationResult(program="generax", rec_model=settings.rec_model,
   family_name=family_name, reconciled_gene_tree_newick=...,
   species_tree_newick=species_tree_newick, duplications=..., transfers=...,
   losses=...)`.

### `bioagent/controller.py` — wiring

Add imports near the other integration imports (lines ~22–28):

```python
from bioagent.integrations.iqtree import IqtreeController
from bioagent.integrations.hmmer_profile import ProfileHmmController
from bioagent.integrations.generax import GeneraxController
```

Add to `models` import (line 25) the new result types:
`PhylogenyResult, ProfileHmmResult, ReconciliationResult`.

In `__post_init__` (after `self.alignment = AlignmentController(...)`, line ~59):

```python
        self.iqtree = IqtreeController(self.settings.iqtree)
        self.profile_hmm = ProfileHmmController(self.settings.profile_hmm)
        self.generax = GeneraxController(self.settings.generax)
```

Add methods (place after `run_alignment`, line ~115):

```python
    def run_phylogeny(self, alignment: str, model: str | None = None) -> PhylogenyResult:
        return self.iqtree.run(alignment, model=model)

    def build_profile_hmm(
        self,
        alignment: str,
        sequences: str | None = None,
        profile_name: str = "custom",
    ) -> ProfileHmmResult:
        return self.profile_hmm.build_and_search(alignment, sequences, profile_name=profile_name)

    def reconcile_gene_tree(
        self,
        alignment: str,
        species_tree: str,
        gene_to_species: dict[str, str],
        starting_gene_tree: str | None = None,
        family_name: str = "family_1",
    ) -> ReconciliationResult:
        return self.generax.reconcile(
            alignment,
            species_tree,
            gene_to_species,
            starting_gene_tree_newick=starting_gene_tree,
            family_name=family_name,
        )
```

### `bioagent/tools/registry.py` — three new ToolSpecs

Register these inside `build_tool_registry`, immediately after the `run_alignment`
registration block (current line ~436). Use `to_jsonable`-friendly handlers that
return dataclasses (the registry returns whatever the handler returns; existing
handlers return dataclass lists, so returning dataclasses is consistent).

```python
    registry.register(
        ToolSpec(
            name="run_phylogeny",
            description="Infer a maximum-likelihood phylogenetic tree from an alignment using IQ-TREE.",
            parameters={"alignment": "str", "model": "str|None"},
            input_schema={
                "type": "object",
                "required": ["alignment"],
                "properties": {
                    "alignment": {"type": "string", "description": "Aligned sequences in FASTA format (e.g. run_alignment output)."},
                    "model": {"type": ["string", "null"], "description": "IQ-TREE -m model; null uses ModelFinder (MFP)."},
                },
                "additionalProperties": False,
            },
            output_schema={
                "type": "object",
                "required": ["program", "newick", "n_taxa"],
                "properties": {
                    "program": {"type": "string"},
                    "newick": {"type": "string"},
                    "best_model": {"type": "string"},
                    "n_taxa": {"type": "integer"},
                    "ufboot_replicates": {"type": "integer"},
                    "support_values_present": {"type": "boolean"},
                },
            },
            errors=[
                {"type": "IqtreeUnavailableError", "when": "IQ-TREE is not installed or is disabled."},
                {"type": "IqtreePrerequisiteError", "when": "Fewer than the minimum required taxa, or no tree produced."},
            ],
            handler=lambda alignment, model=None: pipeline.run_phylogeny(alignment, model),
        )
    )
    registry.register(
        ToolSpec(
            name="build_profile_hmm",
            description="Build a custom profile HMM from an alignment (hmmbuild) and optionally search a sequence set against it (hmmsearch).",
            parameters={"alignment": "str", "sequences": "str|None", "profile_name": "str|None"},
            input_schema={
                "type": "object",
                "required": ["alignment"],
                "properties": {
                    "alignment": {"type": "string", "description": "Aligned sequences in FASTA format."},
                    "sequences": {"type": ["string", "null"], "description": "FASTA sequence set to search the profile against; null builds only."},
                    "profile_name": {"type": ["string", "null"]},
                },
                "additionalProperties": False,
            },
            output_schema={
                "type": "object",
                "required": ["profile_name", "searched", "hits"],
                "properties": {
                    "profile_name": {"type": "string"},
                    "n_sequences_in_alignment": {"type": "integer"},
                    "hmm_path": {"type": ["string", "null"]},
                    "searched": {"type": "boolean"},
                    "hits": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "target_name": {"type": "string"},
                                "accession": {"type": ["string", "null"]},
                                "evalue": {"type": "number"},
                                "score": {"type": "number"},
                                "description": {"type": "string"},
                            },
                        },
                    },
                },
            },
            errors=[
                {"type": "ProfileHmmUnavailableError", "when": "hmmbuild/hmmsearch are not installed or are disabled."},
            ],
            handler=lambda alignment, sequences=None, profile_name="custom": pipeline.build_profile_hmm(alignment, sequences, profile_name=profile_name),
        )
    )
    registry.register(
        ToolSpec(
            name="reconcile_gene_tree",
            description="Reconcile a gene family against a provided species tree with GeneRax (duplication/transfer/loss).",
            parameters={
                "alignment": "str",
                "species_tree": "str",
                "gene_to_species": "dict[str, str]",
                "starting_gene_tree": "str|None",
                "family_name": "str|None",
            },
            input_schema={
                "type": "object",
                "required": ["alignment", "species_tree", "gene_to_species"],
                "properties": {
                    "alignment": {"type": "string"},
                    "species_tree": {"type": "string", "description": "Species tree in Newick format."},
                    "gene_to_species": {"type": "object", "additionalProperties": {"type": "string"}, "description": "Maps each gene/sequence id in the alignment to a species id present in the species tree."},
                    "starting_gene_tree": {"type": ["string", "null"]},
                    "family_name": {"type": ["string", "null"]},
                },
                "additionalProperties": False,
            },
            output_schema={
                "type": "object",
                "required": ["program", "reconciled_gene_tree_newick"],
                "properties": {
                    "program": {"type": "string"},
                    "rec_model": {"type": "string"},
                    "family_name": {"type": "string"},
                    "reconciled_gene_tree_newick": {"type": "string"},
                    "species_tree_newick": {"type": "string"},
                    "duplications": {"type": ["integer", "null"]},
                    "transfers": {"type": ["integer", "null"]},
                    "losses": {"type": ["integer", "null"]},
                },
            },
            errors=[
                {"type": "GeneraxUnavailableError", "when": "GeneRax is not installed or is disabled."},
                {"type": "GeneraxPrerequisiteError", "when": "Missing species tree or gene→species mapping, or no reconciled tree produced."},
            ],
            handler=lambda alignment, species_tree, gene_to_species, starting_gene_tree=None, family_name="family_1": pipeline.reconcile_gene_tree(alignment, species_tree, gene_to_species, starting_gene_tree=starting_gene_tree, family_name=family_name),
        )
    )
```

### `bioagent/research/execution.py` — capability reporting

1. Add `import shutil` to the import block at the top of the file.
2. Add a module-level helper (near the other private helpers):

```python
def _iqtree_binary_ready(settings: Settings) -> bool:
    candidates = [settings.iqtree.iqtree_bin, "iqtree2", "iqtree"]
    return any(bool(name) and shutil.which(name) is not None for name in candidates)
```

3. In `build_capability_status` (line ~378), add three entries to the `statuses`
   dict (after the `"alignment"` entry, line ~420):

```python
        "phylogeny": {
            "configured": settings.iqtree.enabled,
            "ready": bool(settings.iqtree.enabled and _iqtree_binary_ready(settings)),
            "tool": "IQ-TREE",
        },
        "profile_hmm": {
            "configured": settings.profile_hmm.enabled,
            "ready": bool(
                settings.profile_hmm.enabled
                and shutil.which(settings.profile_hmm.hmmbuild_bin)
                and shutil.which(settings.profile_hmm.hmmsearch_bin)
            ),
            "tool": "HMMER (hmmbuild/hmmsearch)",
        },
        "reconciliation": {
            "configured": settings.generax.enabled,
            "ready": bool(settings.generax.enabled and shutil.which(settings.generax.generax_bin)),
            "tool": "GeneRax",
        },
```

### `bioagent/research/post_run_verification.py` — honesty-gate wiring

1. Change `NO_TOOL_CHECKS` (line ~43) to remove the two now-implemented checks:

```python
NO_TOOL_CHECKS = {CHECK_TOPOLOGY, CHECK_COILEDCOIL, CHECK_SYNTENY, CHECK_PARTNER}
CONDITIONAL_TOOL_CHECKS = {CHECK_PHYLOGENY, CHECK_PROFILEHMM}
```

2. Keep `CANDIDATE_TOOLS` as-is (it already lists IQ-TREE for phylogeny and
   hmmbuild/hmmsearch for profile-HMM). Update `CANDIDATE_TOOLS[CHECK_PHYLOGENY]` to
   `["IQ-TREE (run_phylogeny)", "GeneRax reconciliation (reconcile_gene_tree)"]` and
   `CANDIDATE_TOOLS[CHECK_PROFILEHMM]` to
   `["hmmbuild + hmmsearch (build_profile_hmm)"]`.

3. In `_classify_check` (line ~478), **after** the
   `if check in NO_TOOL_CHECKS: return {"state": "blocked", "blocked_by": "no_local_tool_integration"}`
   block and **after** `capability = _dict(inputs.capability_status)` is assigned,
   add two branches:

```python
    if check == CHECK_PHYLOGENY:
        if bool(_dict(capability.get("phylogeny")).get("ready")):
            return {"state": "feasible", "expected_artifacts": ["analysis/phylogeny_summary.json"], "inputs_available": True}
        return {"state": "blocked", "blocked_by": "phylogeny_tool_unavailable"}
    if check == CHECK_PROFILEHMM:
        if bool(_dict(capability.get("profile_hmm")).get("ready")):
            return {"state": "feasible", "expected_artifacts": ["analysis/profile_hmm_summary.json"], "inputs_available": True}
        return {"state": "blocked", "blocked_by": "profile_hmm_tool_unavailable"}
```

4. In `_check_completed` (line ~508), add two branches (place alongside the
   `CHECK_ALIGNMENT` branch, using the same `analysis = _dict(inputs.analysis_summary)`
   already in scope):

```python
    if check == CHECK_PHYLOGENY:
        if analysis.get("phylogeny"):
            return True
        if inputs.run_dir and (Path(inputs.run_dir) / "analysis" / "phylogeny_summary.json").exists():
            return True
        return False
    if check == CHECK_PROFILEHMM:
        if analysis.get("profile_hmm"):
            return True
        if inputs.run_dir and (Path(inputs.run_dir) / "analysis" / "profile_hmm_summary.json").exists():
            return True
        return False
```

5. In `_all_relevant_checks` (line ~470), change the loop to also scan the new
   conditional checks so a completed phylogeny/profile-HMM run surfaces even when not
   strictly required:

```python
    for check in REAL_TOOL_CHECKS | CONDITIONAL_TOOL_CHECKS:
        if _check_completed(check, inputs, set()):
            checks.add(check)
```

6. In `_artifact_for_check` (line ~621; an `if`/`if` chain ending in
   `return "analysis/post_run_verification_plan.json"`), add two branches **before**
   that final `return`:

```python
    if check == CHECK_PHYLOGENY:
        return "analysis/phylogeny_summary.json"
    if check == CHECK_PROFILEHMM:
        return "analysis/profile_hmm_summary.json"
```

7. In `build_post_run_verification_plan`, update the `completed_checks` filter
   (current line ~145) so a completed conditional check is reported even when it was
   not a required check. Change:
   `if payload.get("state") == "completed" and (check in required_checks or check in REAL_TOOL_CHECKS)`
   to:
   `if payload.get("state") == "completed" and (check in required_checks or check in REAL_TOOL_CHECKS or check in CONDITIONAL_TOOL_CHECKS)`.

8. Update the module docstring (lines ~21–25) and the limitations sentence at
   line ~576. The docstring's tool-reality paragraph must read that topology,
   coiled-coil prediction, family-scale synteny, and partner-gene classification are
   blocked until local integrations exist — **removing** phylogeny and custom
   profile-HMM from that blocked list (they now have runners). The limitations
   sentence at ~576 must become:
   `"membrane topology, coiled-coil, family-scale synteny, and partner-gene classification checks require tool integrations not present in this deployment"`
   (drop "phylogeny" and "custom profile-HMM").

### `configs/system.example.toml` — new sections

Append after the existing `[alignment]` section, mirroring the dataclass defaults:

```toml
[iqtree]
enabled = true
iqtree_bin = "iqtree3"
model = "MFP"
ufboot_replicates = 1000
threads = "AUTO"
min_sequences = 4
timeout_seconds = 1800

[profile_hmm]
enabled = true
hmmbuild_bin = "hmmbuild"
hmmsearch_bin = "hmmsearch"
evalue_threshold = 1e-05
timeout_seconds = 600

[generax]
enabled = true
generax_bin = "generax"
rec_model = "UndatedDTL"
subst_model = "LG+G"
strategy = "SPR"
timeout_seconds = 1800
```

## Implementation Plan

Steps 1–4 are independent and may be done in parallel; steps 5–7 depend on them.

1. **config.py** — add the three settings dataclasses + wire into `Settings`,
   `Settings.load`, `settings_to_toml`. Add the `configs/system.example.toml` sections.
2. **models.py** — add the four result dataclasses.
3. **Controllers** — create `iqtree.py`, `hmmer_profile.py`, `generax.py` (parallel).
4. **controller.py** — imports, `__post_init__` instantiation, three pipeline methods.
5. **registry.py** — register the four `ToolSpec`s (depends on 4).
6. **execution.py** — `import shutil`, `_iqtree_binary_ready`, three `statuses`
   entries (depends on 1).
7. **post_run_verification.py** — the gate wiring (depends on 6). This is the step
   that converts `blocked → feasible/completed`. Do it last and test it hardest.
8. **Tests** — unit, integration (install-gated), and gate tests (see Test Plan).

## Error Handling

| Failure mode | Behavior |
|---|---|
| IQ-TREE binary absent / `enabled=false` | `IqtreeController.run` raises `IqtreeUnavailableError`. Capability `phylogeny.ready=false`. Gate: `CHECK_PHYLOGENY → blocked / "phylogeny_tool_unavailable"`. |
| Alignment has `< min_sequences` taxa | `IqtreePrerequisiteError`. |
| IQ-TREE runs but writes no `.treefile` | `IqtreePrerequisiteError("IQ-TREE produced no tree file.")`. |
| hmmbuild/hmmsearch absent / disabled | `ProfileHmmController.build_and_search` raises `ProfileHmmUnavailableError`. Capability `profile_hmm.ready=false`. Gate: `CHECK_PROFILEHMM → blocked / "profile_hmm_tool_unavailable"`. |
| `build_profile_hmm` called with `sequences=None` | Builds the profile, returns `searched=false`, `hits=[]`. Not an error. |
| GeneRax binary absent / disabled | `GeneraxUnavailableError`. Capability `reconciliation.ready=false`. |
| GeneRax called without species tree | `GeneraxPrerequisiteError("species_tree_required")`. |
| GeneRax called without mapping | `GeneraxPrerequisiteError("gene_to_species_mapping_required")`. |
| GeneRax runs but no reconciled tree found | `GeneraxPrerequisiteError("GeneRax produced no reconciled gene tree.")`. |
| GeneRax RecPhyloXML absent | Event counts are `None` (not fatal); reconciled tree still returned. |
| Any subprocess exceeds its timeout | `subprocess.TimeoutExpired` propagates (consistent with existing controllers, which do not catch it). |

A non-zero subprocess exit raises `subprocess.CalledProcessError` (from `check=True`),
consistent with the existing `AlignmentController`/`DomainAnnotator`. Do not swallow it.

## Test Plan

All tests use `unittest` (match `tests/test_integration_alignment.py`). No network.

**`tests/test_phylogeny_hmm_controllers.py` (unit, mocked subprocess — always run):**
- Patch `bioagent.integrations.iqtree.subprocess.run` and `shutil.which` so the binary
  resolves; create a fake tempdir `tree.treefile` + `tree.iqtree` by patching, or use
  `monkeypatch`-style side effects that write the expected files into the tempdir the
  controller creates. Assert `run` returns a `PhylogenyResult` with parsed `newick`,
  `best_model` (from a fixture `tree.iqtree` containing
  `"Best-fit model according to BIC: LG+G4"`), and `n_taxa` from the input.
- Assert `IqtreeController.run` raises `IqtreeUnavailableError` when `shutil.which`
  returns `None` for all candidates, and `IqtreePrerequisiteError` when the alignment
  has `< min_sequences` records.
- `ProfileHmmController`: feed a fixture `--tblout` file through the parser and assert
  the `ProfileHmmHit` fields (`target_name`, `accession` with `-`→`None`, `evalue`,
  `score`, `description`). Assert `searched=False` path when `sequences=None`.
- `GeneraxController`: assert `GeneraxPrerequisiteError` for empty species tree and
  empty mapping **without** invoking the binary. With `subprocess.run` patched and a
  fixture `geneTree.newick` + RecPhyloXML written into the output dir, assert
  `ReconciliationResult` parses D/T/L counts from substring counts, and yields `None`
  counts when no XML is present.

**`tests/test_integration_iqtree.py` / `test_integration_hmmer_profile.py` /
`test_integration_generax.py` (install-gated):**
- Decorate with `@unittest.skipUnless(shutil.which("iqtree3") or shutil.which("iqtree2") or shutil.which("iqtree"), "IQ-TREE not installed")` etc.
- IQ-TREE: build a 4-sequence aligned FASTA, run `IqtreeController.run`, assert the
  returned `newick` contains all four taxon names and parentheses.
- HMMER: build a small alignment, run `build_and_search` with a 2-sequence target set
  containing one obvious match; assert at least one `ProfileHmmHit`.
- GeneRax: gate on `shutil.which("generax")`; supply a tiny 3-leaf species tree, a
  matching 3-gene alignment, and a `gene_to_species` mapping; assert a non-empty
  reconciled Newick is returned.

**`tests/test_phylogeny_hmm_capability_gate.py` (gate behavior — always run):**
- Build a `Settings` with `iqtree.enabled=True`; monkeypatch `shutil.which` so
  `iqtree3` resolves and `hmmbuild`/`hmmsearch` resolve. Call `build_capability_status`
  and assert `phylogeny.ready is True`, `profile_hmm.ready is True`.
- With `shutil.which` returning `None`, assert both `ready` are `False`.
- Construct `PostRunVerificationInputs` (import the dataclass). It is a frozen
  dataclass with these **required** fields — supply minimal values for all of them:
  `request_text=""`, `intent_contract=None`, `readiness_tiers={}`,
  `submission_readiness={}`, `evidence_check={}`, `novelty_check={}`,
  `execution_decision={}`, `analysis_summary={}`, `execution_summary={}`,
  `capability_status={...}`, `claims=[]`, `novelty_claims=[]`, `manuscript_text=""`
  (optional: `galaxy_jobs=[]`, `run_dir=None`). Set `capability_status` so
  `phylogeny.ready=True` and `profile_hmm.ready=True`, and call
  `_classify_check(CHECK_PHYLOGENY, inputs, set())` /
  `_classify_check(CHECK_PROFILEHMM, ...)`; assert `state=="feasible"`. With
  `ready=False`, assert `state=="blocked"` and `blocked_by` is
  `"phylogeny_tool_unavailable"` / `"profile_hmm_tool_unavailable"` (**not**
  `"no_local_tool_integration"`).
- Completion: set `inputs.run_dir` to a tempdir containing
  `analysis/phylogeny_summary.json`; assert `_classify_check(CHECK_PHYLOGENY, ...)`
  returns `state=="completed"`. Repeat for profile-HMM.
- Regression: assert `CHECK_TOPOLOGY` and `CHECK_COILEDCOIL` are **still**
  `blocked / "no_local_tool_integration"` (the rest of `NO_TOOL_CHECKS` is unchanged).

**Full suite:** run `python -m pytest -q` (or the repo's configured runner) and
confirm no existing test regresses — in particular `tests/test_research_execution.py`
and any post-run-verification test, since `build_capability_status` and
`post_run_verification` are modified.

## Acceptance Criteria

- [ ] `bioagent/integrations/iqtree.py`, `hmmer_profile.py`, `generax.py` exist with
      the controllers and error classes named above, each gating on `shutil.which`.
- [ ] `IqtreeSettings`, `ProfileHmmSettings`, `GeneraxSettings` exist in `config.py`,
      are fields on `Settings`, are constructed in `Settings.load` via
      `_filter_known_keys`, and appear in `settings_to_toml`'s `sections` dict.
- [ ] `configs/system.example.toml` has `[iqtree]`, `[profile_hmm]`, `[generax]`
      sections matching the dataclass defaults; the example config still loads via
      `Settings.load`.
- [ ] `PhylogenyResult`, `ProfileHmmHit`, `ProfileHmmResult`, `ReconciliationResult`
      exist in `models.py`.
- [ ] `AutonomousBioPipeline` instantiates `self.iqtree`, `self.profile_hmm`,
      `self.generax`, and exposes `run_phylogeny`, `build_profile_hmm`,
      `reconcile_gene_tree`.
- [ ] The tool registry exposes `run_phylogeny`, `build_profile_hmm`, and
      `reconcile_gene_tree` with the input/output schemas and `errors` above;
      `registry.manifest()` lists all three.
- [ ] `build_capability_status()` returns `phylogeny`, `profile_hmm`, and
      `reconciliation` entries, each with `configured` and `ready` keys; `ready`
      reflects actual `shutil.which` resolution.
- [ ] `NO_TOOL_CHECKS` no longer contains `CHECK_PHYLOGENY` or `CHECK_PROFILEHMM`;
      it still contains `CHECK_TOPOLOGY`, `CHECK_COILEDCOIL`, `CHECK_SYNTENY`,
      `CHECK_PARTNER`.
- [ ] With binaries present, `_classify_check(CHECK_PHYLOGENY, …)` and
      `_classify_check(CHECK_PROFILEHMM, …)` return `feasible`; with binaries absent
      they return `blocked` with `phylogeny_tool_unavailable` /
      `profile_hmm_tool_unavailable` (never `no_local_tool_integration`).
- [ ] When `analysis/phylogeny_summary.json` (resp. `profile_hmm_summary.json`)
      exists in `run_dir`, the corresponding check classifies as `completed`.
- [ ] The module docstring and the line-~576 limitations sentence no longer list
      phylogeny or custom profile-HMM as unavailable.
- [ ] All new tests pass; the full existing suite still passes with no regressions.
- [ ] No absolute or device-specific paths are introduced; every binary is a
      configurable bare command resolved via `shutil.which`.
- [ ] `decide_execution_mode` and all readiness/submission logic are unchanged.
