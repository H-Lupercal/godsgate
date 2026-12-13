# Evidence Facet Gate Fix (stop vetoing on unavoidable placeholders)

## Summary

The evidence-quality gate false-blocks runs that have ample good evidence. In
`validate_evidence_quality`
([bioagent/research/validators.py:139-229](../bioagent/research/validators.py)),
`missing_facet_sources` is the list of **every** source carrying the per-source
`source_topic_facets_missing` flag — which is legitimately set on search-wrapper
placeholders (the NCBI Gene / Ensembl / UniProt database connectors always emit
one for a natural-language topic), preprint placeholders, and off-topic
Crossref/OpenAlex hits ([source_relevance.py:160](../bioagent/research/source_relevance.py)).
Line 187 then appends the global blocker `source_topic_facets_missing` whenever
`missing_facet_sources` is non-empty, and line 200 sets
`passed = not readiness_blockers`. Net effect: the mere *presence* of any
irrelevant/placeholder source vetoes the entire run — even when there are far
more than enough on-topic resolved sources covering all required evidence roles.

Observed live on 2026-06-13: a PCSK9/LDL literature run had **10 relevant
resolved sources** (minimum is 3) covering **all 3 evidence roles** (minimum 2),
yet `evidence_quality.passed=false` blocking on `source_topic_facets_missing`,
because 21 of 31 collected sources were placeholders/off-topic/search-wrappers.

This change makes the gate judge readiness on the **resolved + role-covered**
subset rather than on the absence of irrelevant sources. The presence of
unavoidable placeholder/search-wrapper/off-topic sources no longer blocks; what
blocks is genuine inadequacy, already modeled by the *other* conditions in the
same function: too few relevant resolved sources (`minimum_relevant_resolved_sources`),
insufficient evidence-role coverage (`evidence_role_coverage_missing`), and
genuinely placeholder-dominated evidence (`placeholder_dominated_evidence`). The
per-source `source_topic_facets_missing` data is retained in the output for
transparency; it just stops acting as a hard veto.

This spec is the required companion to `specs/deterministic-intent-gates.md`.
That spec makes `resolved_evidence_present` reliably required for evidence-based
papers; without this fix, that gate would false-block nearly every live run.

## Constraints & Assumptions

- **Localized change.** Only the blocker-assembly logic inside
  `validate_evidence_quality` changes. Do not modify how per-source flags are
  assigned in `source_relevance.py` / `evidence_contract.py`; do not change the
  source partitioning (`partition_sources_by_quality`).
- **Role coverage is the facet-adequacy signal.** `covered_evidence_roles`
  (computed at lines 152-159 from each source's
  `metadata["covered_evidence_roles"]`) is populated only by genuinely relevant
  resolved sources; placeholders and off-topic sources contribute none (verified
  in run diagnostics). So the existing
  `len(covered_roles) < minimum_covered_roles → evidence_role_coverage_missing`
  check (lines 185-186) is the correct, sufficient facet gate.
- **Keep the honest guards.** `minimum_relevant_resolved_sources` (line 182),
  `evidence_role_coverage_missing` (185-186), `ambiguous_acronym_sources`
  (189-190), `query_too_broad_for_readiness` (191-192), and
  `placeholder_dominated_evidence` (197-199) all stay exactly as they are. This
  change must not make a genuinely thin run pass.
- **`source_topic_facets_missing` remains in the result dict** (line 220) as a
  diagnostic list, unchanged.
- **`bulk_rnaseq_pipeline` short-circuit unchanged.**
- **No new dependencies.** Pure-Python change.

Expected outcomes after this change (verified against archived runs):
- PCSK9 run (10 resolved, roles covered, 9 placeholders < 10 resolved) →
  `passed=true` (placeholder count does not exceed resolved → not dominated).
- Orphan-crop run with the current working tree expectations (29 relevant
  resolved sources, 22 placeholders, `placeholder_dominated: false`) → should
  not fail via `placeholder_dominated_evidence` or the old facet veto. The
  off-topic/source-mix ratio remains diagnostic only; it is not currently a hard
  readiness gate.

## Affected Files

Modify:
- `bioagent/research/validators.py` — change the `source_topic_facets_missing`
  blocker condition in `validate_evidence_quality`.
- `tests/test_research_validation.py` — add/adjust tests for the new behavior.

Create / Delete:
- (none)

## Public Interfaces

No signature changes. `validate_evidence_quality(sources, *, analysis_summary,
evidence_contract)` keeps its signature and return-dict keys. Only the contents
of the returned `readiness_blockers` / `passed` / `result_mode` change for inputs
that previously tripped the facet veto.

### Exact code change

In `validate_evidence_quality`, the current block (lines ~184-188):

```python
if evidence_contract is not None and not bulk_rnaseq_pipeline:
    if len(covered_roles) < evidence_contract.minimum_covered_roles:
        readiness_blockers.append("evidence_role_coverage_missing")
    if missing_facet_sources or (sources and not covered_roles):
        readiness_blockers.append("source_topic_facets_missing")
    if ambiguous_sources:
        readiness_blockers.append("ambiguous_acronym_sources")
    ...
```

becomes:

```python
if evidence_contract is not None and not bulk_rnaseq_pipeline:
    if len(covered_roles) < evidence_contract.minimum_covered_roles:
        readiness_blockers.append("evidence_role_coverage_missing")
    # Facet adequacy is governed by evidence-role coverage above. Individual
    # placeholder / search-wrapper / off-topic sources carrying a per-source
    # source_topic_facets_missing flag are expected and must NOT veto the run;
    # only a total coverage miss (sources present but zero roles covered) blocks.
    if sources and not covered_roles:
        readiness_blockers.append("source_topic_facets_missing")
    if ambiguous_sources:
        readiness_blockers.append("ambiguous_acronym_sources")
    ...
```

The single change is removing `missing_facet_sources or` from the condition.
`missing_facet_sources` is still computed (lines 166-170) and still returned in
the result dict (line 220) as diagnostics. Everything else in the function is
untouched.

## Implementation Plan

1. Edit the one condition in `validate_evidence_quality` as shown above.
2. Add/adjust tests in `tests/test_research_validation.py` (see Test Plan).
3. Run the full suite; reconcile any existing test that asserted the old veto
   (search `source_topic_facets_missing` across `tests/`).
4. Explicitly reconcile
   `tests/test_research_workflow_executor.py::ResearchWorkflowExecutorTests::test_research_paper_workflow_generates_core_artifacts_without_pipeline`:
   this test's durable purpose is to prove a forced pipeline without executable
   inputs remains Preprint-blocked on pipeline grounds. Do not unconditionally
   assert the old evidence-veto outcome. Instead, assert that
   `resolved_evidence_present` appears in `submission_readiness["blocking_checks"]`
   exactly when `evidence_quality["passed"]` is false; if evidence still fails in
   the offline fixture, require at least one honest blocker besides
   `source_topic_facets_missing` (for example minimum resolved evidence, role
   coverage, or placeholder dominance). Keep the pipeline assertions for
   `pipeline_blocked_missing_prerequisites`, `submission_ready is False`, and the
   blocked manuscript title.

Single-step core change; no parallelism needed.

## Error Handling

| Case | Behavior after change |
| --- | --- |
| Enough resolved sources, roles covered, some placeholder/off-topic/search-wrapper sources present | `passed=true`; `source_topic_facets_missing` NOT in `readiness_blockers`; still listed in the diagnostic `source_topic_facets_missing` field. |
| Sources present but `covered_roles` empty | `source_topic_facets_missing` appended (total coverage miss) → blocks. |
| `covered_roles < minimum_covered_roles` | `evidence_role_coverage_missing` appended → blocks (unchanged). |
| Placeholders > resolved and ≥ 3 | `placeholder_dominated_evidence` appended → blocks (unchanged). |
| Fewer than `minimum_relevant_resolved_sources` resolved | `minimum_relevant_resolved_sources` appended → blocks (unchanged). |
| `bulk_rnaseq_pipeline` | short-circuit `passed` path unchanged. |

## Test Plan

`tests/test_research_validation.py` (extend; pure unit tests, build
`SourceRecord`s with crafted `metadata`):

- **Placeholders no longer veto:** construct a source set with ≥3 resolved
  sources whose `metadata["covered_evidence_roles"]` cover the contract's roles,
  PLUS several sources flagged with
  `metadata["readiness_blockers"]=["source_topic_facets_missing"]` (and
  resolution_status placeholder / off_topic), with resolved count > placeholder
  count. Assert `validate_evidence_quality(...)["passed"] is True` and
  `"source_topic_facets_missing" not in result["readiness_blockers"]`, while
  `result["source_topic_facets_missing"]` (diagnostic list) is non-empty.
- **Placeholder dominance still blocks:** resolved=3, placeholders=5 → assert
  `passed is False` and `"placeholder_dominated_evidence" in readiness_blockers`.
- **Total coverage miss still blocks:** sources present but none carry
  `covered_evidence_roles` → assert `"source_topic_facets_missing" in
  readiness_blockers` and `passed is False`.
- **Role-coverage shortfall still blocks:** `covered_roles` below
  `minimum_covered_roles` → `"evidence_role_coverage_missing"` present.
- **Too few resolved still blocks:** resolved < `minimum_relevant_resolved_sources`
  → `"minimum_relevant_resolved_sources"` present.
- Reconcile any pre-existing test that expected `source_topic_facets_missing` to
  block in the presence of placeholder sources.
- In `tests/test_research_workflow_executor.py`, update the forced-pipeline
  artifact test so it no longer assumes the evidence gate must fail solely
  because of facet diagnostics. The assertion should be relational:
  `resolved_evidence_present` blocks only when `evidence_quality["passed"]` is
  false, and an evidence failure must include an honest non-facet blocker. The
  pipeline-block assertions remain unchanged.

End-to-end (manual, documented in PR, not a unit test): re-run a focused
single-gene literature question (e.g. PCSK9/LDL) with Hermes up; confirm
`quality_checks/evidence_quality.json` `passed=true` and the run is not
`# Preprint Readiness Blocked` on the evidence gate.

Full suite: `python3 -m pytest -q` green.

## Acceptance Criteria

- [ ] In `validate_evidence_quality`, `source_topic_facets_missing` is appended to
      `readiness_blockers` only when `sources and not covered_roles`; the
      `missing_facet_sources` presence no longer contributes to the blocker.
- [ ] A source set with ≥`minimum_relevant_resolved_sources` resolved sources
      covering ≥`minimum_covered_roles` roles passes even when placeholder /
      search-wrapper / off-topic sources are also present.
- [ ] `placeholder_dominated_evidence`, `evidence_role_coverage_missing`,
      `minimum_relevant_resolved_sources`, `ambiguous_acronym_sources`, and
      `query_too_broad_for_readiness` all still block exactly as before.
- [ ] The returned dict still includes the diagnostic `source_topic_facets_missing`
      list (now informational only).
- [ ] `python3 -m pytest -q` passes; any test asserting the old veto is updated.
- [ ] Manual: a focused single-gene literature run with adequate evidence reports
      `evidence_quality.passed=true` and is not blocked on the evidence gate.

## Out of Scope / Follow-up

- `claims_supported` is a separate gate (`validate_claims`) and may still block if
  drafted claims lack supporting citations; that is a manuscript-drafting concern,
  not the facet veto, and is not addressed here. With (A)+(B) producing robust
  resolved evidence it should improve, but no change is made to it in this spec.
- Tuning `minimum_resolved_sources` / `minimum_covered_roles` defaults in the
  evidence contract (left as-is).
- Whether `resolved_off_topic` sources should count toward placeholder dominance
  (left as-is: they do not).
