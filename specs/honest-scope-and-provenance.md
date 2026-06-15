# Honest Scope & Provenance (wire tiny/seed/curated DB scope into downgrades; split source provenance)

## Summary

Two evidence-verified honesty defects remain after the loop20/loop50 + custom-panel runs
(`_bmad-output/implementation-artifacts/investigations/godsgate-loop50-result-bundles-report.md`,
`recent-godsgate-run-failures-investigation.md`). Both were confirmed against the actual run
artifacts, not just the reports:

- **Defect A — tiny/seed search space is under-downgraded when the entity is confident.**
  The TP53, lysozyme, and beta-globin stock runs each report `tiny_blast_databases: true`
  yet `environment_limited: false`, `summary_downgraded: false`, `downgrade_reasons: []`
  (verified in each `report.json`). The HBB run, by contrast, *did* downgrade
  (`environment_limited: true`, `downgrade_reasons: ["environment_limited",
  "no_biologically_useful_homolog_support"]`) — but only because its homology found **no
  hits** (remote timeout). Root cause: the inference downgrade
  ([inference.py:212-275](../bioagent/pipeline/inference.py)) keys on
  `evidence_state["environment_limited"]` plus a `weak_entity` gate; the DB-scope signal
  (`tiny_blast_databases`, computed in
  [executor.py:2266-2277](../bioagent/workflow/executor.py), and the per-search
  `database_publication_ready: false` already recorded in the Phase-1
  `homology_plan.json`/`search_provenance`) is **never an input** to it. So a real accession
  with a confident entity + a 2–4 record panel never gets scope-flagged.

- **Defect B — one ambiguous `Source:` blurs function-inference vs report-synthesis
  provenance.** The lysozyme report renders `- Source: hermes`
  ([reporting.py:230](../bioagent/pipeline/reporting.py)) while the same `report.json`
  carries both `"source": "heuristic"` (the `function_inference` step) and `"source":
  "hermes"` (synthesis). A reader attributes the function hypothesis to Hermes when it was
  heuristic. Verified: the lysozyme `report.json` contains both source values.

This spec fixes both, honestly: identity confidence (from a real accession) stays separate
from search **breadth** (a tiny panel is not exhaustive), and provenance names each stage.

## Scope of this plan (what's already done vs. what remains)

Codex's "Fix Direction" list maps to current state as follows — **only Fix A and Fix B
below are outstanding code work**:

| Fix direction (report) | Status |
| --- | --- |
| 1. Launch provenance for all runs | **Done** (`bioagent/provenance.py`, `launch_context`) |
| 2. Intent routing keeps mixed workflow/literature prompts out of research-only | **Done** (`_looks_pipeline_or_workflow_request` split) |
| 3. Surface Galaxy trust readiness in doctor | **Done** (`galaxy.<server>.trusted_workflows` check) |
| 4. Declare when remote BLAST is used because local DBs are seed | **Done** (Phase-1 `homology_plan.json` records backend + `database_publication_ready` + remote flag; `homology_status` event) |
| 5. Wire tiny/seed/non-publication-ready DBs into scope-limited downgrade | **Outstanding → Fix A** |
| 6. Split `function_inference.source` / `report_synthesis.source` / `homology_backend` / `database_scope` | **Outstanding → Fix B** |
| 7. Sanitize/omit secret config from shareable bundles | **Operator hygiene** (verified: Godsgate does NOT copy configs into run output; the keys are in user-hand-copied `system.*.toml` outside the run dir). Optional guard noted in Out of Scope. |

## Constraints & Assumptions

- **Identity confidence is not breadth.** Do **not** zero out a confident entity hypothesis
  because the DB was tiny. The fix flags **search-space breadth**, leaving entity identity
  intact. A run can be "identity: lysozyme C (confident)" **and** "homology search scope:
  limited (2-record panel)" simultaneously.
- **No regression to the committed green suite.** `python3 -m pytest -q` must stay green
  (real exit code, not a `| tail` pipe). The loop20/loop50 seed runs already downgrade
  (short synthetic inputs → `weak_entity`); this change must not double-flag them or change
  their existing `downgrade_reasons` beyond adding the new scope reason where applicable.
- **Reuse existing scope signals; add no new DB inspection.** `tiny_blast_databases`
  (executor), `database_publication_ready` and backend (homology `search_provenance` from
  Phase 1), and `scientific_quality ∈ {seed, curated_panel, unknown, full}`
  ([blast.py inspect](../bioagent/integrations/blast.py)) all already exist.
- **Pure Python, deterministic, stdlib only.**

## Defect A — wire DB scope into a scope-limited downgrade

### Signal derivation (new, deterministic)

Define a run as **search-space-limited** when homology actually ran but every search was
against a non-publication-grade local database (no completed publication-grade or
remote-completed search):

```
search_space_limited =
    homology_ran
    and any(provenance)                         # at least one planned search
    and all(
        (not p["database_publication_ready"]) and p["backend"] in {"local_blast"}
        for p in homology["search_provenance"]
    )
    and not remote_completed_hit_present        # no completed remote/publication-grade hit
```

Where `homology["search_provenance"]` is the Phase-1 list (each entry has `backend`,
`database_publication_ready`, `completed`, `scientific_quality`). A run whose homology
**timed out remotely** (HBB) is already covered by `no_hits`/`environment_limited`; this
flag specifically catches the **completed-against-tiny-local-panel** case (TP53/lysozyme/
beta-globin) that currently slips through.

### Affected Files
Modify:
- `bioagent/workflow/executor.py` — compute `search_space_limited` from `context.homology`'s
  `search_provenance` + `_blast_environment_quality`, and set it on `evidence_state`
  (`context.evidence_state["search_space_limited"] = ...`) before inference quality is
  computed; thread it into the `_inference_quality` call site (the inference engine is
  invoked with `evidence_state`, [inference.py:53-58](../bioagent/pipeline/inference.py)).
- `bioagent/pipeline/inference.py` — in `_inference_quality`, read
  `evidence_state.get("search_space_limited")`; when true:
  - add `"limited_search_space"` to `downgrade_reasons`;
  - add `"search_space_limited": True` to the returned dict;
  - set `"summary_downgraded"` to `True` (a scope-limited run's *summary breadth* is
    downgraded even when the entity is confident) — change the return line
    `"summary_downgraded": low_information and raw_like and weak_entity` to
    `"summary_downgraded": (low_information and raw_like and weak_entity) or search_space_limited`.
  - Leave `environment_limited` semantics as-is (it means "no usable evidence"); do **not**
    force it true for a confident-entity scope-limited run — `search_space_limited` is the
    correct, distinct signal. (This avoids mislabeling a confident identity as "no
    evidence" and avoids perturbing `stalled_environment_limited` convergence logic.)
- `bioagent/pipeline/reporting.py` — surface the scope flag: in the structured report quality
  block include `search_space_limited` and, when true, a one-line prose scope caveat such as
  *"Homology search scope was limited to a non-publication-grade local database (N records,
  scientific_quality=<seed|curated_panel>); identity may be confident but homology breadth is
  not exhaustive."* Include the record count / `scientific_quality` from the homology
  provenance.

### Exact return-dict change (inference.py `_inference_quality`)
Add near the top: `search_space_limited = bool(evidence_state.get("search_space_limited"))`.
Append to `downgrade_reasons` after the existing appends:
```python
if search_space_limited:
    downgrade_reasons.append("limited_search_space")
```
Return dict gains `"search_space_limited": search_space_limited` and the amended
`summary_downgraded` shown above. All other keys unchanged.

### Outcome (verified expectations)
- TP53 / lysozyme / beta-globin (confident entity, 2–4 record local panels, all
  `database_publication_ready: false`): `search_space_limited: true`,
  `downgrade_reasons` includes `limited_search_space`, `summary_downgraded: true`, report
  carries the scope caveat. Entity identity + confidence unchanged.
- HBB (remote timeout, no hits): unchanged — already `environment_limited: true` with its
  existing reasons; `search_space_limited` is false (backend was remote, not local).
- loop20/loop50 seed runs (short synthetic inputs): already downgraded; they additionally
  gain `limited_search_space` where their homology ran only against the seed local DB. Their
  `summary_downgraded` was already true, so no contradictory change.
- A real run against full nr/nt or a completed remote search: `search_space_limited: false`
  (publication-ready or remote-completed) — no downgrade. No behavior change.

## Defect B — split source provenance

### Affected Files
Modify:
- `bioagent/pipeline/reporting.py` — replace the single ambiguous `- Source: {inference.source}`
  ([reporting.py:230](../bioagent/pipeline/reporting.py)) with four explicit, separately
  labeled provenance fields in both the Markdown and the structured `report.json`:
  - `function_inference.source` — the `FunctionHypothesis.source` (`heuristic` | `hermes`).
  - `report_synthesis.source` — the backend that produced the narrative synthesis
    (`hermes` when Hermes synthesized the report, else `heuristic`/`template`).
  - `homology_backend` — from `search_provenance` (`local_blast` | `ncbi_remote_blast` |
    `curated_panel`; if mixed, list distinct backends).
  - `database_scope` — `{scientific_quality, record_count, publication_ready}` summarized
    from the homology plan/state (e.g. `seed (1 record, not publication-ready)` /
    `curated_panel (3 records)` / `full`).
- `bioagent/workflow/executor.py` — pass the synthesis backend and homology backend/scope
  into the report builder so `reporting.py` can stamp them (the report build already
  receives `context.inference`, `context.homology`; add the synthesis source it used and the
  derived `database_scope`).

### Markdown shape (replace the single Source line)
```
- Function inference source: `heuristic`
- Report synthesis source: `hermes`
- Homology backend: `local_blast`
- Database scope: `curated_panel (3 records, not publication-ready)`
```
`report.json` gains a `provenance` object with the same four keys (nested objects/strings).
The old single `inference.source`/`record.source` lines elsewhere stay; only the conflated
user-facing `Source:` for the hypothesis is disambiguated.

## Implementation Plan
1. inference.py: add `search_space_limited` input + `limited_search_space` reason + amended
   `summary_downgraded`. (independent)
2. executor.py: derive `search_space_limited` from homology provenance + blast environment;
   set on `evidence_state`; pass synthesis source + `database_scope` to the report builder.
   (depends on 1)
3. reporting.py: surface `search_space_limited` + scope caveat (Fix A) and the four-field
   provenance block (Fix B). (depends on 1, 2)
4. Tests (below). (after 1–3)

## Test Plan
`tests/test_inference_quality_scope.py` (new, pure unit over `_inference_quality`):
- Confident entity (`entity_evidence.confidence = 0.97`), `hits=[one local hit]`,
  `evidence_state={"search_space_limited": True}` → result has `search_space_limited True`,
  `"limited_search_space" in downgrade_reasons`, `summary_downgraded True`.
- Same but `evidence_state={}` (no scope flag) → `summary_downgraded` follows the old rule
  (False for a confident entity) — proves we did not over-downgrade unrelated runs.
- Remote-timeout shape (`hits=[]`, `evidence_state={"environment_limited": True}`,
  no `search_space_limited`) → unchanged HBB behavior; `search_space_limited` False.

`tests/test_report_provenance.py` (new): build a report with `inference.source="heuristic"`,
synthesis source `hermes`, homology backend `local_blast`, tiny curated scope → the rendered
markdown contains all four labeled provenance lines and `report.json["provenance"]` has the
four keys with those values (function source `heuristic`, synthesis source `hermes`).

Reconcile: search `tests/` for assertions on `summary_downgraded`/`downgrade_reasons`/the old
`Source:` line and update any that a scope-limited fixture now changes.

Full suite: `python3 -m pytest -q` green (real exit code).

## Acceptance Criteria
- [ ] A stock run completed against only non-publication-grade local DBs reports
      `search_space_limited: true`, `limited_search_space` in `downgrade_reasons`,
      `summary_downgraded: true`, and a prose scope caveat — **without** lowering the entity
      identity confidence.
- [ ] A confident-entity run against full nr/nt or a completed remote search is **not**
      scope-downgraded.
- [ ] HBB-style remote-timeout runs are unchanged (still `environment_limited` with existing
      reasons; `search_space_limited` false).
- [ ] Reports (md + `report.json`) expose four distinct provenance fields:
      `function_inference.source`, `report_synthesis.source`, `homology_backend`,
      `database_scope`; a heuristic function hypothesis can no longer read as Hermes-derived.
- [ ] `python3 -m pytest -q` passes; touched assertions reconciled.
- [ ] No change to routing, evidence/preprint gates, Galaxy trust, or the research-paper
      workflow.

## Out of Scope / Follow-up
- **Secret hygiene for shareable bundles (Fix direction 7).** Verified that Godsgate does
  not copy configs into run output (the keys live in user-hand-copied `system.*.toml`
  outside the run dir). Operator action: rotate the Galaxy key, don't share those bundles.
  Optional future code guard: a `package-run` secret-pattern scan that warns/redacts before
  zipping — small, separate spec; not required for honesty of generated output.
- **Regression fixtures.** The loop50 bundles are strong fixtures for: sequence-route
  success under seed-limited local mode, scope downgrade propagation, unsupported-input
  refusal quality, and artifact completeness. Converting them into an automated assertion
  layer is worthwhile but is QA tooling, not this honesty fix.
- **Publication-grade evidence** still requires full nr/nt, a curated panel (Phase 2 of
  `godsgate-offline-compute-master-plan.md`), or completed remote BLAST — unchanged here.
