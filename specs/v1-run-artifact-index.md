# V1 — Per-Run Artifact Index (A12)

## Summary

Every run directory gets a navigable `index.json` (+ a static `index.html`) that ties the
~20 scattered run artifacts, plus the run's blockers and next-actions, into one place.
`inspect-run` renders a readable summary instead of just listing file paths
(`bioagent/cli.py:825`). This makes a finished run — successful **or** blocked — legible.

## Constraints & Assumptions

1. **Planner role only / Codex executes.**
2. **Read-only over artifacts + one index write.** `build_run_index` recomputes no
   evidence and flips no readiness flag; it only enumerates and summarizes what the run
   already wrote.
3. **Best-effort / fail-soft.** A missing or malformed artifact must never crash the run or
   the index — it is recorded as `exists:false` or a `warnings` entry.
4. **Consumes (if present) A1/A2/A3 outputs** — facet coverage, the unblock plan, and
   citation-verification — but works on runs that predate them.
5. **Python 3.11+, style match.**

**Open questions:** none.

## Affected Files

- New `bioagent/export/run_index.py` — `build_run_index`, `write_run_index`.
- Modify `bioagent/workflow/executor.py` — call `write_run_index(run_dir)` in the run
  finalization path, adjacent to the existing `package_repo_export(...)` call
  (`executor.py:2007`; wrap in try/except so it can never fail the run).
- Modify `bioagent/cli.py` — `_inspect_run` (`cli.py:825`) builds/loads the index and
  prints a readable summary.
- New `tests/test_run_index.py`.

## Public Interfaces

```python
# bioagent/export/run_index.py
def build_run_index(run_dir: str | Path) -> dict: ...
def write_run_index(run_dir: str | Path) -> dict[str, str]:   # {"index_json": ..., "index_html": ...}
```

Index schema (`index.json`):
```python
{
  "run_dir": str,
  "generated_at": str,                 # ISO-8601 UTC
  "inputs": dict,                      # from analysis/intent_contract.json (or state.json) — input value, organism, mode
  "status": {"submission_ready": bool, # from quality_checks/submission_readiness.json
             "current_status": str},   # from analysis/post_run_verification_plan.json ("current_status")
  "artifacts": [{"name": str, "path": str, "category": str, "exists": bool}],
  "evidence": {"sources": int, "claims": int, "citations": int,
               "facet_coverage": dict | None},   # facet_coverage from A1 diagnostics if present
  "citation_check": dict | None,       # summary of quality_checks/citation_errors.json (A3)
  "blockers": [str],                   # from analysis/execution_summary.json blocking_issues + verification plan blocked_checks
  "next_actions": [dict],              # from verification plan "unblock_plan" (A2) if present, else []
  "galaxy_jobs": list,                 # from analysis/galaxy_jobs.json if present
  "warnings": [str],
}
```

Known-artifact map (`name → relative path → category`; record `exists` for each):
- `sources` → `evidence/sources.json` → evidence
- `claims` → `evidence/claims_matrix.json` → evidence
- `evidence_graph` → `evidence/evidence_graph.json` → evidence
- `references_json` → `manuscript/references.json` → manuscript
- `references_bib` → `manuscript/references.bib` → manuscript
- `manuscript` → `final_research_paper.md` → manuscript
- `execution_summary` → `analysis/execution_summary.json` → analysis
- `workflow_decisions` → `analysis/workflow_decisions.json` → analysis
- `pipeline_state` → `analysis/pipeline_state.json` → analysis
- `galaxy_jobs` → `analysis/galaxy_jobs.json` → analysis
- `verification_plan` → `analysis/post_run_verification_plan.json` → quality
- `validation_report` → `quality_checks/final_validation_report.md` → quality
- `paper_score` → `quality_checks/paper_score.json` → quality
- `unsupported_claims` → `quality_checks/unsupported_claims.json` → quality
- `citation_errors` → `quality_checks/citation_errors.json` → quality
- `reproducibility` → `quality_checks/reproducibility_check.json` → quality
- `submission_readiness` → `quality_checks/submission_readiness.json` → quality
- `run_manifest` → `provenance/run_manifest.json` → provenance

`build_run_index`:
- For each known artifact, set `exists` from `(run_dir / path).exists()`.
- `evidence` counts: `len()` of the JSON arrays in `sources.json` / `claims_matrix.json` /
  `references.json` when present (best-effort; malformed → 0 + a warning).
- `facet_coverage`: if `sources.json` (or a coverage artifact) carries the A1
  `facet_coverage` summary, include it; else `None`.
- `citation_check`: a compact summary of `citation_errors.json` (counts per status) if
  present; else `None`.
- `blockers`: union of `execution_summary.json` `blocking_issues` and the verification
  plan's `blocked_checks[*].check`.
- `next_actions`: the verification plan's `unblock_plan` (A2) if present, else `[]`.

`write_run_index`: serialize `index.json`; render `index.html` as a minimal static page
(no JS framework) listing status, the artifact table (links to each existing artifact),
blockers, and next-actions. Return both paths.

`_inspect_run` (cli.py): build the index on the fly if `index.json` is absent, then print a
readable summary — status, submission_ready, artifact count (existing/total), top blockers,
and the next-actions — instead of the current bare path dict.

## Error Handling

- Missing artifact → `exists:false`; not an error.
- Malformed JSON in an artifact → skip that derived field, append a `warnings[]` entry.
- `write_run_index` is wrapped in try/except at the finalization call site; any failure is
  logged and never aborts the run.

## Test Plan

`tests/test_run_index.py`:
- Fixture run dir with a subset of artifacts → `build_run_index` enumerates them with
  correct `exists` flags and evidence counts.
- A blocked-run fixture whose `post_run_verification_plan.json` carries an `unblock_plan` →
  `next_actions` is populated from it; `blockers` non-empty.
- `write_run_index` writes valid `index.json` + `index.html`; `_inspect_run` prints the
  summary (capture stdout).
- A garbage/truncated artifact JSON → no crash; a `warnings` entry recorded.

## Acceptance Criteria

- [ ] Every completed run dir gets `index.json` enumerating inputs, artifacts (with
      `exists`), evidence counts, citation-check, blockers, next-actions, and galaxy jobs.
- [ ] `index.html` renders the same with links to existing artifacts.
- [ ] `inspect-run` prints a readable summary (not just paths) and builds the index if
      absent.
- [ ] Missing/garbage artifacts never crash the run or the index (best-effort).
- [ ] No readiness flag changed; full suite green.
