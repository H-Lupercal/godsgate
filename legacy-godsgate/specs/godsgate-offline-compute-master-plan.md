# Godsgate Offline Compute — Master Plan (one-pass, 3 phases)

## Summary

Consolidated plan to make Godsgate produce **real computational results offline**, without
depending on remote NCBI BLAST or a trusted Galaxy workflow. As of this plan the rest of
the codebase is committed and green (HEAD `c8e63f9`, `python3 -m pytest -q` → 370 tests):
honest-pipeline-diagnostics, literature-connector hardening, launch-provenance, the
research-only routing fix, evidence-facet-gate-fix, deterministic-intent-gates, and
honest-blast-provenance-gate are all in. The only remaining gaps to a self-sufficient
offline run are:

- **Phase 1 — Homology timeout hardening** (sequence `run` no longer hangs opaquely on
  remote BLAST). Spec already written; this phase = execute it.
- **Phase 2 — Offline curated homology database** (sequence homology can run against a
  vetted local panel instead of remote BLAST, reproducibly and honestly labeled).
- **Phase 3 — Local bulk RNA-seq execution fallback** (a forced bulk RNA-seq run computes
  DE/QC locally when no trusted Galaxy workflow can bind, instead of `PIPELINE_BLOCKED`).
  The DE/QC math **already exists** in
  [bioagent/pipeline/bulk_rnaseq.py](../bioagent/pipeline/bulk_rnaseq.py)
  (`analyze_bulk_rnaseq_contract`, `analysis_origin: "local_normalization_from_uploaded_inputs"`);
  this phase wires it in as the Galaxy-block fallback and labels it honestly.

Cross-cutting honesty rule (consistent with the repo's gating ethos and the
`pipeline_run_status` work): **local/curated results are never presented as
publication-grade.** They are labeled `scientific_quality: "curated_panel"` (Phase 2) /
`analysis_origin: "local_..."` + `scientific_quality: "exploratory_local"` (Phase 3),
surfaced via `pipeline_run_status` and the report banner, and downstream novelty/claim
gates stay conservatively bounded.

Phases are independent and may land in separate PRs in this order. Each phase below is a
self-contained spec; a blind executor can implement any one without the others.

## Constraints & Assumptions (all phases)

- **Pure Python / stdlib for new code.** No new runtime dependencies. Phase 3 reuses the
  existing stdlib DE math; do **not** add `pydeseq2`/`statsmodels` (see Decisions Confirmed
  For Execution).
- **Honesty, not inflation.** Local/curated outputs must be explicitly labeled non-exhaustive
  / non-publication-grade; do not let them satisfy publication-grade novelty/homology gates.
  Reuse the existing `_local_blast_database_publication_ready`
  ([blast.py:218](../bioagent/integrations/blast.py)) gate — curated panels are NOT "full".
- **No regression to the committed green state.** `python3 -m pytest -q` must stay green
  (verify with a real exit code, not via a `| tail` pipe that masks pytest's status).
- **No behavior change to research-paper / novelty BLAST** beyond what each phase states.
- **Determinism** for all new pure helpers (no clock/network/random beyond explicit BLAST/DB
  subprocesses and the opt-in accession fetch in Phase 2).

## Decisions Confirmed For Execution

1. **Phase 3 DE method.** Use the existing lightweight
   `group_mean_log2_fold_change` + variance-ranked method already in `bulk_rnaseq.py`,
   labeled `exploratory_local` (not DESeq2-grade). Do **not** add `pydeseq2`; negative-binomial
   DE remains a deferred method/dependency decision.
2. **Phase 2 curated-DB source.** Support both `--from-fasta <path>` (fully
   offline) and `--from-accessions <list>` (fetch once via the existing NCBI client, then
   cache); when both absent, error.

---

## Phase 1 — Homology timeout hardening

**Action:** implement [specs/sequence-homology-timeout-hardening.md](./sequence-homology-timeout-hardening.md)
**verbatim**. That spec is self-contained (typed `BlastRemoteTimeoutError`, pre-launch
`analysis/homology_plan.json` breadcrumb, `homology_search_timeout` event, `status` field,
and the `homology_remote_timeout_seconds = 480` config). No changes here; it is included as
Phase 1 of this plan for ordering. Land it first because Phase 2 depends on its backend
provenance plumbing.

Acceptance: that spec's Acceptance Criteria, plus `pytest -q` green.

---

## Phase 2 — Offline curated homology database

### Goal
Let the sequence `run` homology step search a vetted **local** BLAST database built from a
user-supplied FASTA or accession list, so seed-only environments produce real (if scoped)
homology offline and reproducibly — instead of forcing remote BLAST. Honestly labeled as a
curated panel, not exhaustive `nr`/`nt`.

### Affected Files
Modify:
- `bioagent/datasets/blast.py` — add `build_curated_blast_database(...)` (makeblastdb path)
  and a `curated` quality tier in status.
- `bioagent/integrations/blast.py` — `inspect_blast_database` recognizes a curated panel
  marker → `scientific_quality: "curated_panel"`; `_should_use_remote` treats a present
  curated DB as a usable local target (no remote) while `_local_blast_database_publication_ready`
  still returns False for it (so publication-grade gates stay conservative).
- `bioagent/cli.py` — extend the `datasets blast` subparser with `--curated <name>`,
  `--dbtype {prot,nucl}`, `--from-fasta <path>`, `--from-accessions <comma-list>`,
  `--organism <name>`.
- `bioagent/config.py` — `BlastSettings` gains `curated_protein_database: str = ""` and
  `curated_nucleotide_database: str = ""`. A single curated panel can only replace BLAST
  programs with a compatible database type; protein runs that need both `blastp` and
  `tblastn` require both a protein and nucleotide curated panel to be fully offline.
- `configs/system.example.toml`, `configs/system.toml` — document
  `[blast].curated_protein_database` and `[blast].curated_nucleotide_database`.

Create:
- `tests/test_curated_blast_database.py`.

### Public Interfaces
```python
# bioagent/datasets/blast.py
def build_curated_blast_database(
    *, database_root: str, name: str, dbtype: str,            # dbtype: "prot" | "nucl"
    from_fasta: str | None = None, from_accessions: list[str] | None = None,
    organism: str | None = None, email: str | None = None,
) -> dict[str, object]:
    """Build a curated local BLAST DB via makeblastdb from a FASTA or fetched accessions.
    Writes <database_root>/<name>.* plus a sidecar <name>.curated.json marker
    {"scientific_quality": "curated_panel", "source": ..., "sequence_count": N,
     "accessions": [...], "dbtype": "prot"|"nucl", "built_at": <iso>}. Returns that marker dict.
    Raises BlastDatasetError if makeblastdb is unavailable or inputs are empty."""
```
- CLI requires `--dbtype prot|nucl` whenever `--curated` is used; infer nothing from filenames.
- `--from-accessions` uses the existing NCBI client
  ([bioagent/integrations/ncbi.py](../bioagent/integrations/ncbi.py) `NCBIClient`) to fetch
  records via `fetch_accession` (pass `email` from `settings.retrieval.email`), writes a cached
  FASTA from the returned `SequenceRecord`s, then runs
  `makeblastdb -in <fasta> -dbtype <dbtype> -out <root>/<name> -title <name>`.
- The `.curated.json` sidecar is how `inspect_blast_database` reports
  `scientific_quality: "curated_panel"`, `dbtype`, and `looks_like_smoke_test: False`.

### Backend selection
- `BlastController.resolve_backend`/`_should_use_remote`: when the database name resolved
  for a program points to a curated sidecar with a compatible `dbtype`, route the search to
  that **local** DB (backend `local_blast`, `database_publication_ready: False`,
  `scientific_quality: "curated_panel"`) and do **not** go remote. `_should_use_remote`
  returns False for a present compatible curated DB; `remote_mode == "always"` still overrides
  to remote.
- Homology plan (`_build_plan` in [homology.py](../bioagent/pipeline/homology.py)) keeps its
  program structure but resolves database names by program type:
  `blastp`/`blastx` prefer `settings.curated_protein_database` when set; `blastn`/`tblastn`
  prefer `settings.curated_nucleotide_database` when set. If only one curated panel is
  configured, only compatible plan items are local-curated; to guarantee an all-offline
  protein run, configure both curated database settings or set `remote_mode = "never"` and
  accept the existing local-prerequisite block for the missing compatible database.

### Honesty
- Curated-panel hits flow through with `scientific_quality: "curated_panel"` in
  `search_provenance` (Phase 1 already adds `command`/backend to provenance — extend with
  `scientific_quality`). `publication_grade_search_completed`
  ([bioagent/research/novelty.py](../bioagent/research/novelty.py)) must **not** treat a
  curated panel as publication-grade (it keys on `scientific_quality == "full"` or completed
  remote hits — leave that gate as-is so curated panels don't unlock novelty claims).

### Test Plan
- `build_curated_blast_database(from_fasta=<3-seq fasta>, dbtype="prot")` → DB files +
  `.curated.json` with `sequence_count == 3`, `scientific_quality == "curated_panel"`.
- `inspect_blast_database` on that DB → `scientific_quality == "curated_panel"`,
  `dbtype == "prot"`, `looks_like_smoke_test False`,
  `_local_blast_database_publication_ready` still False.
- With `settings.curated_protein_database` and `settings.curated_nucleotide_database` set +
  compatible DBs present, protein homology plan database names resolve to the curated DBs and
  `BlastController._should_use_remote` returns False for each even when
  `remote_mode == "fallback"`.
- `publication_grade_search_completed` and methods validation continue to reject
  `curated_panel` provenance as publication-grade sequence evidence.
- `makeblastdb` absent → `BlastDatasetError` (monkeypatch `shutil.which`).

### Acceptance
- [ ] `bioagent datasets blast --curated globin_panel --dbtype prot --from-fasta panel.fasta`
      builds a local DB + sidecar; `doctor`/status report it as `curated_panel`.
- [ ] With `[blast].curated_protein_database` and/or
      `[blast].curated_nucleotide_database` set, compatible sequence-homology searches run
      **locally** against the curated panel (no remote BLAST for those searches) and record
      `scientific_quality: "curated_panel"` in provenance.
- [ ] An all-offline protein homology test configures both curated database settings and
      proves neither `blastp` nor `tblastn` selects remote BLAST.
- [ ] Curated panels do **not** satisfy publication-grade novelty gates.
- [ ] `pytest -q` green.

---

## Phase 3 — Local bulk RNA-seq execution fallback

### Goal
When a forced bulk RNA-seq run (`analysis_subtype == "bulk_rnaseq_count_matrix"`) cannot
bind a trusted Galaxy workflow / capability, **compute DE+QC locally** from the provided
`count_matrix_path` + `sample_sheet_path` instead of writing a `PIPELINE_BLOCKED` state —
honestly labeled as a local exploratory run. The compute already exists; this phase wires
it in as the fallback and surfaces it through the status taxonomy.

### Affected Files
Modify:
- `bioagent/workflow/executor.py` — in `_run_dynamic_galaxy_pipeline_branch`, in the
  `except GalaxyIntegrationError` handler (and the data-acquisition / review-required block
  sites for the bulk RNA-seq subtype), attempt the local fallback **before**
  `_write_blocked_nonsequence_pipeline_state`.
- `bioagent/config.py` — add `DatasetAcquisitionSettings.local_bulk_rnaseq_fallback:
  bool = True` (default on).
- `configs/system.example.toml`, `configs/system.toml` — document the toggle.

Create:
- `tests/test_local_bulk_rnaseq_fallback.py`.

### Wiring (exact)
In `_run_dynamic_galaxy_pipeline_branch`
([executor.py](../bioagent/workflow/executor.py)), replace the bulk-RNA-seq block paths so
that, when `analysis_subtype == "bulk_rnaseq_count_matrix"` and
`self.pipeline.settings.dataset_acquisition.local_bulk_rnaseq_fallback` is true and a
contract can be loaded:

```python
from bioagent.pipeline.bulk_rnaseq import load_bulk_rnaseq_contract, analyze_bulk_rnaseq_contract

def _attempt_local_bulk_rnaseq(self, context, branch, fallback_reason):
    if not bool(getattr(self.pipeline.settings.dataset_acquisition, "local_bulk_rnaseq_fallback", True)):
        return None
    try:
        contract = load_bulk_rnaseq_contract(context.runtime_options)
    except Exception:
        return None  # inputs not valid → caller proceeds to block as today
    summary = analyze_bulk_rnaseq_contract(
        contract,
        output_dir=context.state_store.state.output_dir,
        provenance={"fallback_reason": fallback_reason, "analysis_origin": "local_normalization_from_uploaded_inputs"},
        downloaded_outputs=None,   # force local compute
    )
    context.analysis = dict(summary)
    decision = dict(context.execution_decision or {})
    decision.update({
        "execution_mode": "local_pipeline", "executable": True, "needs_pipeline": True,
        "branch": branch, "route": "local_pipeline", "result_mode": "completed",
        "execution_contract_status": "executable_local_fallback",
        "scientific_quality": "exploratory_local",
    })
    context.execution_decision = decision
    context.pipeline_decision = decision
    context.state_store.set_context("execution_decision", decision)
    context.state_store.set_context("pipeline_decision", decision)
    pipeline_state = {
        "skipped": False, "mode": "local_fallback_executed", "branch": branch,
        "route": "local_pipeline", "analysis_subtype": "bulk_rnaseq_count_matrix",
        "analysis_origin": "local_normalization_from_uploaded_inputs",
        "scientific_quality": "exploratory_local", "fallback_reason": fallback_reason,
        "artifacts": summary.get("artifacts", {}),
    }
    analysis_dir = Path(context.state_store.ensure_subdir("analysis"))
    (analysis_dir / "pipeline_state.json").write_text(json.dumps(pipeline_state, indent=2), encoding="utf-8")
    (analysis_dir / "report.md").write_text(
        "# Pipeline Summary\n\n"
        "- Mode: local_fallback_executed\n"
        "- Analysis subtype: bulk_rnaseq_count_matrix\n"
        "- Scientific quality: exploratory_local\n"
        "- Method: group_mean_log2_fold_change\n",
        encoding="utf-8",
    )
    write_execution_artifacts(context.state_store.state.output_dir,
        execution_decision=decision, capability_status=context.capability_status, galaxy_jobs=context.galaxy_jobs)
    context.state_store.set_context("analysis_pipeline_summary", pipeline_state)
    context.state_store.set_context("analysis_summary", context.analysis)
    context.state_store.append_event("local_bulk_rnaseq_executed",
        {"branch": branch, "fallback_reason": fallback_reason, "analysis_origin": "local_normalization_from_uploaded_inputs"})
    return {"skipped": False, "mode": "local_fallback_executed", "branch": branch, "event_name": "pipeline_completed"}
```

- In the `except GalaxyIntegrationError as exc:` handler for this branch, first try
  `result = self._attempt_local_bulk_rnaseq(context, branch, str(exc))`; if non-None return
  it; else fall through to the existing `_write_blocked_nonsequence_pipeline_state`.
- Do the same in the data-acquisition `not ok` block and the `GalaxyWorkflowReviewRequired`
  handler for the bulk RNA-seq subtype (a local fallback is preferable to a hard block once
  inputs exist). For all other subtypes, behavior is unchanged.

### Status + honesty
- `derive_pipeline_run_status` (from honest-pipeline-diagnostics) sees
  `execution_mode == "local_pipeline"`, `executable True`, `execution_contract_status`
  not `not_executable` → returns `PIPELINE_EXECUTED`. The final-report banner must make the
  local/exploratory nature explicit: extend `_pipeline_status_banner` so that when
  `execution_decision.get("scientific_quality") == "exploratory_local"` the
  `PIPELINE_EXECUTED` banner reads:
  `> **Run status: PIPELINE_EXECUTED (LOCAL EXPLORATORY).** Differential expression was
  computed locally with a lightweight group-mean log2 fold-change method
  (analysis_origin: local_normalization_from_uploaded_inputs), not a Galaxy/DESeq2-validated
  pipeline; treat magnitudes as exploratory.`
- The existing methods/claim gates must record `analysis_origin` and the lightweight method
  so the manuscript does not assert DESeq2/Galaxy-grade results. `analyze_bulk_rnaseq_contract`
  already writes `methods_provenance` with `ranking_method: group_mean_log2_fold_change` and
  `analysis_origin` — ensure it is surfaced in the methods section (it already flows through
  `context.analysis`).

### Test Plan
- Unit: construct a tiny count_matrix.tsv (8 genes × 6 samples, control/drought) +
  sample_sheet.tsv; call `_attempt_local_bulk_rnaseq` with a stub context whose
  `runtime_options` point at the files → asserts `differential_expression.json`,
  `qc_summary.json` written, `execution_mode == "local_pipeline"`,
  `scientific_quality == "exploratory_local"`, and a `local_bulk_rnaseq_executed` event.
- Integration (mock `run_dynamic_galaxy_analysis` to raise `GalaxyIntegrationError`): a
  forced bulk RNA-seq run with valid inputs → `pipeline_run_status == "PIPELINE_EXECUTED"`,
  banner contains `LOCAL EXPLORATORY`, `galaxy_jobs == []`.
- Inputs missing/invalid → fallback returns None → existing `PIPELINE_BLOCKED` path
  unchanged.
- `local_bulk_rnaseq_fallback = False` → no fallback, blocks as today.

### Acceptance
- [ ] A forced bulk RNA-seq run that previously wrote `PIPELINE_BLOCKED`
      (`galaxy_jobs: []`, "No trusted workflow…") now computes locally and reports
      `pipeline_run_status == "PIPELINE_EXECUTED"` with the LOCAL EXPLORATORY banner.
- [ ] Local artifacts (`differential_expression.json`, `qc_summary.json`,
      `methods_provenance.json` with `analysis_origin: local_...`) are written under
      `analysis/`.
- [ ] Results are labeled exploratory/local everywhere they surface; no DESeq2/Galaxy-grade
      claim is emitted.
- [ ] With the toggle off, or inputs missing, the run blocks exactly as today.
- [ ] `pytest -q` green.

---

## Operator actions (NOT code — cannot be fixed by Codex)

Required for a fully real run but outside this plan; surfaced by existing doctor checks:
1. **Galaxy trusted workflow** (only if Galaxy execution, not the local fallback, is wanted):
   `bioagent galaxy-workflows discover --analysis-subtype bulk_rnaseq_count_matrix` then
   `... promote --candidate-id <id> --analysis-subtype bulk_rnaseq_count_matrix`. Surfaced by
   the `galaxy.<server>.trusted_workflows` doctor check.
2. **Real NCBI contact email**: set `[retrieval].email` in `configs/system.toml` (currently
   the placeholder); surfaced by the `retrieval.ncbi_identity` doctor check.
3. **Full local BLAST DBs** (only for publication-grade sequence novelty): install real
   `nr`/`nt`, or rely on remote (Phase 1 makes that fail fast) or a Phase 2 curated panel for
   scoped offline work.

## Minor doc-hygiene follow-up (not a phase)

`specs/evidence-facet-gate-fix.md` is already implemented, but its "Expected outcomes"
section is factually wrong (it claims the orphan-crop run still blocks via
`placeholder_dominated_evidence`; the real archive has 29 resolved sources,
`placeholder_dominated: false`, and now passes). Correct that prose to match reality. No code
change.

## Global Acceptance Criteria

- [ ] Phase 1 spec implemented; sequence homology fails fast with breadcrumbs (no opaque hang).
- [ ] Phase 2: a curated local panel can be built and used so sequence homology runs offline,
      honestly labeled `curated_panel`, not publication-grade.
- [ ] Phase 3: a forced bulk RNA-seq run computes DE/QC locally as a labeled
      `PIPELINE_EXECUTED (LOCAL EXPLORATORY)` result instead of `PIPELINE_BLOCKED`.
- [ ] No local/curated output is presented as publication-grade; novelty/claim gates remain
      conservative.
- [ ] `python3 -m pytest -q` green (real exit code) after each phase and at the end.
- [ ] No regression to the committed research-paper, routing, diagnostics, or gating behavior.

## Suggested execution order

Phase 1 → Phase 3 → Phase 2. (Phase 3 is the highest user-visible value and mostly wiring of
existing code; Phase 2 is the largest new surface. Phase 1 first because its provenance
plumbing is reused by Phase 2.) Each lands and stays green independently.
