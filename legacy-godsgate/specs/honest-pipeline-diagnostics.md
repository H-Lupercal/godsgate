# Honest Pipeline Diagnostics (doctor checks + explicit run-status taxonomy)

## Summary

When a forced bioinformatics run cannot bind a trusted/executable backend, Godsgate
today blocks correctly but communicates the block poorly: the single most concrete
blocker (an empty trusted-workflow registry) is invisible until mid-run, the Galaxy
failure mode (DNS vs auth vs empty catalog) is lumped into one opaque `warning`, and a
blocked run still emits a manuscript-shaped `final_research_paper.md` that is hard to
distinguish from a real computational result. A real forced bulk RNA-seq run
(`outputs/execute-a-real-bulk-rna-seq-bioinformatics-pipel-20260614T001147Z`) routed to
`nonsequence_pipeline_bulk_rnaseq`, blocked at
[planner.py:46](../bioagent/galaxy_capabilities/planner.py) with
*"No trusted workflow or supported single-tool Galaxy capability could be bound safely."*,
wrote `analysis/galaxy_jobs.json = []` and `execution_mode = blocked`, yet still produced
a full paper package.

This spec makes failures **legible** without changing any execution behavior. It adds:

1. A doctor check that fails-soft (warns) when **no trusted Galaxy workflow** is
   configured for the server's mapped analysis subtypes, naming the exact `promote`
   command to fix it.
2. Failure-mode **classification** added to the existing Galaxy doctor check metadata so
   DNS/network, auth, HTTP, and empty-catalog conditions are reported separately instead
   of as one `warning`.
3. An explicit, deterministic **`pipeline_run_status`** enum
   (`PIPELINE_EXECUTED` | `PIPELINE_BLOCKED` | `PIPELINE_SKIPPED` | `LITERATURE_ONLY`)
   written into `analysis/execution_summary.json` and surfaced as a banner at the top of
   `final_research_paper.md`, so a blocked run is structurally impossible to read as a
   computed result.

This is a diagnostics/observability change only. It does **not** make any pipeline
execute, populate the registry, fix networking, or add a local execution backend. Those
are explicitly out of scope (see Out of Scope).

## Constraints & Assumptions

- **No execution-behavior change.** Do not modify `decide_execution_mode`
  ([bioagent/research/execution.py](../bioagent/research/execution.py)), the planner
  ([bioagent/galaxy_capabilities/planner.py](../bioagent/galaxy_capabilities/planner.py)),
  the registry trust model
  ([bioagent/galaxy_workflows/registry.py](../bioagent/galaxy_workflows/registry.py)), or
  the executor's branch selection. Status is **derived from** existing decision fields and
  artifacts; it never alters them.
- **`pipeline_run_status` reflects pipeline execution only — never validation/preprint
  readiness.** A run can be `PIPELINE_EXECUTED` and still be Preprint-blocked by
  validation, and a run can be `LITERATURE_ONLY` and Preprint-blocked. The two concerns
  stay orthogonal. Do **not** let validation outcome flip `pipeline_run_status`.
- **Doctor must stay fast and network-tolerant.** New checks must not perform heavy or
  slow live calls. Feature 1 reads the local registry TOML only (no network). Feature 2
  reuses probe results the existing multi-server check already computes
  (`readiness_probe()` and `workflow_catalog_probe()`); it adds **no new network calls**
  on that normal path. If the legacy single-server fallback branch is reached, preserve
  zero-new-call behavior by passing an empty catalog probe into the classifier rather
  than adding a new live catalog request. Live Galaxy **tool** discovery is intentionally
  deferred to execution and is NOT probed by doctor.
- **Non-breaking metadata.** Feature 2 only adds keys to the existing
  `galaxy.<server>` check's `metadata`; it must not change that check's `status` or
  `detail` string semantics (it may append to `detail` only as specified).
- **Pure Python, stdlib only.** No new dependencies.
- **Determinism.** `derive_pipeline_run_status` and `_classify_galaxy_probe` are pure
  functions of their inputs with no clock/network/random use.

Open questions: none. All inputs are present in the current code paths (verified).

## Affected Files

Modify:
- `bioagent/research/execution.py` — add `derive_pipeline_run_status(...)`; set
  `pipeline_run_status` inside `write_execution_artifacts`.
- `bioagent/validation.py` — add `_classify_galaxy_probe(...)`; enrich `_check_galaxy`
  metadata; add `_check_galaxy_trusted_workflows(...)`; call it from
  `validate_environment`.
- `bioagent/writing/compiler.py` — add optional `status_banner` param to
  `compile_manuscript`.
- `bioagent/workflow/executor.py` — in `_step_compile_final_paper`, derive the status
  banner and pass it to `compile_manuscript`.

Create:
- `tests/test_pipeline_run_status.py` — unit tests for `derive_pipeline_run_status`.
- `tests/test_galaxy_doctor_diagnostics.py` — unit tests for `_classify_galaxy_probe`
  and `_check_galaxy_trusted_workflows`.

Modify (tests):
- `tests/test_onboarding.py` — reconcile any assertion on the exact number/names of
  doctor checks (Feature 1 adds new `galaxy.<server>.trusted_workflows` checks).
- `tests/test_research_workflow_executor.py` — assert `pipeline_run_status` is present in
  `execution_summary.json` and the banner appears in `final_research_paper.md`.

Delete: none.

## Public Interfaces

### Feature 3 — status derivation (new, in `bioagent/research/execution.py`)

```python
PIPELINE_RUN_STATUSES = ("PIPELINE_EXECUTED", "PIPELINE_BLOCKED", "PIPELINE_SKIPPED", "LITERATURE_ONLY")

def derive_pipeline_run_status(
    execution_decision: dict[str, object],
    galaxy_jobs: list[dict[str, object]] | None,
) -> str:
    """Deterministic, total classification of what the pipeline step actually did.

    Reads only these keys from execution_decision (all already populated by
    decide_execution_mode / the executor blocked path):
      execution_mode, branch, needs_pipeline, executable, execution_contract_status
    """
```

Exact body (use verbatim — order matters, first match wins):

```python
def derive_pipeline_run_status(execution_decision, galaxy_jobs):
    decision = dict(execution_decision or {})
    execution_mode = str(decision.get("execution_mode") or "")
    branch = str(decision.get("branch") or "")
    needs_pipeline = bool(decision.get("needs_pipeline"))
    executable = bool(decision.get("executable"))
    contract_status = str(decision.get("execution_contract_status") or "")
    jobs_ran = isinstance(galaxy_jobs, list) and len(galaxy_jobs) > 0

    executed = jobs_ran or (
        execution_mode in {"galaxy_pipeline", "local_pipeline"}
        and executable
        and contract_status != "not_executable"
    )
    if executed:
        return "PIPELINE_EXECUTED"
    if execution_mode == "blocked" or contract_status == "not_executable":
        return "PIPELINE_BLOCKED"
    if not needs_pipeline and branch == "literature_only":
        return "LITERATURE_ONLY"
    return "PIPELINE_SKIPPED"
```

Edge note: `execution_mode == "data_acquisition_pending"` (inputs still being staged)
falls through to `PIPELINE_SKIPPED`; that is acceptable and documented — no 5th status.

### Feature 3 — write the status (in `write_execution_artifacts`)

In `write_execution_artifacts`
([bioagent/research/execution.py](../bioagent/research/execution.py)), the summary dict is
built inline (the `json.dumps({...})` passed to `summary_path.write_text`). Add the key
`"pipeline_run_status": derive_pipeline_run_status(execution_decision, galaxy_jobs)` to
that dict (compute `galaxy_jobs or []`). It must appear in the persisted
`analysis/execution_summary.json`. Do not add it to `analysis/workflow_decisions.json`.

`_update_execution_summary_with_validation`
([bioagent/workflow/executor.py:2320](../bioagent/workflow/executor.py)) must **not**
read, recompute, or overwrite `pipeline_run_status`. Leave it exactly as written by
`write_execution_artifacts`.

### Feature 3 — report banner (in `bioagent/writing/compiler.py`)

Change the signature of `compile_manuscript` to add a keyword-only optional param:

```python
def compile_manuscript(
    output_dir: str | Path,
    title: str,
    sections: list[SectionDraft],
    references_bib_path: str | None = None,
    requested_formats: list[str] | None = None,
    *,
    status_banner: str | None = None,
) -> dict[str, object]:
```

Behavior: when `status_banner` is a non-empty string, the markdown body becomes
`[f"# {title}", "", status_banner.strip(), ""]` followed by the existing per-section
content (i.e., insert the banner line immediately after the title and its blank line).
When `status_banner` is None/empty, behavior is unchanged. The banner is included in both
the `.md` and `.html` outputs (it flows through the same `markdown_text`). All other
callers of `compile_manuscript` that do not pass `status_banner` are unaffected.

### Feature 3 — derive + pass the banner (in `bioagent/workflow/executor.py`)

In `_step_compile_final_paper`
([bioagent/workflow/executor.py](../bioagent/workflow/executor.py)), before calling
`compile_manuscript`, compute:

```python
from bioagent.research.execution import derive_pipeline_run_status  # add to existing import line if absent

run_status = derive_pipeline_run_status(context.execution_decision or {}, context.galaxy_jobs or [])
status_banner = _pipeline_status_banner(run_status, context.execution_decision or {})
```

Then pass `status_banner=status_banner` to the `compile_manuscript(...)` call.

Add this module-level helper to `bioagent/workflow/executor.py`:

```python
def _pipeline_status_banner(run_status: str, execution_decision: dict[str, object]) -> str:
    blocking = [str(item) for item in (execution_decision.get("blocking_issues", []) or []) if str(item)]
    reason = blocking[0] if blocking else "no executable backend was bound"
    if run_status == "PIPELINE_EXECUTED":
        return ("> **Run status: PIPELINE_EXECUTED.** A bioinformatics pipeline executed for this run; "
                "see `analysis/galaxy_jobs.json` for execution provenance.")
    if run_status == "PIPELINE_BLOCKED":
        return ("> **Run status: PIPELINE_BLOCKED — NO COMPUTATIONAL RESULTS.** A pipeline was required but "
                f"could not execute ({reason}). Any quantitative statements below come from literature "
                "synthesis only, not from an executed analysis.")
    if run_status == "PIPELINE_SKIPPED":
        return ("> **Run status: PIPELINE_SKIPPED.** No bioinformatics pipeline was run for this request; "
                "this document is a literature/design synthesis, not a computational result.")
    return ("> **Run status: LITERATURE_ONLY.** This is a literature evidence synthesis. "
            "No bioinformatics pipeline was executed.")
```

The banner is added regardless of validation outcome (including when `title` is
`"Preprint Readiness Blocked"`).

### Feature 1 — trusted-workflow doctor check (in `bioagent/validation.py`)

New helper, appended to the checks in `validate_environment` immediately after the
existing `checks.extend(_check_galaxy(settings))` line
([bioagent/validation.py:30](../bioagent/validation.py)):

```python
    checks.extend(_check_galaxy_trusted_workflows(settings))
```

```python
def _check_galaxy_trusted_workflows(settings: Settings) -> list[EnvironmentCheck]:
    """Warn (do not fail) when a Galaxy server has mapped analysis subtypes but no trusted
    workflow registry entry (or valid legacy mapping) to execute them. Reads the local
    registry TOML only; performs no network calls."""
```

Logic:
- If no Galaxy integration is enabled
  (`not any(server.enabled for server in settings.galaxy_servers.values()) and not settings.galaxy.enabled`):
  return a single `EnvironmentCheck(name="galaxy.trusted_workflows", status="skipped",
  required=False, detail="Galaxy integration is disabled.")`. This special case matters
  because `Settings` seeds `settings.galaxy_servers["base"]` even when Galaxy is disabled.
- Resolve `registry_path = Path(settings.galaxy_workflow_registry.workflow_registry_path)`.
  If `not registry_path.is_file()`, return one global warning check:
  `EnvironmentCheck(name="galaxy.trusted_workflows", status="warning", required=False,
  detail=f"Galaxy workflow registry file is missing at {registry_path}; pipeline workflow trust cannot be evaluated.")`.
- Load the registry once:
  `registry = GalaxyWorkflowRegistry.load(registry_path)` (import `GalaxyWorkflowRegistry`
  from `bioagent.galaxy_workflows`). Wrap in try/except; on parse/read failure produce
  one global check `status="warning"` with
  `detail=f"Galaxy workflow registry could not be loaded from {registry_path}: {exc}"`.
- Determine the server set:
  - If `settings.galaxy_servers` is non-empty: iterate `settings.galaxy_servers.items()`
    as `(server_name, server_settings)`; `workflow_mappings = dict(server_settings.workflow_mappings or {})`;
    `enabled = bool(server_settings.enabled)`.
  - Else: single server `server_name = "legacy"`, `workflow_mappings = dict(settings.galaxy.workflow_mappings or {})`,
    `enabled = bool(settings.galaxy.enabled)`.
- For each server, compute per-subtype trust:
  - `subtypes = sorted(workflow_mappings.keys())`
  - For each `subtype`:
    - `trusted_registry = registry.entries_for(server_name=server_name, analysis_subtype=subtype, include_candidates=False)`
      (these are already trusted-only).
    - `legacy = [e for e in GalaxyWorkflowRegistry.legacy_entries(server_name, workflow_mappings) if e.supports(subtype) and e.trusted]`
    - subtype is "configured" if `len(trusted_registry) > 0 or len(legacy) > 0`.
  - `configured_subtypes = [st for st in subtypes if configured(st)]`
  - `unconfigured_subtypes = [st for st in subtypes if not configured(st)]`
- Status & detail per server:
  - If `not enabled`: `status="skipped"`,
    `detail=f"Galaxy server '{server_name}' is disabled; trusted-workflow check skipped."`
  - Elif `not subtypes`: `status="warning"`,
    `detail=f"Galaxy server '{server_name}' has no workflow mappings configured."`
  - Elif `configured_subtypes and unconfigured_subtypes`: `status="warning"`,
    `detail=(f"Galaxy server '{server_name}' has trusted workflows for: {', '.join(configured_subtypes)}. "
             f"No trusted workflow for: {', '.join(unconfigured_subtypes)}.")`
  - Elif `configured_subtypes`: `status="ok"`,
    `detail=f"Galaxy server '{server_name}' has trusted workflows for: {', '.join(configured_subtypes)}."`
  - Else (`subtypes` present, none configured): `status="warning"`,
    `detail=(f"No trusted Galaxy workflow is configured for server '{server_name}'; "
             f"pipeline execution for [{', '.join(subtypes)}] will block. Promote one with: "
             f"python3 -m bioagent.cli galaxy-workflows promote --candidate-id <workflow-id> "
             f"--analysis-subtype <subtype>.")`
- `required=False` for every check (Galaxy is optional).
- `name = f"galaxy.{server_name}.trusted_workflows"`.
- `metadata = {"server_name": server_name, "registry_path": str(settings.galaxy_workflow_registry.workflow_registry_path), "configured_subtypes": configured_subtypes, "unconfigured_subtypes": unconfigured_subtypes, "mapped_subtype_count": len(subtypes)}`.
- Return the list of checks (one per server).

### Feature 2 — Galaxy probe failure-mode classification (in `bioagent/validation.py`)

New pure helper:

```python
def _classify_galaxy_probe(readiness_probe: dict, catalog_probe: dict) -> dict[str, object]:
    """Classify the readiness + catalog probe results into separable failure modes.
    Pure function of the two probe dicts; no I/O."""
```

Logic (string-signature based; `readiness_probe`/`catalog_probe` are the dicts returned
by `GalaxyClient.readiness_probe()` and `GalaxyClient.workflow_catalog_probe()`, each
shaped `{"ok": bool, "detail": str, ...}`):

```python
def _classify_galaxy_probe(readiness_probe, catalog_probe):
    rp = dict(readiness_probe or {})
    cp = dict(catalog_probe or {})
    reachable = bool(rp.get("ok"))
    readiness_detail = str(rp.get("detail") or "")
    catalog_detail = str(cp.get("detail") or "")
    combined_detail = " ".join(item for item in (readiness_detail, catalog_detail) if item).strip()
    lowered = combined_detail.lower()
    network_signatures = ("name or service not known", "temporary failure in name resolution",
                          "connection refused", "failed to establish", "timed out",
                          "max retries", "[errno", "no route to host", "connection reset")
    auth_signatures = ("401", "403", "unauthorized", "forbidden", "invalid api key",
                       "api key is not configured", "api key")
    catalog_ok = bool(cp.get("ok"))
    workflow_count = int(cp.get("workflow_count", 0) or 0)
    empty_catalog = bool(reachable and catalog_ok and workflow_count == 0)
    auth_ok = not any(sig in lowered for sig in auth_signatures)
    dns_error = any(sig in lowered for sig in network_signatures)
    if reachable:
        if "disabled" in lowered:
            failure_category = "disabled"
        elif dns_error:
            failure_category = "network_dns"
        elif not auth_ok:
            failure_category = "auth"
        elif not catalog_ok:
            failure_category = "http" if ("http" in lowered or "status" in lowered) else "catalog"
        elif empty_catalog:
            failure_category = "empty_catalog"
        else:
            failure_category = "ok"
    else:
        if "disabled" in lowered:
            failure_category = "disabled"
        elif dns_error:
            failure_category = "network_dns"
        elif not auth_ok:
            failure_category = "auth"
        elif "http" in lowered or "status" in lowered:
            failure_category = "http"
        else:
            failure_category = "unknown"
    return {
        "reachable": reachable,
        "auth_ok": auth_ok,
        "dns_or_network_error": dns_error,
        "catalog_ok": catalog_ok,
        "workflow_count": workflow_count,
        "empty_catalog": empty_catalog,
        "failure_category": failure_category,
        "failure_detail": combined_detail,
        "readiness_detail": readiness_detail,
        "catalog_detail": catalog_detail,
    }
```

Wire it into the existing `_check_galaxy` per-server check
([bioagent/validation.py:325-352](../bioagent/validation.py)): after computing `probe`
and `catalog_probe`, add `"discovery": _classify_galaxy_probe(probe, catalog_probe)` to
that check's `metadata` dict. Do **not** change the check's `status` or `detail`. Apply
the same enrichment to the legacy single-server branch
([bioagent/validation.py:354-362](../bioagent/validation.py)) without adding a new
network call: set `catalog_probe = {}` and add
`metadata={"discovery": _classify_galaxy_probe(probe, catalog_probe)}` to that
`EnvironmentCheck` (it currently passes no metadata). This preserves the no-new-call
constraint while still classifying legacy disabled/auth/network readiness failures.

## Implementation Plan

1. `bioagent/research/execution.py`: add `PIPELINE_RUN_STATUSES` and
   `derive_pipeline_run_status`; set `pipeline_run_status` in the
   `write_execution_artifacts` summary dict. (independent)
2. `bioagent/writing/compiler.py`: add `status_banner` kwarg to `compile_manuscript`.
   (independent)
3. `bioagent/workflow/executor.py`: add `_pipeline_status_banner`; derive status and pass
   `status_banner` in `_step_compile_final_paper`; ensure
   `derive_pipeline_run_status` is imported. (depends on 1 & 2)
4. `bioagent/validation.py`: add `_classify_galaxy_probe`; enrich `_check_galaxy`
   metadata; add `_check_galaxy_trusted_workflows` and call it in `validate_environment`.
   (independent of 1-3)
5. Tests (see Test Plan). (after 1-4)

Steps 1, 2, 4 can run in parallel; 3 depends on 1+2.

## Error Handling

| Failure mode | Behavior |
| --- | --- |
| Registry TOML missing in Feature 1 | One global check `status="warning"`, detail names the missing path; never raises. |
| Registry TOML unreadable or malformed in Feature 1 | One global check `status="warning"`, detail names the path + exception; never raises. |
| `execution_decision` missing keys in `derive_pipeline_run_status` | Treated as empty/falsey via `dict(... or {})` and `.get`; returns a valid status (defaults toward `PIPELINE_SKIPPED`/`LITERATURE_ONLY`); never raises. |
| `galaxy_jobs` is None or not a list | `jobs_ran = False`; no raise. |
| `status_banner` None/empty | `compile_manuscript` output identical to today. |
| Galaxy disabled | Feature 1 returns one global `galaxy.trusted_workflows` skipped check even though `Settings` seeds a disabled `base` server; Feature 2 still classifies the existing Galaxy check as `failure_category="disabled"` when its readiness detail reports disabled. |
| `_classify_galaxy_probe` given empty dicts | Returns `reachable=False`, `failure_category="unknown"`; never raises. |

## Test Plan

All unit tests are offline (no live Galaxy/network).

`tests/test_pipeline_run_status.py` (new) — table-driven over `derive_pipeline_run_status`:
- `{"execution_mode": "galaxy_pipeline", "executable": True}`, `galaxy_jobs=[{"id": "j1"}]`
  → `PIPELINE_EXECUTED`.
- `{"execution_mode": "local_pipeline", "executable": True, "execution_contract_status": "executable", "branch": "sequence_pipeline_local"}`,
  `galaxy_jobs=[]` → `PIPELINE_EXECUTED`.
- `{"execution_mode": "blocked", "needs_pipeline": True, "branch": "nonsequence_pipeline_bulk_rnaseq", "execution_contract_status": "not_executable"}`,
  `galaxy_jobs=[]` → `PIPELINE_BLOCKED`.
- `{"execution_mode": "galaxy_pipeline", "executable": True, "execution_contract_status": "not_executable"}`,
  `galaxy_jobs=[]` → `PIPELINE_BLOCKED` (contract veto beats mode).
- `{"execution_mode": "literature_only", "needs_pipeline": False, "branch": "literature_only"}`,
  `galaxy_jobs=[]` → `LITERATURE_ONLY`.
- `{"execution_mode": "data_acquisition_pending", "needs_pipeline": True, "branch": "nonsequence_pipeline_bulk_rnaseq", "executable": False}`,
  `galaxy_jobs=None` → `PIPELINE_SKIPPED`.
- `{}` (empty), `galaxy_jobs=None` → one of the enum values, no raise (assert in
  `PIPELINE_RUN_STATUSES`).

`tests/test_galaxy_doctor_diagnostics.py` (new):
- `_classify_galaxy_probe`:
  - reachable+catalog ok with `workflow_count=2` → `failure_category="ok"`,
    `reachable=True`, `catalog_ok=True`, `empty_catalog=False`.
  - reachable+catalog ok with `workflow_count=0` → `failure_category="empty_catalog"`,
    `empty_catalog=True`.
  - reachable, catalog `{"ok": False, "detail": "Workflow catalog probe failed: unexpected response"}`
    → `failure_category="catalog"`.
  - reachable, catalog `{"ok": False, "detail": "Workflow catalog probe failed: HTTP 403 Forbidden"}`
    → `failure_category="auth"`, `auth_ok=False`.
  - reachable, catalog `{"ok": False, "detail": "Workflow catalog probe failed: [Errno -2] Name or service not known"}`
    → `failure_category="network_dns"`, `dns_or_network_error=True`.
  - `{"ok": False, "detail": "Galaxy API probe failed: [Errno -2] Name or service not known"}`
    → `failure_category="network_dns"`, `dns_or_network_error=True`.
  - `{"ok": False, "detail": "Galaxy API probe failed: HTTP 403 Forbidden"}`
    → `failure_category="auth"`, `auth_ok=False`.
  - `{"ok": False, "detail": "Galaxy integration is disabled."}` → `failure_category="disabled"`.
- `_check_galaxy_trusted_workflows` using a temp registry file:
  - Build a `Settings` (via `Settings.load` on a temp config, or by constructing the
    galaxy settings directly) with one enabled server `base` whose `workflow_mappings`
    includes `bulk_rnaseq_count_matrix`, and `galaxy_workflow_registry.workflow_registry_path`
    pointing at a temp TOML.
  - Empty registry TOML (`[registry]\nversion = 1\n`) → check
    `galaxy.base.trusted_workflows` has `status="warning"` and the detail contains
    `galaxy-workflows promote`.
  - Missing registry TOML path → one global `galaxy.trusted_workflows` warning and detail
    names the missing path.
  - Registry TOML containing a `status="trusted"` workflow with a non-placeholder
    `workflow_id` and `analysis_subtypes=["bulk_rnaseq_count_matrix"]` for server `base`
    → `status="ok"` and `bulk_rnaseq_count_matrix` in `metadata["configured_subtypes"]`.
  - Registry TOML containing a trusted workflow for one mapped subtype but not another
    mapped subtype → `status="warning"`, configured subtype in
    `metadata["configured_subtypes"]`, missing subtype in
    `metadata["unconfigured_subtypes"]`.
  - Galaxy disabled settings → single `galaxy.trusted_workflows` check `status="skipped"`.

`tests/test_paper_compiler.py` (modify):
- Add a backward-compatibility test that calls `compile_manuscript(...)` without
  `status_banner` and asserts the markdown text is exactly:
  `"# Test Paper\n\n## Introduction\n\nHello world.\n\n## Conclusion\n\nDone.\n"`.
- Add a banner test that calls `compile_manuscript(..., status_banner="> **Run status: PIPELINE_BLOCKED — NO COMPUTATIONAL RESULTS.**")`
  and asserts both `final_research_paper.md` and `final_research_paper.html` contain the
  banner immediately after the title.

`tests/test_onboarding.py` (modify): if any existing assertion checks the exact count or
exact name set of doctor checks, update it to include the new
`galaxy.<server>.trusted_workflows` check name(s). Do not weaken unrelated assertions.

`tests/test_research_workflow_executor.py` (modify): in an existing end-to-end blocked or
literature-only executor scenario, assert:
- `json.loads(.../analysis/execution_summary.json)["pipeline_run_status"]` is in
  `PIPELINE_RUN_STATUSES`.
- For a blocked pipeline scenario it equals `PIPELINE_BLOCKED` and
  `final_research_paper.md` contains `Run status: PIPELINE_BLOCKED`.
- For a literature-only scenario it equals `LITERATURE_ONLY` and
  `final_research_paper.md` contains `Run status: LITERATURE_ONLY`.

Full suite: `python3 -m pytest -q` green.

## Acceptance Criteria

- [ ] `analysis/execution_summary.json` of every run contains a `pipeline_run_status` whose
      value is one of `PIPELINE_EXECUTED`, `PIPELINE_BLOCKED`, `PIPELINE_SKIPPED`,
      `LITERATURE_ONLY`, derived only from execution-decision fields + `galaxy_jobs`
      (never from validation outcome).
- [ ] Re-running the archived forced bulk RNA-seq scenario yields
      `pipeline_run_status == "PIPELINE_BLOCKED"` (it wrote `galaxy_jobs=[]`,
      `execution_mode=blocked`, `execution_contract_status=not_executable`).
- [ ] `final_research_paper.md` begins (after the title line) with a one-line
      `> **Run status: …` banner matching the run's status; for non-executed runs the
      banner states no computational results / literature synthesis.
- [ ] `compile_manuscript` is backward compatible: callers not passing `status_banner`
      produce byte-identical markdown to before.
- [ ] `doctor` output includes a `galaxy.<server>.trusted_workflows` check; with the
      current empty `configs/galaxy_workflows.toml` it reports `warning` and its `detail`
      contains the `galaxy-workflows promote` command.
- [ ] The existing `galaxy.<server>` doctor check gains a `metadata.discovery` object with
      keys `reachable`, `auth_ok`, `dns_or_network_error`, `catalog_ok`, `workflow_count`,
      `empty_catalog`, `failure_category`, `failure_detail`, `readiness_detail`, and
      `catalog_detail`; its `status` and `detail` are otherwise unchanged.
- [ ] No change to routing, planner, registry trust, or executor branch selection: a run
      that blocked before still blocks; one that executed before still executes.
- [ ] `python3 -m pytest -q` passes; doctor-count assertions reconciled.

## Out of Scope / Follow-up

- Populating `configs/galaxy_workflows.toml` with a real trusted workflow (requires a
  reachable Galaxy account + a real workflow ID via `galaxy-workflows discover/promote`,
  which already exist — this is an operator action, not code).
- Fixing Galaxy network/DNS reachability (environment).
- A first-class **local** bulk RNA-seq executor so a count matrix runs without Galaxy
  (the larger "make it actually compute" effort; deliberately deferred — separate spec).
- Live Galaxy tool-catalog discovery inside doctor (kept out to keep doctor fast/robust;
  tool discovery stays deferred to execution).
- The out-of-band `local_fallback_pipeline/` smoke artifact seen in the inspected run is
  not produced by `bioagent/` code; this spec does not adopt, bless, or remove it. If a
  local executor is added later, that spec should make its outputs first-class and gate
  their scientific quality honestly.
