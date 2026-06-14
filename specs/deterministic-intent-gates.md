# Deterministic Manuscript Intent Gates

## Summary

Submission readiness is currently non-deterministic for identical inputs. The
manuscript intent contract's `required_gates` list — which decides exactly which
validation checks block publication — is taken **verbatim from Hermes's LLM
output**. `ManuscriptIntentContract.from_payload`
([bioagent/research/intent_contract.py:84-90](../bioagent/research/intent_contract.py))
uses `payload["required_gates"]` as-is whenever the model returns a non-empty
list, and the Hermes prompts explicitly instruct the model to emit
`required_gates`. Because the model (local Ollama/Qwen) returns a *different* gate
list across runs of the same prompt, the same question — same `paper_type`,
same `novelty_required` — sometimes includes `resolved_evidence_present` and
sometimes omits it. Observed live on 2026-06-13: two `literature_review`
(`novelty_required=false`) runs of the same APOE question produced
`required_gates` with and without `resolved_evidence_present`; the run that
omitted it was marked `submission_ready=true` **despite** placeholder-dominated
evidence (a false pass), while the run that included it blocked.

This change makes the gate set a **deterministic function of `paper_type` +
`novelty_required`, computed in code**, and stops trusting the LLM to choose
gates. Hermes still classifies the *semantics* (`paper_type`, `novelty_status`,
`novelty_required`, `should_execute_pipeline`, `classification_queries`,
`rationale`); Godsgate derives `required_gates` from a fixed mapping. Any
`required_gates` value present in the Hermes payload is ignored for enforcement
(retained only in `raw_contract` for provenance). This removes the
correctness hole (placeholder-dominated papers passing because the evidence gate
was randomly dropped) and the run-to-run flakiness.

This spec is a deliberate behavior change to the design described in
`docs/fallback-audit.md` ("Required gates come from the Hermes intent
contract"). It must ship together with `specs/evidence-facet-gate-fix.md`:
making `resolved_evidence_present` reliably required for evidence-based papers
only produces complete papers if the evidence gate also stops false-blocking on
unavoidable placeholder sources.

## Constraints & Assumptions

- **Gates are derived from `paper_type` + `novelty_required` only.** The
  derivation is pure and total over `ALLOWED_PAPER_TYPES`. Same classification ⇒
  identical `required_gates`, always.
- **Hermes no longer selects gates.** The model's `required_gates` (if any) is
  ignored for enforcement and preserved under `raw_contract["required_gates"]`.
- **`intent_classification_complete` is always present** in every derived gate
  set (it is the meta-gate that blocks when Hermes is unavailable/invalid).
- **Novelty handling unchanged in spirit:** `novelty_supported` is included iff
  `novelty_required` is true; the existing `_normalize_required_gates` already
  enforces this and is reused.
- **`docx_pdf_converter_available` stays out of the static map.** It remains a
  conditional gate applied elsewhere (the `converter_required` path in
  `validators.py`); this spec does not touch that mechanism.
- **Unavailable / invalid contracts unchanged.** `ManuscriptIntentContract.unavailable()`
  and `.invalid()` keep `required_gates=["intent_classification_complete"]`.
- **Explicit user-supplied contracts also get derived gates.** The
  `classification_status="explicit"` path (runtime option `intent_contract`) is
  treated identically: the user controls gates by choosing `paper_type`, not by
  hand-listing gates. (A power-user override is explicitly out of scope — see
  "Out of Scope".)
- **No new dependencies.** Pure-Python change.

OPEN DECISION (confirm or adjust before implementation): the exact gate set per
`paper_type` in `REQUIRED_GATES_BY_PAPER_TYPE` below. The proposed table is
principled (every evidence-based paper must show resolved evidence; plans are
lighter; original/novel/analysis papers also check results consistency), but the
per-type membership is a product call. If you want different members, edit the
table — everything else in this spec is independent of the specific rows.

## Affected Files

Modify:
- `bioagent/research/intent_contract.py` — add `REQUIRED_GATES_BY_PAPER_TYPE` and
  a `gates_for_paper_type(paper_type, novelty_required)` helper; change
  `from_payload` to derive gates from `paper_type` + `novelty_required` instead of
  reading `payload["required_gates"]`.
- `prompts/hermes_system_prompt.txt` — remove `required_gates` from the list of
  fields the model must emit; note Godsgate derives gates.
- `bioagent/agent/prompt.py` — same: drop `required_gates` from the
  `manuscript_intent_classification` output instruction.
- `bioagent/agent/hermes_bridge.py` — same: drop `required_gates` from the JSON
  schema string the bridge requests.
- `tests/test_intent_contract.py` — rewrite the gate assertions to expect the
  deterministic derivation; add coverage for every `paper_type`.
- `docs/fallback-audit.md` — update the "Manuscript validation gates" row to say
  gates are code-derived from `paper_type`; Hermes classifies semantics only.

Create:
- (none)

Delete:
- (none)

## Public Interfaces

### `bioagent/research/intent_contract.py`

```python
# Deterministic, code-owned gate sets. intent_classification_complete is always
# included. novelty_supported is added by _normalize_required_gates when
# novelty_required is true.
_BASE_EVIDENCE_GATES: list[str] = [
    "intent_classification_complete",
    "resolved_evidence_present",
    "claims_supported",
    "citations_valid",
    "methods_complete",
    "limitations_present",
    "reproducibility_complete",
    "style_within_range",
]

REQUIRED_GATES_BY_PAPER_TYPE: dict[str, list[str]] = {
    "original_research":        _BASE_EVIDENCE_GATES + ["results_consistent"],
    "novel_synthesis_preprint": _BASE_EVIDENCE_GATES + ["results_consistent"],
    "analysis_report":          _BASE_EVIDENCE_GATES + ["results_consistent"],
    "literature_review":        list(_BASE_EVIDENCE_GATES),
    "evidence_report":          list(_BASE_EVIDENCE_GATES),
    "database_review":          list(_BASE_EVIDENCE_GATES),
    "feasibility_or_review_plan": [
        "intent_classification_complete",
        "claims_supported",
        "citations_valid",
        "limitations_present",
        "style_within_range",
    ],
}

def gates_for_paper_type(paper_type: str, *, novelty_required: bool) -> list[str]:
    """Return the canonical required-gate list for a paper type. Falls back to
    _BASE_EVIDENCE_GATES for any unexpected (but ALLOWED) paper_type. Applies
    novelty normalization (adds/removes novelty_supported)."""
```

`from_payload` changes (keep all existing validation of `paper_type`,
`novelty_status`, the booleans, `classification_queries`, `rationale`,
`confidence`, `blocking_issues`):
- Remove the lines that read and validate `payload["required_gates"]`
  (current lines 84-89).
- Replace with:
  `required_gates = gates_for_paper_type(paper_type, novelty_required=novelty_required)`.
- `gates_for_paper_type` internally calls the existing
  `_normalize_required_gates(gates, novelty_required=novelty_required)` so the
  novelty rule is centralized.
- `raw_contract=dict(payload)` is unchanged, so any model-supplied
  `required_gates` remains visible there for debugging.
- `ALLOWED_REQUIRED_GATES` stays (used by `gates_for_paper_type` results, which
  are all members by construction; an assertion/test guards this).

`from_dict` (deserialization of a previously-written contract) is unchanged — it
must still echo the stored `required_gates` so historical runs round-trip.

### Prompts (behavioral text only)

- `prompts/hermes_system_prompt.txt`: in the `manuscript_intent_classification`
  output description, delete the `required_gates` bullet (current line 33) and
  add: "Do not emit required_gates; Godsgate derives validation gates from
  paper_type."
- `bioagent/agent/prompt.py` line ~36: change the instruction to list
  `paper_type, novelty_status, novelty_required, should_execute_pipeline,
  classification_queries, and rationale` (drop `required_gates`).
- `bioagent/agent/hermes_bridge.py` line ~37: remove the
  `"required_gates": array using ALLOWED_REQUIRED_GATES,` fragment from the
  schema string.

## Implementation Plan

1. Add `_BASE_EVIDENCE_GATES`, `REQUIRED_GATES_BY_PAPER_TYPE`, and
   `gates_for_paper_type` to `intent_contract.py`.
2. Rewrite `from_payload` to derive gates via `gates_for_paper_type`; stop
   reading `payload["required_gates"]`.
3. Update the three prompt sources to stop requesting `required_gates`.
4. Rewrite `tests/test_intent_contract.py` gate assertions (see Test Plan).
5. Update the `docs/fallback-audit.md` gates row.

Steps 1–2 are the core; 3 and 5 are independent doc/prompt edits; 4 depends on 1–2.

## Error Handling

| Case | Behavior |
| --- | --- |
| Hermes payload includes a `required_gates` list | Ignored for enforcement; preserved in `raw_contract`. Derived gates used. |
| Hermes payload omits `required_gates` | No effect — gates are derived regardless. |
| `paper_type` valid but not a key in the map | `gates_for_paper_type` returns `_BASE_EVIDENCE_GATES` (+ novelty normalization). (All current `ALLOWED_PAPER_TYPES` have explicit rows; this is a safety net.) |
| `paper_type` invalid | Existing `from_payload` validation raises `IntentContractError` → `.invalid(...)` contract (unchanged). |
| `novelty_required=true` | `novelty_supported` appended by `_normalize_required_gates`. |
| `novelty_required=false` but map row somehow contains `novelty_supported` | `_normalize_required_gates` strips it (unchanged behavior). |
| Hermes unavailable / invalid payload | `.unavailable()` / `.invalid()` → `["intent_classification_complete"]` (unchanged). |

## Test Plan

`tests/test_intent_contract.py` (rewrite/extend; mock-only, no network):
- **Derivation ignores model gates:** `from_payload` with
  `paper_type="literature_review"`, `novelty_required=false`, and a deliberately
  wrong `required_gates=["style_within_range"]` returns exactly
  `REQUIRED_GATES_BY_PAPER_TYPE["literature_review"]` (with novelty normalization)
  — i.e., includes `resolved_evidence_present`. This replaces the current
  assertion at lines 16/26 that echoed the payload list.
- **Determinism:** two `from_payload` calls with the same `paper_type` /
  `novelty_required` but different payload `required_gates` produce equal
  `required_gates`.
- **Every paper type:** parametrized test asserting `from_payload` for each of
  the 7 `ALLOWED_PAPER_TYPES` returns the mapped list; assert every returned gate
  is in `ALLOWED_REQUIRED_GATES`; assert `intent_classification_complete` is
  present in all; assert `resolved_evidence_present` present for all evidence
  types and absent for `feasibility_or_review_plan`.
- **Novelty:** `novel_synthesis_preprint` with `novelty_required=true` includes
  `novelty_supported` and `results_consistent`; with `novelty_required=false`
  excludes `novelty_supported`.
- **Unavailable/invalid:** unchanged assertions (lines 47/61) still pass.
- **Provenance:** when payload carries `required_gates`, it survives in
  `contract.raw_contract["required_gates"]`.

Full suite: `python3 -m pytest -q` green. Expect to update any other test that
asserted Hermes-driven gate lists (search `required_gates` across `tests/`).

## Acceptance Criteria

- [ ] `from_payload` output `required_gates` depends only on `paper_type` +
      `novelty_required`; identical classifications yield identical gate lists
      regardless of the model's `required_gates`.
- [ ] `literature_review` / `evidence_report` / `database_review` always include
      `resolved_evidence_present`; `feasibility_or_review_plan` never does.
- [ ] `intent_classification_complete` present in every derived gate set.
- [ ] `novelty_supported` present iff `novelty_required` is true.
- [ ] Every derived gate is a member of `ALLOWED_REQUIRED_GATES`.
- [ ] Hermes prompt sources no longer request `required_gates`; a model that
      still returns one does not change enforcement (verified by test).
- [ ] `raw_contract` still contains any model-supplied `required_gates`.
- [ ] `.unavailable()` / `.invalid()` unchanged.
- [ ] `docs/fallback-audit.md` gates row updated to describe code-derived gates.
- [ ] `python3 -m pytest -q` passes.
- [ ] Manual: running the same `literature_review` question twice yields the same
      `analysis/intent_contract.json` `required_gates` both times.

## Out of Scope / Follow-up

- A power-user explicit override (e.g. payload `override_required_gates: true`
  honoring a hand-listed gate set). If wanted later, add it only to the
  `classification_status="explicit"` path, never to Hermes output.
- Changing the *contents* of individual gate checks (this spec only changes which
  gates are selected).
- The evidence-gate false-block fix — see `specs/evidence-facet-gate-fix.md`
  (required companion).
