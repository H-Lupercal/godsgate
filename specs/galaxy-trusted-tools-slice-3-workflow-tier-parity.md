# Slice 3 — Workflow Registry Tier Parity

> Read `specs/galaxy-trusted-tools-overview.md` and
> `specs/galaxy-trusted-tools-slice-1-tool-registry.md` first. This slice depends on
> Slice 1's tier model + trusted-source catalog and must not start until Slice 1's
> full suite (`python3 -m pytest -q`) is green. Slice 2 is **not** a prerequisite
> (this slice works with empty pins), but is recommended so promoted workflows carry
> real content hashes.

## Summary

Bring the existing trusted **workflow** registry
([bioagent/galaxy_workflows/registry.py](../bioagent/galaxy_workflows/registry.py)) to
the same tiered, provenance-backed trust model the tool registry got in Slice 1.
Today a workflow entry has only `status ∈ {trusted, candidate, disabled}`
([registry.py:11](../bioagent/galaxy_workflows/registry.py#L11)) and promotion records
only loose provenance ([registry.py:166-200](../bioagent/galaxy_workflows/registry.py#L166-L200)) —
diagnosis-report root cause #2. After this slice, workflows have
`trusted_provenance` / `trusted_validated` tiers, a `source_id` link into
`configs/galaxy_trusted_sources.toml`, structured provenance + validation, a
catalog-backed promotion path (`galaxy-workflows promote --source-id iwc_rnaseq_de`),
and the same permissive auto-run rule (+ the same default-OFF
`require_validation_for_result_roles` gate) as tools.

## Constraints & Assumptions

- **Backward compatibility is required.** Existing entries/configs using
  `status = "trusted"` must keep working: treat legacy `"trusted"` as
  `trusted_provenance`. The `trusted` property (used widely, e.g.
  [registry.py:51-53](../bioagent/galaxy_workflows/registry.py#L51-L53),
  [validation.py:524](../bioagent/validation.py#L524),
  [registry.py:158](../bioagent/galaxy_workflows/registry.py#L158)) must continue to
  return True for any trusted tier.
- The selector
  ([galaxy_workflow_selector.py:235-236](../bioagent/research/galaxy_workflow_selector.py#L235-L236))
  filters registry candidates with `status = str(entry.get("status") …); if status
  != "trusted": continue`. Update that compare to accept any trusted tier
  (`status not in {"trusted", "trusted_provenance", "trusted_validated"}`). The same
  function also hardcodes `"status": "trusted"` and
  `"selection_mode": "registry_trusted"` in the selected resolution
  ([galaxy_workflow_selector.py:282, 292](../bioagent/research/galaxy_workflow_selector.py#L282-L292));
  leave `selection_mode` as `registry_trusted` (the planner keys on it) and add
  `"trust_tier"` from the selected entry to the resolution.
- Keep the `legacy_entries` path
  ([registry.py:222-246](../bioagent/galaxy_workflows/registry.py#L222-L246)); legacy
  mappings promote to `trusted_provenance`.
- Do not change tool-registry code from Slice 1; reuse its
  `result_bearing_output_roles` config and the planner gate concept for workflows.

**Open questions:** none. Mirror Slice 1's tool registry decisions exactly.

## Affected Files

### Modify
- `bioagent/galaxy_workflows/registry.py` — tier statuses, provenance/validation/
  source_id fields, `validated`/`trust_tier` properties, `promote_from_source`,
  keep `promote_candidate` (mark `trusted_provenance`).
- `bioagent/research/galaxy_workflow_selector.py` — select both trusted tiers; carry
  `trust_tier` into the resolution metadata.
- `bioagent/galaxy_capabilities/planner.py` — apply the same default-OFF validation
  gate to the workflow branch for result-bearing output roles.
- `bioagent/controller.py` — `promote_galaxy_workflow_candidate` gains an optional
  `--source-id` path; pass the workflow gate policy; record `trust_tier` in outputs.
- `bioagent/cli.py` — `galaxy-workflows promote` gains `--source-id`, `--validated`,
  `--evidence` (keep `--candidate-id` working).
- `bioagent/validation.py` — extend the unified `_check_galaxy_trusted_execution`
  (from Slice 1) to report the workflow trust tier per covered subtype.
- `configs/galaxy_workflows.toml` — refresh the example comment to show tiers +
  `source_id`.
- `tests/test_galaxy_workflow_registry.py` (or the existing workflow registry test
  file) — tier behavior; backward-compat for `status = "trusted"`.

## Public Interfaces

### `bioagent/galaxy_workflows/registry.py`

```python
VALID_STATUSES = {"trusted_validated", "trusted_provenance", "trusted", "candidate", "disabled"}
# "trusted" retained as a backward-compatible alias for trusted_provenance.
```

Add fields to `GalaxyWorkflowRegistryEntry` (after `provenance`):
`source_id: str = ""`, `validation: dict[str, Any] = field(default_factory=dict)`.
Thread through `from_dict`/`to_dict`/`to_selector_candidate`.

Properties:
```python
@property
def trusted(self) -> bool:
    return self.status in {"trusted", "trusted_provenance", "trusted_validated"} and self.has_valid_workflow_id()
@property
def validated(self) -> bool:
    return self.status == "trusted_validated" and self.has_valid_workflow_id()
@property
def trust_tier(self) -> str:
    if self.status == "trusted_validated": return "validated"
    if self.status in {"trusted", "trusted_provenance"}: return "provenance"
    return ""
```

`to_selector_candidate` adds `"trust_tier": self.trust_tier` and
`"source_id": self.source_id` to its dict.

Add:
```python
def promote_from_source(
    self,
    source: "TrustedSourceEntry",      # kind must be "workflow"
    *,
    workflow_id: str,                  # the server-bound (possibly imported) workflow id
    server_name: str = "base",
    registry_id: str | None = None,
    status: str = "trusted_provenance",
    validation: dict[str, Any] | None = None,
    analysis_subtype: str | None = None,
) -> GalaxyWorkflowRegistryEntry: ...
```
Builds an entry from the catalog workflow source (input/output roles, selection
keywords, description), sets `source_id`, structured `provenance`
(provider/source_repo/source_path/source_ref/source_url/content_sha256/content_pinned/
workflow_trs_id), `validation`, and `inputs_by` defaulting to `"step_id"`. Raises
`ValueError` if `status` not in `{"trusted_provenance", "trusted_validated"}` or
`source.kind != "workflow"`.

Keep `promote_candidate`
([registry.py:166-200](../bioagent/galaxy_workflows/registry.py#L166-L200)) but set
`status="trusted_provenance"` (was `"trusted"`); its `trusted` semantics are
unchanged because `trusted_provenance` is a trusted tier.

`validate_registry_entry`: where it currently special-cases `status == "disabled"`
([registry.py:254-255](../bioagent/galaxy_workflows/registry.py#L254-L255)) keep as
is; add `details["trust_tier"] = entry.trust_tier`.

### `bioagent/research/galaxy_workflow_selector.py`

Replace the `status == "trusted"` filter for registry entries with a check that the
candidate's status is a trusted tier (accept `trusted`, `trusted_provenance`,
`trusted_validated`). When a registry entry is selected, set
`resolution["trust_tier"]` from the entry. The planner already keys auto-run on
`selection_mode == "registry_trusted"` / `source == "registry"`
([planner.py:84-95](../bioagent/galaxy_capabilities/planner.py#L84-L95)); keep that —
just ensure both tiers reach it.

### `bioagent/galaxy_capabilities/planner.py`

In `_plan_workflow`, after a `registry_trusted` candidate would auto-run
([planner.py:84-95](../bioagent/galaxy_capabilities/planner.py#L84-L95)), apply the
same optional gate used for tools (default OFF): if
`policy.get("require_validation_for_result_roles")` and the candidate's
`metadata.trust_tier != "validated"` and any mapped output role is in
`policy["result_bearing_output_roles"]`, return a `workflow_review_required` plan
with `blocking_issues=["workflow_validation_required"]` instead of auto-running. With
the default (`false`), behavior is unchanged.

`plan_galaxy_execution` should pass the same `policy` keys for the workflow branch;
the controller already builds `policy` (Slice 1 step 7) — reuse it.

### `bioagent/controller.py`

`promote_galaxy_workflow_candidate` gains an optional `source_id` parameter and a
`validated`/`evidence` path. When `source_id` is provided: load
`TrustedSourceCatalog`, get the workflow source, resolve the server workflow id
(discover the candidate by the catalog's selection keywords or accept an explicit
`--candidate-id`/`--workflow-id` to bind), then `promote_from_source`. When
`source_id` is absent: keep today's discovered-candidate promotion
([controller.py:289-325](../bioagent/controller.py#L289-L325)) but the resulting
status is `trusted_provenance`.

Pass `policy` (including `require_validation_for_result_roles` /
`result_bearing_output_roles` from `settings.galaxy_tool_registry`) into
`run_dynamic_galaxy_analysis`'s planner call so the workflow gate is wired (reuse the
same policy dict built in Slice 1).

### `bioagent/cli.py`

`galaxy-workflows promote` adds `--source-id` (optional), `--validated`
(`store_true`), `--evidence` (default None), and `--workflow-id` (optional, the
server-bound id to use with `--source-id`). Keep `--candidate-id` optional now;
require **exactly one** of `--candidate-id` or `--source-id` (validate in the handler,
`parser.error` otherwise).

### `bioagent/validation.py`

Slice 1 replaced the workflow-only check with `_check_galaxy_trusted_execution`.
Extend that unified check's metadata to record the workflow trust tier per covered
subtype — add `subtype_tiers: {subtype: "provenance" | "validated"}` for subtypes
covered by a trusted workflow. No status-logic change.

## Implementation Plan

1. Registry: statuses, fields, properties, `promote_from_source`, `promote_candidate`
   status change, `validate_registry_entry` tier detail. (Foundation.)
2. Selector: trusted-tier filter + `trust_tier` in resolution.
3. Planner: workflow validation gate (default OFF).
4. Controller: `--source-id` promotion + policy wiring.
5. CLI: promote flags + one-of validation.
6. Doctor: tier metadata.
7. Config comment refresh.
8. Tests.

## Error Handling

| Condition | Behavior |
|-----------|----------|
| Legacy `status = "trusted"` entry loaded | treated as `trusted_provenance`; `trusted` True; selectable; auto-runnable. |
| `promote --source-id` with `source.kind != "workflow"` | `ValueError`. |
| `promote` with neither/both of `--candidate-id` and `--source-id` | `parser.error`. |
| `promote --validated` without `--evidence` | `ValueError`. |
| `require_validation_for_result_roles=true`, provenance workflow, result-bearing role | `workflow_review_required` (`workflow_validation_required`); default `false` → unchanged. |

## Test Plan

Hermetic. Extend/keep the existing workflow-registry tests.

- **Backward compat:** an entry written with `status = "trusted"` loads with
  `trusted is True`, `trust_tier == "provenance"`, and is returned by
  `entries_for(include_candidates=False)` and selected by the selector.
- **Tiers:** `trusted_validated` → `validated is True`, `trust_tier == "validated"`;
  `trusted_provenance` → `validated is False`, `trust_tier == "provenance"`.
- **`promote_from_source`** for `iwc_rnaseq_de` produces a `trusted_provenance` entry
  with `source_id == "iwc_rnaseq_de"`, copied roles, and provenance carrying the
  provider/source_ref/content_sha256/content_pinned.
- **Selector** returns a `registry_trusted` resolution for both tiers; the planner
  auto-runs it; `resolution["trust_tier"]` is populated.
- **Validation gate:** with `require_validation_for_result_roles=true` and a
  provenance workflow whose output roles include `differential_expression`, the
  planner returns `workflow_review_required` (`workflow_validation_required`); with
  the default it auto-runs.
- **Existing workflow/selector/integration tests still pass** (they assert
  `status == "trusted"` round-trips and `registry_trusted` selection — keep those
  green; do not regress
  [test_galaxy_capabilities.py:85-116](../tests/test_galaxy_capabilities.py#L85-L116)).

### Focused command
```bash
python3 -m pytest -q \
  tests/test_galaxy_workflow_registry.py \
  tests/test_galaxy_workflow_selector.py \
  tests/test_galaxy_capabilities.py \
  tests/test_galaxy_integration.py \
  tests/test_galaxy_doctor_diagnostics.py
```
(`tests/test_galaxy_workflow_registry.py` and `tests/test_galaxy_workflow_selector.py`
both exist — extend them rather than creating new files.)

## Acceptance Criteria

- [ ] `python3 -m pytest -q` passes (full suite green).
- [ ] Workflow entries support `trusted_provenance` / `trusted_validated`; legacy
      `status = "trusted"` still loads and behaves as `trusted_provenance`.
- [ ] The selector and planner auto-run both trusted tiers; `trust_tier` flows into
      the workflow resolution and the doctor metadata.
- [ ] `galaxy-workflows promote --source-id iwc_rnaseq_de --workflow-id <id>` writes a
      `trusted_provenance` workflow entry with structured provenance + `source_id`.
- [ ] Default policy permissive; the optional validation gate works when enabled.
- [ ] Tool registry (Slice 1) and tool tests are untouched and still green.
