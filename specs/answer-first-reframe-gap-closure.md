# Answer-First Reframe — Gap Closure (Phases 1–4)

## Summary
The answer-first / novelty-as-opt-in reframe (design:
`specs/answer-first-novelty-as-emergent-design.md`) landed across four stages. Phases 1–2
are green; Phase 3 (routing defaults) and Phase 4 (opt-in novelty mode) are implemented and
correct in their core logic, but left a cluster of gaps — the visible symptom is **5 red
tests** (`python3 -m pytest -q` → `5 failed, 411 passed`, real exit 1). Verified root cause:
**`novelty_assessed` is computed in three independent places with different value sets and
surfaced into different dicts than consumers/tests read.** This spec closes that and the
remaining smaller gaps with one canonical contract, so Phase 3 and Phase 4 land green
together.

Do **not** fix the 5 tests individually by patching each dict/string — that leaves the
three-way divergence in place and it will resurface. Fix the contract once (Gap 1), then
align tests to it.

## Verified baseline (what's correct — do not regress)
- Phase 1: gate split `ANSWER_QUALITY_GATES` (blocking) vs `PUBLICATION_GRADE_GATES` /
  `NOVELTY_ASSESSMENT_GATES` / `CONDITIONAL_OUTPUT_FORMAT_GATES`; `passed = answer_ready and
  not pipeline_execution_blocked`; dual hard-block floor; `preprint_ready` aliased to
  `publication_grade`.
- Phase 2: `_step_compile_final_paper` ships the answer + `_readiness_and_novelty_section`
  unless genuinely hard-blocked.
- Phase 3: `normalize_novelty_opt_in_contract` correctly wired
  ([executor.py:769,781](../bioagent/workflow/executor.py)); opt-in detection +
  negation guards correct; prompts updated; **not over-reaching** (explicit novel requests
  keep novelty).
- Phase 4: `validate_novelty` opt-in (`not_requested` when not required) + honest
  `not_established_publication_grade` + tailored `requirements_to_establish`; advisory
  (never hard-blocks); `novelty_requirements_to_establish_publication_grade` is concrete,
  mode-aware, and honest (curated/seed never satisfies publication-grade).

## Gap 1 (PRIMARY) — unify the novelty-assessment contract

### Problem (verified)
`novelty_assessed` is derived in three places that can diverge:
1. `validate_novelty` ([validators.py:389](../bioagent/research/validators.py)) → 3 values
   (`not_requested`/`supported`/`not_established_publication_grade`).
2. `finish_report` readiness tiers ([validators.py:471-478](../bioagent/research/validators.py))
   → re-derives from gate checks, adds `blocked`, ignores `validate_novelty`'s value, only
   consumes its `requirements_to_establish`.
3. Sequence-run executor readiness ([executor.py:2363](../bioagent/workflow/executor.py))
   → the only emitter of `candidate_within_scope`.

The 5 Phase-3 failures are symptoms: tests read `check["novelty_assessed"]` and
`readiness_tiers["novelty_requirements_to_establish"]` from dicts that don't carry them in
that path, and expect remediation strings the producing path doesn't emit.

### Fix — one canonical helper
Add to `bioagent/research/novelty.py` (next to `novelty_requirements_to_establish_publication_grade`):

```python
NOVELTY_ASSESSED_VALUES = (
    "not_requested", "candidate_within_scope",
    "not_established_publication_grade", "supported", "blocked",
)

def assess_novelty(
    *, novelty_required: bool, answer_ready: bool, pipeline_execution_blocked: bool,
    novelty_blockers: list[str], novelty_mode: object | None, search_space_limited: bool,
) -> dict[str, object]:
    """Single source of truth for novelty_assessed + requirements_to_establish.
    Total over NOVELTY_ASSESSED_VALUES; order matters (first match wins)."""
    if not novelty_required:
        return {
            "novelty_assessed": "candidate_within_scope" if search_space_limited else "not_requested",
            "requirements_to_establish": [],
        }
    if not answer_ready or pipeline_execution_blocked:
        return {"novelty_assessed": "blocked", "requirements_to_establish": []}
    if novelty_blockers:
        return {
            "novelty_assessed": "not_established_publication_grade",
            "requirements_to_establish": novelty_requirements_to_establish_publication_grade(
                novelty_mode, list(novelty_blockers)
            ),
        }
    return {"novelty_assessed": "supported", "requirements_to_establish": []}
```

### Consume it everywhere (single source)
- **`validate_novelty`** ([validators.py:324-389](../bioagent/research/validators.py)): keep its
  blocker/claim computation, but derive its returned `novelty_assessed` **and**
  `requirements_to_establish` by calling `assess_novelty(...)` with its own
  `novelty_required`/`blockers`/`mode` (and `answer_ready=True`,
  `pipeline_execution_blocked=False`, `search_space_limited` from `analysis_summary`). No
  second hand-rolled enum.
- **`finish_report` readiness tiers** ([validators.py:471-483](../bioagent/research/validators.py)):
  replace the inline if/elif enum + the separate `novelty_requirements_to_establish`
  assembly with one `assess_novelty(...)` call (passing `novelty_failed_checks` as
  `novelty_blockers`, the real `search_space_limited` from `analysis_summary`/evidence
  state, and the mode). Put both `novelty_assessed` and `novelty_requirements_to_establish`
  in `readiness_tiers` from that one result.
- **Sequence-run executor readiness** ([executor.py:2355-2363](../bioagent/workflow/executor.py)):
  replace the `"candidate_within_scope" if search_space_limited else "not_requested"`
  inline with the same `assess_novelty(...)` call so sequence and paper paths share the enum.

### Surface identically in every consumer dict
After Gap 1, `novelty_assessed` (full 5-value enum) and `novelty_requirements_to_establish`
must appear in **all** of these with the same values:
- `validate_novelty` return dict (`check`),
- `readiness_tiers`,
- `submission_readiness.json` ([validators.py:~587-613](../bioagent/research/validators.py)),
- `execution_summary.json` ([executor.py:~2629-2634](../bioagent/workflow/executor.py)) —
  add `novelty_requirements_to_establish` here too (currently only in submission readiness),
- the rendered report sections (`_readiness_and_novelty_section`,
  `reporting._readiness_markdown`), including the remediation lines (see Gap 5 for exact
  strings the tests require).

## Gap 2 — `candidate_within_scope` for research-paper runs
Today only sequence runs emit `candidate_within_scope`; a paper run with
`search_space_limited` returns `not_requested`. Fixed automatically by Gap 1 **iff** the
paper readiness layer passes the real `search_space_limited` into `assess_novelty`. Ensure
`finish_report` receives/derives `search_space_limited` (from evidence state /
`analysis_summary`) and threads it in, so a scope-limited paper run with novelty not
requested reports `candidate_within_scope`.

## Gap 3 — remove the dead second source of truth
`validate_novelty.novelty_assessed` is currently re-derived and ignored by the readiness
layer. After Gap 1 both call `assess_novelty`, so they agree by construction. Confirm there
is no remaining hand-rolled `novelty_assessed` enum anywhere except `assess_novelty`
(`grep -rn 'novelty_assessed *=' bioagent/` should show only assignments that copy the
helper's output).

## Gap 4 — surface `pipeline_execution_blocked`
`readiness_tiers` computes `pipeline_execution_blocked` but `execution_summary.json` does
not emit it (it's only inferable from `blocking_issues`). Add
`summary["pipeline_execution_blocked"] = bool(readiness_tiers.get("pipeline_execution_blocked"))`
in the execution-summary writer ([executor.py:~2631-2634](../bioagent/workflow/executor.py))
so the dual hard-block floor is directly visible/testable (recommended in the Phase-1
review, never done).

## Gap 5 — align the 5 red tests to the canonical contract
After Gaps 1–4, reconcile these to read the canonical fields/strings (do **not** weaken
intent):
- `tests/test_research_validation.py::test_novel_preprint_intent_contract_keeps_novelty_blocker`
  and `::test_sequence_novelty_blocks_without_completed_similarity_evidence` — read
  `novelty_assessed` from the dict that now canonically carries it; assert
  `not_established_publication_grade` and non-empty `requirements_to_establish`.
- `tests/test_research_validation.py::test_finish_report_treats_publication_failures_as_advisory_tiers`
  — `readiness_tiers["novelty_requirements_to_establish"]` now present.
- `tests/test_report_provenance.py::test_report_surfaces_readiness_tiers_and_candidate_novelty_annotation`
  — the report must contain the sequence remediation line
  `"Complete a publication-grade sequence similarity search"` when novelty is requested-and-unmet;
  for the not-requested scope-limited case it shows the candidate-novelty annotation. Make the
  report render `requirements_to_establish` verbatim so this is data-driven, not a hardcoded
  string.
- `tests/test_research_workflow_executor.py::test_readiness_section_renders_publication_and_scoped_novelty_labels`
  — the section must contain the `"To establish publication-grade novelty:"` heading
  followed by the `requirements_to_establish` lines.

Decision to pin: the report/section render the **`requirements_to_establish` list** under a
fixed heading (`"To establish publication-grade novelty:"`) so the remediation strings come
from `assess_novelty`, not duplicated literals. Align both test expectations and the two
renderers to that.

## Gap 6 — doc hygiene (cross-cutting, non-code)
`specs/evidence-facet-gate-fix.md` "Expected outcomes" is factually wrong (claims the
orphan-crop run still blocks via `placeholder_dominated_evidence`; the real archive has 29
resolved sources, `placeholder_dominated: false`, and now passes). Correct that prose to
match the implemented behavior. No code change.

## Forward-looking note (not a current gap — track so it isn't lost)
When the DIAMOND/SwissProt backend lands (`docs/superpowers/specs/2026-06-15-diamond-...`),
`_search_space_limited` ([executor.py:2302-2311](../bioagent/workflow/executor.py)) must stop
keying on `backend == "local_blast"` and instead classify by *(local vs remote-completed) ×
publication_ready*, or a completed `diamond_local`/SwissProt search will silently read as
un-scoped. Out of scope here; flagged in the DIAMOND review.

## Implementation order
1. Gap 1 helper `assess_novelty` in `novelty.py`. (foundation)
2. Rewire `validate_novelty`, `finish_report` readiness tiers, and sequence executor
   readiness to call it (Gaps 1–3). Thread `search_space_limited` into the paper path
   (Gap 2).
3. Surface `novelty_assessed` + `novelty_requirements_to_establish` consistently in
   `submission_readiness`, `execution_summary` (+ `pipeline_execution_blocked`, Gap 4), and
   both report renderers; render `requirements_to_establish` under the fixed heading.
4. Align the 5 tests (Gap 5).
5. Correct `evidence-facet-gate-fix.md` prose (Gap 6).

## Acceptance criteria
- [ ] Exactly one `novelty_assessed` computation (`assess_novelty`); all other sites copy its
      output. `grep` confirms no other hand-rolled enum.
- [ ] `novelty_assessed` ∈ the 5-value enum, identical across `validate_novelty` output,
      `readiness_tiers`, `submission_readiness.json`, `execution_summary.json`, and the report.
- [ ] A scope-limited **paper** run with novelty not requested reports
      `candidate_within_scope` (Gap 2).
- [ ] A novelty-requested-but-unmet run reports `not_established_publication_grade` with a
      non-empty `requirements_to_establish`, rendered in the report under
      `"To establish publication-grade novelty:"`; the run still **ships its answer** (not a
      hard block).
- [ ] `execution_summary.json` includes `pipeline_execution_blocked` and
      `novelty_requirements_to_establish`.
- [ ] The 5 named tests pass by reading the canonical contract (intent preserved, not weakened).
- [ ] `python3 -m pytest -q` is green with a **real exit code** (run without a `| tail` pipe;
      check `PYTEST_EXIT`).
- [ ] No regression to Phase 1/2 behavior (gate split, dual hard-block floor, answer-first
      composition) or to Phase 3 routing (opt-in not over-reaching).

## Out of scope
- DIAMOND/SwissProt, async RID, MMseqs2 (separate specs).
- Any change to the answer-quality gate set or the routing/opt-in logic (both correct).
- The DIAMOND `_search_space_limited` generalization (tracked above; lands with DIAMOND).
