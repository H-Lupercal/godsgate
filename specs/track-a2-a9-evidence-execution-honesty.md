# Track A (A2–A9) — Evidence Quality, Execution Truth & Capability Visibility

## Summary

One comprehensive spec covering roadmap items **A2 through A9** (`TODO.md:212–363`).
These attack the blockers that actually fail runs today — sparse evidence, unverified
citations, ambiguous input, opaque Galaxy state — rather than adding science models.
None require GPUs, commercial APIs, or new model executors.

**This document is a master spec composed of eight independent slices.** Each slice
(A2…A9) is its own implementation unit with its own Affected Files / Interfaces / Tests /
Acceptance, and should be implemented and merged independently in the build order below.
A2–A5 and A7 are small and self-contained. **A6 and A9 are the heavy, integration-dense
slices; run `/handoff` on each before executing them.** Do not attempt all eight as one
commit.

A1 (topic-facet query expansion, `specs/a1-topic-facet-query-expansion.md`) and the
connector hardening (`specs/literature-connector-hardening.md`) are prerequisites for the
honesty signals several of these slices consume; land those first.

## Build Order & Dependencies

1. **A5** (audit CLI) — trivial, gives a regression dashboard for everything else.
2. **A4** (organism disambiguation) — small, self-contained input-UX fix.
3. **A3** (citation verification) — depends on connector hardening (honest failures).
4. **A2** (unblock planner) — consumes A1 facet-coverage + A3 citation states + capability status.
5. **A7** (file-role detector) — self-contained; prerequisite for A8 routing.
6. **A9** (capability matrix) — reused by A2 and doctor; depends on Galaxy registries (exist).
7. **A6** (trusted Galaxy DESeq2 end-to-end) — heaviest; `/handoff` first.
8. **A8** (Bakta/Prokka/BUSCO templates) — depends on A7 (role detection) + A6 pattern.

## Shared Context & Conventions (read once; applies to every slice)

- **Honesty is mandatory.** A capability/citation/source/route is reported `runnable` /
  `verified` / `feasible` only when proven; otherwise it BLOCKS with a specific,
  named reason. A Galaxy `401` is BLOCKED, never "supported" (`TODO.md:361`). Fail closed
  when credentials, DBs, tools, or inputs are missing. Never fabricate.
- **No secrets in committed files.** Config edits go to `configs/system.example.toml`
  only, never `configs/system.toml` (`TODO.md:867`). Never print tokens.
- **CLI subcommand pattern** (`bioagent/cli.py`): subcommands are registered with
  `subparsers.add_parser("name", ...)` (around `cli.py:53–218`) and dispatched in `main()`
  with `if args.command == "name":` blocks (around `cli.py:445–470`). Run-directory
  inspectors `_inspect_run`/`_validate_run`/`_verify_run` live at `cli.py:825–878`.
- **Config pattern** (`bioagent/config.py`): a `*Settings` dataclass added to `Settings`
  round-trips automatically via `_filter_known_keys` in `Settings.load` and
  `settings.<name>.__dict__` in `settings_to_toml` (no extra edits needed for new fields
  on an existing settings dataclass; a brand-new settings dataclass must be added to the
  `Settings` dataclass + `Settings.load` + `settings_to_toml`).
- **Tool registration** (`bioagent/tools/registry.py`): new agent-callable tools are
  `ToolSpec`s registered in `build_tool_registry`, handler bound to a
  `pipeline.<method>` on `AutonomousBioPipeline` (`bioagent/controller.py`).
- **Post-run verification** (`bioagent/research/post_run_verification.py`):
  `build_post_run_verification_plan(inputs)` returns a dict with `feasible_next_checks`,
  `blocked_checks`, `missing_checks`, `claim_risk_table`, `current_status`,
  `status_reason`; `write_post_run_verification_outputs(run_dir, plan)` writes artifacts;
  `collect_inputs_from_run_dir(run_dir)` builds `PostRunVerificationInputs`.
- **Capability status** (`bioagent/research/execution.py:378` `build_capability_status`)
  reports `blast_*`, `pfam`, `alignment`, `galaxy{service_reachable,authenticated,status,blocker}`.
- **Galaxy surfaces**: `GalaxyClient` (`integrations/galaxy.py:76`) —
  `authenticated_probe` (`:102`), `submit_tool_run` (`:384`), `poll_job` (`:438`),
  `download_artifact` (`:469`); `GalaxyService` (`:613`) — `run_tool` (`:686`),
  `download_dataset` (`:763`). Tool registry `GalaxyToolRegistry`
  (`galaxy_tools/registry.py:113`), statuses `VALID_TOOL_STATUSES`
  (`trusted_validated|trusted_provenance|candidate|disabled`). Planner
  `plan_galaxy_execution` + `_plan_deseq2_tool` (`galaxy_capabilities/planner.py`).
- **Tests** mock every network/model boundary. Match `unittest` style of existing tests.

---

## Slice A2 — Per-run "explain the block → shortest path to unblock"

### Goal
Turn a blocked run's verification plan into a single ordered remediation checklist:
each item names the exact blocker, the exact fix, and the re-run command. (`TODO.md:212`.)

### Affected files
- Modify `bioagent/research/post_run_verification.py` — add `BLOCKER_REMEDIATION` map +
  `build_unblock_plan(...)`; include its output in the plan and the markdown.
- Modify `bioagent/cli.py` — surface the unblock plan in `_verify_run` summary and
  `_inspect_run` output.

### Public interfaces
```python
# post_run_verification.py
def build_unblock_plan(plan: dict, capability_status: dict) -> list[dict]:
    """Ordered remediation steps derived from plan['blocked_checks'],
    plan['missing_checks'], plan['status_reason'], and capability_status."""
```
Each returned item:
```python
{"order": int, "category": str,        # "evidence" | "database" | "tool" | "galaxy" | "citation" | "input"
 "blocker": str,                        # exact reason, e.g. "no_publication_grade_database"
 "why": str,                            # one-line human explanation
 "fix_action": str,                     # exact action, e.g. "Build a publication-grade BLAST nt/nr DB: python3 -m bioagent.cli datasets blast ..."
 "rerun_command": str}                  # exact command to re-run after the fix
```

`BLOCKER_REMEDIATION` is a dict mapping each known blocker reason → `{category, why,
fix_action, rerun_command}` (templated on `run_dir`/config). It MUST cover at least:
`no_publication_grade_database`, `pfam_database_unavailable`, `alignment_tool_unavailable`,
`insufficient_homologs`, `source_topic_facets_missing`, `placeholder_dominated_evidence`,
`sequence_similarity_evidence_missing`, `api_key_missing`, `auth_required_401`,
`auth_required_403`, `galaxy_unavailable`, `no_local_tool_integration`,
`citation_unverified` (from A3), and the A1 facet states `blocked_by_source` / `uncovered`.
Unknown reasons map to a generic `{category:"evidence", fix_action:"Review <reason> in the
verification plan", rerun_command:"python3 -m bioagent.cli verify-run <run_dir>"}` — never
empty.

In `build_post_run_verification_plan`, set `plan["unblock_plan"] =
build_unblock_plan(plan, inputs.capability_status)`. In the markdown writer, render the
unblock plan as an ordered "Shortest path to unblock" section.

### Behavior / error handling
- The unblock plan is **advisory and additive**; it flips no readiness flags (consistent
  with the planner's read-only contract).
- A fully-ready run yields an empty unblock plan; the section is omitted.

### Tests (`tests/test_unblock_plan.py`)
- For each key in `BLOCKER_REMEDIATION`, build a minimal plan/capability_status that
  triggers it and assert `build_unblock_plan` returns a non-empty step with a non-empty
  `fix_action` and `rerun_command`.
- A plan with no blockers → empty list.
- `verify-run` on a blocked-run fixture prints the ordered steps.

### Acceptance
- [ ] Every known blocker reason yields a non-empty actionable step naming blocker + fix +
      re-run command (`TODO.md:228`).
- [ ] Plan exposes `unblock_plan`; markdown shows the "Shortest path to unblock" section.
- [ ] No readiness flag is changed; full suite green.

---

## Slice A3 — Automated citation verification (live DOI resolution)

### Goal
Resolve every cited reference, confirm title/author/year, and flag fabricated, mismatched,
unresolved, duplicate, or unverifiable citations into
`quality_checks/citation_errors.json`. Integrity gate, fail-closed. (`TODO.md:231`.)

### Affected files
- New `bioagent/research/citation_verification.py`.
- Modify the manuscript flow to call it next to the existing
  `write_citation_outputs` call (`bioagent/research/citations.py:39` is the writer; locate
  its caller — the executor/validation path that already writes `quality_checks/` — and add
  the verification call + artifact there).
- New `tests/test_citation_verification.py`.

### Public interfaces
```python
# citation_verification.py
def verify_citations(
    citations: list[CitationRecord],
    *,
    identity: NetworkIdentity | None = None,
    timeout: int = 10,
) -> list[dict]:
    """Resolve each citation's DOI via Crossref and classify it. Pure-ish: network only
    through the existing connector helpers; deterministic given mocked responses."""

def write_citation_errors(output_dir: str | Path, verdicts: list[dict]) -> str:
    """Write quality_checks/citation_errors.json; return its path."""
```
Each verdict:
```python
{"source_id": str, "doi": str | None,
 "status": "verified" | "mismatched" | "fabricated" | "unresolved" | "duplicate" | "citation_unverified",
 "resolved_title": str | None, "title_similarity": float | None,
 "detail": str}
```

### Behavior
- Resolution: `GET https://api.crossref.org/works/{DOI}` via
  `request_json(lambda: http_get_json(url, ...), host="api.crossref.org", min_interval=0.2,
  raise_on_error=True)` (the hardening spec's signature). Add `mailto`/`User-Agent` from
  `identity` exactly as the Crossref connector does.
- Classification:
  - HTTP 404 → `fabricated` (DOI does not exist).
  - 200 + title fuzzy-match (normalized token Jaccard ≥ 0.6) → `verified`
    (`title_similarity` recorded).
  - 200 + title mismatch (< 0.6) → `mismatched`.
  - No DOI on the citation → `unresolved`.
  - Two citations with the same DOI → both `duplicate`.
  - `ConnectorRequestError` (network/API down, 401/403/429/5xx/timeout) → **`citation_unverified`**
    (fail closed; do NOT call it verified or fabricated).
- Cache resolved DOIs in-process (dict keyed by DOI); rate-limited by the existing host
  limiter inside `request_json`.

### Tests (mock the resolver boundary; no network)
- Fabricated DOI (mock 404) → `fabricated`; real-but-mismatched title (mock 200 with a
  different title) → `mismatched`; matching title → `verified`; missing DOI → `unresolved`;
  duplicate DOIs → `duplicate`; mocked `ConnectorRequestError` → `citation_unverified`.
- `write_citation_errors` produces valid JSON at `quality_checks/citation_errors.json`.

### Acceptance
- [ ] Fabricated DOI and mismatched title are both flagged in `citation_errors.json`; a
      verified citation passes (`TODO.md:245`).
- [ ] Network/API unavailable ⇒ explicit `citation_unverified`, never silent pass/fail.
- [ ] Resolver calls cached + rate-limited; tests mock the boundary.

---

## Slice A4 — Bare-symbol / organism disambiguation at input

### Goal
Detect a bare gene/protein symbol with no organism (`TP53`, `BRCA1`) and return guided
disambiguation (offer `TP53 [Homo sapiens]`, or a labeled default-with-warning recorded in
provenance) instead of a traceback or silent wrong route. (`TODO.md:250`.)

### Affected files
- Modify `bioagent/pipeline/input_parser.py` — add a small helper
  `needs_organism_disambiguation(value: str) -> bool` (true when `_looks_like_gene_symbol`
  and `_split_organism_hint` yields no hint).
- Modify `bioagent/cli.py` — in the `run` and `research-paper` entry handlers, pre-check
  the raw input; on a bare symbol, print the guided message and either exit non-zero
  (default/strict) or proceed with the configured default organism while recording a
  provenance warning.
- Reuse the existing `OrganismHintRequiredError` (`pipeline/retrieval.py:25`) for the
  in-pipeline path; A4 makes the behavior user-facing + artifactized, not a new parser
  (`TODO.md:257`).
- Add a case to `tests/test_input_parser.py` plus a CLI test.

### Public interfaces / behavior
```python
# input_parser.py
def needs_organism_disambiguation(value: str) -> bool: ...
```
- Guided message (printed): the bare symbol, 2–3 concrete suggestions
  (`<SYMBOL> [Homo sapiens]`, `<SYMBOL> [Mus musculus]`), and the exact re-run command.
- When a default is applied (config `pipeline.default_organism`), record
  `{"organism_basis": "config_default", "organism_defaulted": true, "warning":
  "organism inferred, not user-specified"}` into the run provenance
  (`analysis/input_provenance.json`) so the manuscript can disclose it.
- Add a `--organism <name>` convenience flag to `run`/`research-paper` that injects the
  hint (equivalent to `[name]` syntax).

### Tests
- `needs_organism_disambiguation("TP53")` → True; `("TP53 [Homo sapiens]")` → False;
  accession/FASTA → False.
- CLI `run "TP53"` (non-interactive default) → guided message + labeled-default provenance,
  not a traceback.

### Acceptance
- [ ] Bare `TP53` yields a guided message (or labeled default with provenance warning), not
      a traceback or silent wrong route (`TODO.md:263`).
- [ ] New cases in `tests/test_input_parser.py` pass.

---

## Slice A5 — Promote the run-audit script to a first-class CLI

### Goal
Expose `scripts/audit_godsgate_runs.py` as `bioagent.cli audit` with a blocker histogram +
artifact output, for use as a regression dashboard. (`TODO.md:266`.)

### Affected files
- New `bioagent/audit.py` — move the reusable functions `audit_roots`,
  `write_markdown_report`, and their private helpers out of
  `scripts/audit_godsgate_runs.py` into this importable module (unchanged logic).
- Modify `scripts/audit_godsgate_runs.py` — keep its `main(argv)` CLI but import
  `audit_roots`/`write_markdown_report` from `bioagent.audit` (thin wrapper; preserves the
  existing script entry point).
- Modify `bioagent/cli.py` — add an `audit` subparser (`--root` append, `--output-md`
  default `docs/run-audit.md`, `--output-json` default `docs/run-audit.json`,
  `--max-examples` int default 8) and a dispatch block that calls
  `bioagent.audit.audit_roots(args.roots)`, writes both artifacts, and prints the blocker
  histogram.
- New `tests/test_audit_cli.py`.

### Behavior
- `python3 -m bioagent.cli audit --root outputs` prints the top-blockers histogram and
  writes `docs/run-audit.{md,json}` (same artifacts the script writes today).
- If no `--root` is given, default to `["outputs"]`.

### Tests
- Build a tiny fixture run-dir tree (one blocked run, one ready run); call the audit
  dispatch; assert the histogram counts and that both artifacts are written.

### Acceptance
- [ ] `bioagent.cli audit --root <dir>` prints the histogram and writes the artifacts
      (`TODO.md:274`); smoke test against a fixture tree passes.
- [ ] `scripts/audit_godsgate_runs.py` still runs (now importing from `bioagent.audit`).

---

## Slice A7 — File-type and role detector

### Goal
Identify input roles — genome FASTA, protein FASTA, FASTQ, BAM, GFF/GTF, count matrix,
sample sheet, image, VCF, AnnData/h5ad — and emit a role→route eligibility map with
confidence; ambiguous files are flagged, not guessed. (`TODO.md:304`.)

### Affected files
- New `bioagent/research/file_roles.py`.
- New `tests/test_file_roles.py`.
- (A8 and routing consume this; no execution-router change in A7 itself.)

### Public interfaces
```python
# file_roles.py
@dataclass
class FileRoleDetection:
    path: str
    role: str          # one of the roles below, or "unknown"
    confidence: float  # 0.0–1.0
    ambiguous: bool
    evidence: str      # what triggered the detection (extension/magic/content)

ROLES = ("genome_fasta","protein_fasta","fastq","bam","gff_gtf","count_matrix",
         "sample_sheet","image","vcf","anndata_h5ad","unknown")

def detect_file_role(path: str | Path) -> FileRoleDetection: ...
def detect_roles(paths: list[str | Path]) -> list[FileRoleDetection]: ...
def route_eligibility(detections: list[FileRoleDetection]) -> dict: ...
```
Detection rules (extension + content sniff of the first bytes/lines; never read whole large
files):
- FASTA (`.fa/.fasta/.faa/.fna`): first record header `>` then sequence; **protein vs
  genome** by residue alphabet (presence of amino-acid-only letters `EFILPQZ` ⇒
  `protein_fasta`, else `genome_fasta`); ambiguous if mixed/short.
- FASTQ (`.fastq/.fq`): line0 `@`, line2 `+`.
- BAM: magic bytes `BAM\1` (gzip-wrapped) or `.bam` extension with gzip magic `1f 8b`.
- GFF/GTF (`.gff/.gff3/.gtf`): `##gff-version` or 9 tab columns with feature/attributes.
- VCF (`.vcf`): `##fileformat=VCF`.
- AnnData (`.h5ad`): HDF5 magic `\x89HDF\r\n\x1a\n`.
- Image (`.png/.tif/.tiff/.jpg/.jpeg`): respective magic bytes.
- count matrix (`.tsv/.csv`): numeric matrix, first column gene/feature ids, header =
  sample columns.
- sample sheet (`.csv/.tsv`): header containing `sample`/`condition`/`group` columns.
- Anything not matched → `role="unknown"`, `ambiguous=True`.

`route_eligibility` maps each detected role to eligible route classes
(`{"local": bool, "galaxy": bool, "optional_executor": bool}`) — e.g. `genome_fasta` →
galaxy (annotation, A8); `count_matrix`+`sample_sheet` → galaxy (DESeq2, A6); `protein_fasta`
→ local (BLAST/align). Ambiguous files are listed but flagged, not routed.

### Tests
- Tiny fixture files for each role assert the detected role + confidence; a count
  matrix vs sample sheet are distinguished; a mixed/garbage file is `unknown`/ambiguous.
- `route_eligibility` returns a galaxy-eligible map for a count_matrix+sample_sheet pair.

### Acceptance
- [ ] A directory of mixed inputs yields a role→route eligibility map with confidence;
      ambiguous files are flagged, not guessed (`TODO.md:313`).

---

## Slice A6 — Finish trusted Galaxy execution (bulk RNA-seq count-matrix, DESeq2 first)

> **Heavy slice — `/handoff` before executing.** Scope v1 to the DESeq2 tool route only.

### Goal
Make the trusted bulk-RNA-seq-from-count-matrix DESeq2 route run end to end (stage → bind →
run → poll → download → normalize) **or block with the exact missing trust/planner/auth/
live-smoke reason**. edgeR/limma-voom remain `trusted_provenance` and are out of v1's
end-to-end proof. (`TODO.md:277`.)

### Affected files
- New `bioagent/galaxy_capabilities/execution.py` (or extend `controller.py`) —
  `execute_trusted_galaxy_route(...)` orchestrating the existing pieces.
- Modify `bioagent/controller.py` — expose a pipeline method that drives the route.
- Possibly extend `bioagent/integrations/galaxy.py` normalization helpers (reuse existing
  `pipeline/galaxy_outputs.py::normalize_dynamic_galaxy_outputs`).
- Tests: `tests/test_galaxy_capabilities.py`, `tests/test_galaxy_workflow_selector.py`,
  `tests/test_research_workflow_executor.py` (network boundary mocked).

### Public interfaces (compose existing functions; do not reinvent)
```python
def execute_trusted_galaxy_route(
    plan: GalaxyExecutionPlan | dict,   # from plan_galaxy_execution / _plan_deseq2_tool
    service: GalaxyService,             # integrations/galaxy.py:613
    *,
    inputs: dict,                       # {"count_matrix": path, "sample_sheet": path}
    download_dir: str | Path,
) -> dict:
    """stage → run_tool → poll → download → normalize → provenance.
    Returns {status: 'completed'|'blocked', blocker: str|None, outputs: {...},
             galaxy_jobs: [...], normalized: {'differential_expression': path}}."""
```
Orchestration steps (each a call to an existing function):
1. `probe = service... authenticated_probe()`. If not authenticated → return
   `{status:'blocked', blocker: probe['blocker']}` (`api_key_missing` / `auth_required_401`).
   **Fabricate nothing.**
2. Verify the plan is a trusted DESeq2 tool plan (`plan.trust_tier in
   {trusted_validated,trusted_provenance}` and a real `tool_id`); else
   `{status:'blocked', blocker:'no_trusted_route'}`.
3. `service.run_tool(history_id, tool_id, inputs)` → `service.poll_job(...)` until terminal.
4. On terminal success → `service.download_dataset(...)` each output to `download_dir`.
5. Normalize via `normalize_dynamic_galaxy_outputs(...)` into a Godsgate
   `differential_expression` artifact + a `galaxy_jobs.json` provenance record.
6. On any non-success terminal state → `{status:'blocked', blocker: <galaxy state>}`.

### Error handling
- Missing key / 401 / 403 → `blocked` with the exact probe blocker; no outputs invented.
- Tool error / timeout → `blocked` with the Galaxy job state; partial downloads cleaned up.

### Tests (mock the BioBlend/network boundary)
- With a mocked authenticated service + a scripted successful DESeq2 job, assert the route
  reaches `status:'completed'` and produces a normalized `differential_expression` path +
  `galaxy_jobs.json`.
- With a mocked unauthenticated probe, assert `status:'blocked'`,
  `blocker in {api_key_missing, auth_required_401}`, and **no** output files written.
- With a mocked job failure, assert `status:'blocked'` with the job's failure state.

### Acceptance
- [ ] With a key, a count matrix + sample sheet runs the trusted DESeq2 route to terminal
      success and downloads outputs, normalized to Godsgate artifacts (`TODO.md:297`).
- [ ] Without a key it blocks with `api_key_missing`/`auth_required_401` and fabricates
      nothing.
- [ ] edgeR/limma-voom remain `trusted_provenance` (no false end-to-end claim).

---

## Slice A8 — Galaxy tool templates for genome annotation (Bakta/Prokka/BUSCO)

### Goal
Add runnable single-tool templates so "genome FASTA → Galaxy tool → GFF/protein/summary →
honest report" works for Bakta (primary), Prokka, and BUSCO. Eukaryotic tools (BRAKER3,
Maker, Funannotate) stay **candidates**. (`TODO.md:316`.) Depends on A7 (role detection) and
the A6 execution pattern.

### Affected files
- Modify `configs/galaxy_tools.toml` — add Bakta, Prokka, BUSCO entries.
- Modify `bioagent/galaxy_capabilities/planner.py` — add `_plan_bakta_tool` (and Prokka/
  BUSCO) mirroring `_plan_deseq2_tool`; wire into `_plan_supported_tool`.
- Tests in `tests/test_galaxy_capabilities.py`.

### Tool registry entries (verify `tool_id` on `usegalaxy.org` before promotion)
```toml
[tools.iuc_bakta]
server_name = "base"
tool_id = ""                      # VERIFY on usegalaxy.org; empty ⇒ status stays "candidate"
status = "candidate"              # promote to "trusted_provenance" only after tool_id + smoke verified
analysis_subtypes = ["genome_annotation_prokaryotic"]
input_roles = { genome_fasta = "input_fasta" }
output_roles = { annotation_gff = "gff3_output", proteins_fasta = "protein_output", summary = "txt_output" }
selection_keywords = ["bakta", "bacterial genome annotation", "prokaryotic annotation"]
description = "Bakta: bacterial/MAG/plasmid genome annotation (GPL-3.0; needs 1.3–30 GB DB; CPU)."
provenance = { provider = "oschwengers", source_repo = "https://github.com/oschwengers/bakta", license = "GPL-3.0" }
```
Add `iuc_prokka` and `iuc_busco` similarly (BUSCO license `UNVERIFIED` per the snapshot;
keep `candidate` until verified). Eukaryotic tools, if added, use `status = "candidate"`.

### Behavior / honesty
- A tool with an empty/placeholder `tool_id` or missing DB on the server BLOCKS honestly
  (no `tool_id` ⇒ not `live_visible` ⇒ not runnable; surfaces in A9 matrix).
- Planner template binds `genome_fasta` → the tool's input; normalizes outputs to
  `annotation_gff` / `proteins_fasta` / `summary` Godsgate artifacts (reusing the A6 path).

### Tests
- `plan_galaxy_execution` for `genome_annotation_prokaryotic` with a trusted Bakta entry
  produces a tool plan binding the genome FASTA; with `status="candidate"`/empty `tool_id`
  it does not produce a runnable plan (blocks).

### Acceptance
- [ ] With a configured key + verified `tool_id`, a bacterial genome FASTA runs Bakta (or
      Prokka) and BUSCO to success and produces normalized artifacts (`TODO.md:337`).
- [ ] Without DB/key/verified tool_id it blocks honestly; eukaryotic tools remain
      candidates.

---

## Slice A9 — Galaxy capability matrix ("trusted but not runnable" report)

> **Heavy slice — `/handoff` before executing.**

### Goal
A CLI/doctor view classifying each capability into exactly one state and never showing
`runnable=yes` for a trusted-but-unimported tool. States: `trusted_source`,
`trusted_registry_entry`, `planner_template`, `live_visible`, `workflow_imported`,
`end_to_end_smoke_tested`. A 401 reads as BLOCKED. (`TODO.md:341`.)

### Affected files
- New `bioagent/galaxy_capabilities/matrix.py` — `build_capability_matrix(...)`.
- Modify `bioagent/cli.py` — add a `capability-matrix` subcommand (and reuse the matrix in
  `doctor` output and in A2's unblock explanations).
- New `tests/test_capability_matrix.py`.

### Public interface
```python
def build_capability_matrix(settings: Settings, *, client: GalaxyClient | None = None) -> dict:
    """Combine trusted-source catalog (galaxy_sources.TrustedSourceCatalog),
    tool/workflow registries (galaxy_tools/galaxy_workflows), planner templates
    (galaxy_capabilities.planner), and a live probe (authenticated_probe) into one matrix."""
```
Returns:
```python
{"rows": [
   {"task": str, "local": "yes|no|maybe",
    "states": {"trusted_source": bool, "trusted_registry_entry": bool,
               "planner_template": bool, "live_visible": bool,
               "workflow_imported": bool, "end_to_end_smoke_tested": bool},
    "runnable": "yes|no", "blocker": str | None}],
 "galaxy_auth": {"service_reachable": bool, "authenticated": bool, "blocker": str | None}}
```
Rules:
- `runnable="yes"` **only if** `planner_template` AND `live_visible` AND authenticated AND
  (`end_to_end_smoke_tested` OR a `trusted_validated` registry entry). Otherwise `"no"` with
  a `blocker` naming the first missing state.
- `live_visible` requires `authenticated_probe()` success; a `401`/`403` forces
  `live_visible=false` and `runnable="no"` for every Galaxy row (BLOCKED).
- Local-only capabilities (BLAST/align/domains) populate `local` from
  `build_capability_status`.

### CLI
- `python3 -m bioagent.cli capability-matrix [--config ...]` prints the table (the
  `TODO.md:349` layout) and supports `--json`.

### Tests
- A trusted-but-unimported tool (registry entry, no `live_visible`) → `runnable="no"` with
  a `blocker`; never `"yes"`.
- A mocked 401 probe forces all Galaxy rows `runnable="no"` (BLOCKED).
- A fully wired + smoke-tested capability → `runnable="yes"`.

### Acceptance
- [ ] Each capability classifies into exactly one state; `runnable=yes` never appears for a
      trusted-but-unimported tool (`TODO.md:362`).
- [ ] A 401 renders Galaxy capabilities BLOCKED, not "supported".
- [ ] Matrix is reused by `doctor` and by A2's block explanations.

---

## Cross-cutting acceptance

- [ ] Each slice merges independently with its own green tests; no slice regresses the
      existing suite.
- [ ] No `configs/system.toml`, no committed secrets, no tokens printed.
- [ ] Every "supported"/"runnable"/"verified" claim is backed by a real check; every failure
      path BLOCKS with a named reason.
- [ ] A6 and A9 were each `/handoff`-reviewed before execution.
