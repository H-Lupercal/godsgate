# Sequence Homology Timeout Hardening (fail fast + breadcrumbs instead of opaque hangs)

## Summary

The stock sequence `run` workflow (CLI `bioagent run <accession>` →
[bioagent/workflow/executor.py](../bioagent/workflow/executor.py)) can hang opaquely in
`homology_search`. For a protein input, the homology plan is two searches — `blastp` vs
`nr` and `tblastn` vs `nt` ([homology.py:85-89](../bioagent/pipeline/homology.py)). When
local `nr`/`nt` are seed-only (not publication-ready), `_should_use_remote` selects remote
NCBI BLAST for both ([blast.py:176-182](../bioagent/integrations/blast.py)), each bounded
only by `remote_timeout_seconds = 900` ([config.py:173](../bioagent/config.py)). The two
searches run in parallel ([homology.py:35-47](../bioagent/pipeline/homology.py)).

Two failure modes result, both observed in the alpha-globin investigation
(`investigations/alpha-globin-godsgate-run-failures-investigation.md`):

1. **External kill (no breadcrumbs).** The run was wrapped in an external 600s timeout. The
   process was SIGKILLed mid-homology before the internal 900s timeout could fire. Because
   `homology_search_started` is appended with only `{"step": "homology_search"}`
   ([executor.py:329](../bioagent/workflow/executor.py)) and `state.json` is not
   re-persisted until the step finishes, the archive shows a stale pre-homology `state.json`
   (`report_path: null`, no error) and an events log that ends at
   `homology_search_started` with **no record of what was launched** (remote vs local,
   which databases, which command).
2. **Internal timeout (silent degradation).** If the internal 900s timeout *does* fire,
   `search_plan` catches the `subprocess.TimeoutExpired` into a per-program `errors` dict
   and returns a normal result with **zero hits** ([homology.py:43-54](../bioagent/pipeline/homology.py)).
   The step "completes", the run proceeds to downstream steps as if homology merely found
   nothing, and no distinct timeout state is surfaced.

This spec makes the sequence homology step **fail fast, loudly, and with provenance**:

- **A. Pre-launch breadcrumb.** Persist the resolved homology plan (program, database,
  backend remote/local, publication-readiness, effective timeout, BLAST command) to
  `analysis/homology_plan.json` and an enriched `homology_search_plan` event, and
  `persist()` the state, **before** any BLAST subprocess launches — so even a SIGKILLed run
  shows exactly what was in flight.
- **B. Typed timeout + structured status.** Catch remote `subprocess.TimeoutExpired` as a
  typed `BlastRemoteTimeoutError`; have `search_plan` classify timeout errors and expose a
  `status` (`ok` | `degraded_no_hits` | `remote_timeout`); have `_step_homology_search`
  emit a distinct `homology_search_timeout` event and record `homology_status` in state so
  an all-timeout/all-error homology step is never silently treated as a clean zero-hit
  result.
- **C. Bounded interactive remote timeout.** Add a homology-scoped
  `homology_remote_timeout_seconds` (default **480s**) so the interactive sequence run's
  internal timeout fires *before* a typical external wrapper kills it — converting the
  opaque-SIGKILL case into the structured-timeout case from (B). Research-paper / novelty
  BLAST is **unchanged** (it does not pass the override and keeps `remote_timeout_seconds`).

This does **not** build an offline curated-database mode (see Out of Scope) and does not
change routing, filtering thresholds, or the research-paper workflow.

## Constraints & Assumptions

- **Do not change research-paper / novelty BLAST behavior.** The shorter timeout applies
  **only** to the `HomologySearchEngine` path used by the sequence `run` workflow, via an
  explicit per-call override. Any `BlastController.run` caller that does not pass the
  override keeps `remote_timeout_seconds` (900s) exactly as today.
- **`append_event` flushes immediately** ([state.py:71-83](../bioagent/pipeline/state.py))
  and `persist()` writes `state.json` ([state.py:90-95](../bioagent/pipeline/state.py));
  the breadcrumb relies on this — append the plan event and `persist()` before launching.
- **SIGKILL is uncatchable.** Breadcrumb (A) is the mitigation for external kills; (C)
  reduces how often an external kill beats the internal timeout. A SIGTERM handler is out
  of scope.
- **No new dependencies. Pure Python / stdlib.**
- **Determinism.** New classification helpers are pure functions; no clock/network/random
  beyond the existing BLAST subprocess.
- **Filtering, dedup, relaxed-hit logic, and the plan contents are unchanged** other than
  the per-call timeout and added provenance/classification fields.

Open questions: none required to implement. One tunable to confirm post-merge: the
`homology_remote_timeout_seconds` default of 480s (chosen to sit under a common 600s
external wrapper while leaving ~8 min for NCBI remote BLAST). Operators wanting exhaustive
batch remote searches raise it (up to/over `remote_timeout_seconds`) or install full local
databases.

## Affected Files

Modify:
- `bioagent/integrations/blast.py` — add `BlastRemoteTimeoutError`; `run()` gains
  `timeout_override`; catch remote `TimeoutExpired`; expose the built command.
- `bioagent/pipeline/homology.py` — thread the homology timeout into `controller.run`;
  classify timeout errors; add `status`, `timed_out`, and per-item `command`/`error_kind`
  to the result.
- `bioagent/config.py` — add `homology_remote_timeout_seconds: int = 480` to `BlastSettings`.
- `bioagent/workflow/executor.py` — `_step_homology_search`: write pre-launch breadcrumb;
  derive and surface homology status + distinct timeout event. Update the existing
  homology fallback at [executor.py:1885-1886](../bioagent/workflow/executor.py) to tag the
  error kind.
- `configs/system.example.toml`, `configs/system.toml` — document/expose
  `homology_remote_timeout_seconds` under `[blast]`.

Create:
- `tests/test_homology_timeout.py` — unit tests for the typed error, classification, and
  status derivation.

Modify (tests):
- `tests/test_research_workflow_executor.py` — assert the `homology_search_plan` breadcrumb
  artifact/event is written before homology and that a simulated remote timeout yields a
  `remote_timeout` status + `homology_search_timeout` event (mock the controller).

Delete: none.

## Public Interfaces

### B1 — typed timeout error + override (`bioagent/integrations/blast.py`)

Add alongside the existing error classes:

```python
class BlastRemoteTimeoutError(RuntimeError):
    """Raised when a remote BLAST subprocess exceeds its timeout budget."""

    def __init__(self, command: list[str], timeout_seconds: int) -> None:
        self.command = list(command)
        self.timeout_seconds = int(timeout_seconds)
        super().__init__(
            f"Remote BLAST timed out after {timeout_seconds}s: {' '.join(command)}"
        )
```

Change `BlastController.run` to accept an override and classify the timeout:

```python
def run(self, sequence: str, program: str, database_name: str, *, timeout_override: int | None = None) -> list[BlastHit]:
```

- Compute `remote = self._should_use_remote(database_name)` as today.
- Effective timeout for the subprocess: `timeout = (timeout_override or self.settings.remote_timeout_seconds) if remote else None`.
  (`timeout_override` is ignored for local runs, which stay unbounded as today.)
- Wrap the `subprocess.run(...)` call:

```python
try:
    subprocess.run(command, check=True, capture_output=True, text=True, timeout=timeout)
except subprocess.TimeoutExpired as exc:
    if remote:
        raise BlastRemoteTimeoutError(command, int(timeout or 0)) from exc
    raise
```

  Keep `check=True` (a `CalledProcessError` still propagates as today). The default-arg
  signature means existing callers (novelty BLAST, `controller.run` in `controller.py`) are
  byte-for-byte unchanged.

### B2 — classification + provenance (`bioagent/pipeline/homology.py`)

`HomologySearchEngine` gains an effective homology timeout and threads it into every
`controller.run`:

- In `search_plan`, the inner `_run` becomes:

```python
def _run(program, query_sequence, database_name):
    return program, self.controller.run(
        query_sequence, program, database_name,
        timeout_override=self.settings.homology_remote_timeout_seconds,
    )
```

- Both the parallel and serial branches must distinguish a timeout from a generic error.
  Replace the bare `errors[...] = str(exc)` assignments with classification into two
  parallel dicts:

```python
errors: dict[str, str] = {}
error_kinds: dict[str, str] = {}   # program -> "remote_timeout" | "error"
...
except BlastRemoteTimeoutError as exc:
    errors[program] = str(exc)
    error_kinds[program] = "remote_timeout"
except Exception as exc:
    errors[program] = str(exc)
    error_kinds[program] = "error"
```

  (Import `BlastRemoteTimeoutError` from `bioagent.integrations.blast`.)

- Extend each `search_provenance` entry with the BLAST command and error kind. Add a
  public helper on `BlastController` so the engine can render the command without running:

```python
# bioagent/integrations/blast.py
def describe_command(self, program: str, database_name: str, *, sequence: str = "QUERY") -> list[str]:
    """Build the BLAST command line for provenance without executing it."""
    remote = self._should_use_remote(database_name)
    return self.build_command(
        sequence=sequence, program=program, database_name=database_name,
        query_path=Path("<query.fasta>"), output_path=Path("<results.tsv>"),
        binary=self._binary_for_program(program), remote=remote,
    )
```

  Each provenance dict gains `"command": <list[str]>` and `"error_kind": error_kinds.get(program)`.

- Compute and return a top-level `status` and `timed_out`:

```python
timed_out = any(kind == "remote_timeout" for kind in error_kinds.values())
all_failed = bool(plan) and len(errors) == len(plan)
if timed_out and all_failed:
    status = "remote_timeout"
elif all_failed:
    status = "degraded_no_hits"
elif not combined_hits and not relaxed_hits and errors:
    status = "degraded_no_hits"
else:
    status = "ok"
```

  Add to the returned dict: `"status": status`, `"timed_out": timed_out`,
  `"error_kinds": error_kinds`. All existing keys (`plan`, `hits_by_program`, `raw_hits`,
  `hits`, `relaxed_hits`, `errors`, `search_provenance`) remain.

### C — config field (`bioagent/config.py`)

In `BlastSettings`, immediately after `remote_timeout_seconds`:

```python
homology_remote_timeout_seconds: int = 480
```

Document in `configs/system.example.toml` and `configs/system.toml` under `[blast]`:

```toml
# Per-search remote BLAST budget for the interactive sequence `run` homology step.
# Kept below a typical external command wrapper so the run fails fast with a structured
# REMOTE_BLAST_TIMEOUT state instead of being killed mid-search. Raise toward
# remote_timeout_seconds (or install full local nr/nt) for exhaustive batch searches.
homology_remote_timeout_seconds = 480
```

### A — pre-launch breadcrumb + status surfacing (`bioagent/workflow/executor.py`)

Rewrite `_step_homology_search` ([executor.py:455-464](../bioagent/workflow/executor.py))
so the plan and backends are persisted **before** searching:

```python
def _step_homology_search(self, context: WorkflowContext) -> dict[str, object]:
    plan = self._build_homology_plan(context)
    controller = self.pipeline.homology.controller
    plan_provenance = [
        {
            "program": item["program"],
            "database": item["database"],
            **controller.resolve_backend(item["database"]),  # backend, database_publication_ready
            "remote_timeout_seconds": self.pipeline.settings.blast.homology_remote_timeout_seconds,
            "command": controller.describe_command(item["program"], item["database"]),
        }
        for item in plan
    ]
    analysis_dir = Path(context.state_store.ensure_subdir("analysis"))
    (analysis_dir / "homology_plan.json").write_text(json.dumps(plan_provenance, indent=2), encoding="utf-8")
    context.state_store.set_context("homology_plan", plan_provenance)
    context.state_store.append_event("homology_search_plan", {"step": "homology_search", "plan": plan_provenance})
    context.state_store.persist()  # breadcrumb survives an external SIGKILL during search

    self.pipeline.ensure_homology_plan_ready(plan)
    context.homology = self.pipeline.homology.search_plan(plan, context.workflow.homology.relaxed_filters)
    context.state_store.set_context("homology", context.homology)
    status = str(context.homology.get("status", "ok"))
    context.state_store.set_context("homology_status", status)
    if status == "remote_timeout":
        context.state_store.append_event(
            "homology_search_timeout",
            {"step": "homology_search", "errors": context.homology.get("errors", {}),
             "error_kinds": context.homology.get("error_kinds", {})},
        )
    return {
        "plan": [item["program"] for item in context.homology["plan"]],
        "filtered_hits": len(context.homology["hits"]),
        "relaxed_hits": len(context.homology.get("relaxed_hits", [])),
        "errors": context.homology["errors"],
        "homology_status": status,
    }
```

(`json` and `Path` are already imported in this module.)

Update the existing homology fallback so a hard failure is tagged consistently
([executor.py:1885-1886](../bioagent/workflow/executor.py)):

```python
if step_name == "homology_search":
    context.homology = {"plan": [], "hits_by_program": {}, "raw_hits": [], "hits": [],
                        "relaxed_hits": [], "errors": {"homology_search": str(exc)},
                        "error_kinds": {"homology_search": "error"}, "status": "degraded_no_hits",
                        "timed_out": False}
```

## Implementation Plan

1. `blast.py`: add `BlastRemoteTimeoutError`, `timeout_override` on `run`, `describe_command`. (independent)
2. `config.py` + tomls: add `homology_remote_timeout_seconds = 480`. (independent)
3. `homology.py`: thread the override, classify timeout vs error, add `status`/`timed_out`/`error_kinds`/`command`. (depends on 1, 2)
4. `executor.py`: pre-launch breadcrumb + status surfacing + fallback tag. (depends on 3)
5. Tests. (after 1-4)

Steps 1 and 2 are parallel; 3 then 4 are sequential.

## Error Handling

| Case | Behavior |
| --- | --- |
| Remote search exceeds `homology_remote_timeout_seconds` | `BlastRemoteTimeoutError` raised in `run`, caught in `search_plan` → `error_kinds[program]="remote_timeout"`, result `status="remote_timeout"` (when all plan items fail), `homology_search_timeout` event emitted, `homology_status` in state. |
| One of two searches times out, the other returns hits | Per-program error recorded; `status="ok"` (hits exist); timeout still visible in `errors`/`error_kinds`/provenance. |
| Both searches return zero hits without error | `status="degraded_no_hits"` only if `errors` non-empty; a genuine clean zero-hit run keeps `status="ok"`. |
| Local (non-remote) search | `timeout_override` ignored, unbounded as today; a `CalledProcessError`/other exception → `error_kind="error"`. |
| External SIGKILL mid-search | Uncatchable, but `analysis/homology_plan.json` + `homology_search_plan` event + persisted `state.json` already on disk show the in-flight plan, backends, and commands. |
| Novelty / research-paper BLAST | No override passed → `remote_timeout_seconds` (900s) unchanged; no behavior change. |

## Test Plan

`tests/test_homology_timeout.py` (new; offline, no live BLAST):
- **Typed timeout:** monkeypatch `subprocess.run` to raise `subprocess.TimeoutExpired`; with
  a `BlastController` whose settings force remote (`remote_mode="always"`), assert
  `controller.run(..., timeout_override=5)` raises `BlastRemoteTimeoutError` carrying the
  command and `timeout_seconds==5`. With `remote_mode="never"` (local), assert the
  `TimeoutExpired` is **not** converted (re-raised as-is).
- **Classification in `search_plan`:** inject a fake controller whose `run` raises
  `BlastRemoteTimeoutError` for both plan items; assert result `status=="remote_timeout"`,
  `timed_out is True`, both `error_kinds` are `"remote_timeout"`, and `search_provenance`
  entries carry a non-empty `command`.
- **Mixed:** one item raises timeout, the other returns a hit → `status=="ok"`,
  `timed_out is True`, hits present.
- **Clean zero-hit:** both items return `[]`, no errors → `status=="ok"`.
- **`describe_command`:** returns a list starting with the program binary and containing
  `-remote` when the DB is not publication-ready under `remote_mode="fallback"`.

`tests/test_research_workflow_executor.py` (modify): in a sequence-`run` style executor test
(mock `HomologySearchEngine.search_plan` and `BlastController`), assert:
- `analysis/homology_plan.json` exists and the `homology_search_plan` event is present in
  `events.jsonl` **before** `homology_search_completed`.
- When `search_plan` returns `status="remote_timeout"`, a `homology_search_timeout` event is
  emitted and `state.json` context has `homology_status == "remote_timeout"`.

Full suite: `python3 -m pytest -q` green (verify with a real exit code, not via a `| tail`
pipe that masks pytest's status).

## Acceptance Criteria

- [ ] `BlastController.run` raises `BlastRemoteTimeoutError` (with command + timeout) on a
      remote `TimeoutExpired`; local runs are unaffected; callers without `timeout_override`
      keep 900s behavior.
- [ ] `HomologySearchEngine.search_plan` returns `status` ∈ {`ok`,`degraded_no_hits`,
      `remote_timeout`}, plus `timed_out`, `error_kinds`, and a `command` in each
      `search_provenance` entry.
- [ ] Interactive sequence homology uses `homology_remote_timeout_seconds` (default 480);
      research-paper/novelty BLAST still uses `remote_timeout_seconds`.
- [ ] `_step_homology_search` writes `analysis/homology_plan.json`, appends a
      `homology_search_plan` event, and `persist()`s **before** launching any search; the
      artifact lists program, database, backend, publication-readiness, timeout, and command.
- [ ] A `remote_timeout` homology result emits a `homology_search_timeout` event and sets
      `homology_status` in state; an all-failed search is never reported as a clean zero-hit
      `ok` result.
- [ ] `python3 -m pytest -q` passes (real exit code).
- [ ] No change to homology plan contents, hit filtering, dedup, relaxed-hit logic, routing,
      or the research-paper workflow.

## Issue Triage (from the investigation report)

**Legitimate, fixed by this spec:**
- Opaque external-kill failure with no in-flight record (report §10, §14, §18, follow-ups 1–2).
- Silent degradation to zero hits on internal remote timeout (report §14).
- Unbounded interactive remote homology vs. a shorter external wrapper (report §12, §14,
  follow-up 3).

**Legitimate but deferred (feature, not defect — see Out of Scope):**
- Seed-only local `nr`/`nt` forcing remote with no offline reproducible mode (report §11,
  follow-up 4).

**Not actionable as code defects (environmental / user-driven / already covered):**
- Hermes unavailable in attempt 1 (report §2): service not running; fixed by starting it
  (corrected run shows `ok`). Not a code bug.
- First attempt was a hand-written component fallback with deliberate overrides (report
  §1, §3–§7, §15): describes a manual non-stock script, not Godsgate behavior.
- Galaxy not configured for `base` (report §16): already surfaced by the
  `galaxy.<server>.trusted_workflows` doctor check (`specs/honest-pipeline-diagnostics.md`);
  irrelevant to sequence homology (Galaxy is not the homology backend).
- eggNOG TLS/SNI connector warning (report §17): optional connector, non-causal; belongs to
  connector-health, not this path.

## Out of Scope / Follow-up

- **Offline curated-database mode** (report follow-up 4): a supported local curated
  `nr`/`nt` substitute (the manual `component_run.py` built a 5-sequence `globin_panel`) so
  seed-only environments don't force remote BLAST. This is a feature with its own data /
  provenance / honesty-labeling design — separate spec.
- **SIGTERM flush handler** to write a partial state on catchable termination (SIGKILL
  remains uncatchable; the breadcrumb covers it).
- **Aligning the external wrapper timeout** is outside Godsgate's control; (C) instead makes
  Godsgate's own timeout fire first. Document in run guidance that an external wrapper, if
  used, should exceed `homology_remote_timeout_seconds`.
