# Answer-First Godsgate: Novelty as an Emergent, Opt-In Annotation (design)

## Status
Design document (architecture reorientation). It defines the model and decomposes it into
implementation phases; each phase below is meant to become its own blind-executable spec.
This is an **evolution of existing gates/fields**, not a rewrite.

## The reframe

Godsgate today is organized around *manufacturing a publication/novelty claim*: a run is
"successful" only if it clears a hard AND of publication-grade gates, and otherwise the
whole deliverable is replaced with a block. Novelty is a **negative existential claim**
("nothing like this exists"), which demands exhaustive search of known sequence/literature
space — and that single commitment is the root of most failures observed this cycle: remote
`nr` as a blocking dependency, seed/curated-DB under-downgrade tension, placeholder-dominated
literature blocks, and "completed but blocked" runs.

New objective: **answer the question, ship a graded answer, and treat novelty as an
emergent, opt-in, conservatively-labeled annotation — never the pipeline's objective.**

This does not weaken honesty; it **relocates** the honesty gate. Today the novelty/preprint
gate blocks the *deliverable*. In the new model it gates only the *novelty/publication
assertion*; the answer ships with scoped confidence, and "is it novel / publication-grade?"
ships as a label that is allowed to say "not assessed at publication grade with available
resources."

## Current model (grounded)

- Intent classification produces `paper_type` (7 types), `novelty_required`, and a
  deterministic `required_gates` via `gates_for_paper_type`
  ([intent_contract.py:50-76](../bioagent/research/intent_contract.py)).
- `_BASE_EVIDENCE_GATES` = `intent_classification_complete`, `resolved_evidence_present`,
  `claims_supported`, `citations_valid`, `methods_complete`, `limitations_present`,
  `reproducibility_complete`, `style_within_range`; evidence/original types add
  `results_consistent`; `novelty_required` adds `novelty_supported`.
- The deliverable gate is a hard AND: `passed = all(item["passed"] for blocking_checks)`
  over the required gates ([validators.py:440-442](../bioagent/research/validators.py)); when
  `not report.passed`, the executor **replaces the manuscript** with title
  `"Preprint Readiness Blocked"` + `_blocked_readiness_sections`
  ([executor.py:1760-1762](../bioagent/workflow/executor.py)).
- `resolved_evidence_present` is publication-grade-evidence gated; for sequence runs
  `publication_grade_search_completed` only accepts a **completed remote** BLAST
  ([novelty.py:59-84](../bioagent/research/novelty.py)). So "answer the question well" and
  "prove publication-grade novelty/breadth" are fused into one pass/fail, and the expensive
  half (breadth/novelty) drags the whole deliverable down.

## New model

### 1. Two gate classes

Split the existing `ALLOWED_REQUIRED_GATES` into two roles (no new gate names needed):

| Class | Gates | Effect |
| --- | --- | --- |
| **Answer-quality (blocking)** | `intent_classification_complete`, `claims_supported`, `citations_valid`, `limitations_present`, `style_within_range` | Hard-block the answer. These are anti-hallucination / well-formedness: every claim cited, intent understood, limitations stated. An answer that fails these must not ship. |
| **Publication/novelty (advisory → label)** | `resolved_evidence_present`, `methods_complete`, `reproducibility_complete`, `results_consistent`, `novelty_supported` | Do **not** block the deliverable. They compute readiness *tiers* reported as labels on the answer. |

Note the answer-quality set is exactly today's `feasibility_or_review_plan` gate set — the
lightest paper type is already "answer-only," so this is formalizing an existing shape, not
inventing one.

### 2. Readiness tiers replace the binary

Replace the single `preprint_ready` boolean with a tier ladder, each independently computed
and reported (never collapsing the answer):

- `answer_ready` — passes all answer-quality gates. **This gates whether the deliverable
  ships.** If false, the run is honestly blocked (you cannot ship an uncited/hallucinated
  answer); this is the only hard block.
- `publication_grade` — `answer_ready` **and** all publication gates relevant to the run
  (`resolved_evidence_present`, `methods_complete`, `reproducibility_complete`,
  `results_consistent` where applicable). A label, not a gate.
- `novelty_assessed` — only meaningful when `novelty_required`; reflects `novelty_supported`.
  When novelty cannot be established (offline / scoped DBs / no completed broad search), this
  is `not_established_publication_grade` with a concrete "what would establish it" note —
  **never an opaque block.**

`pipeline_run_status`, `search_space_limited`, and `database_scope` (already implemented)
feed the `publication_grade`/`novelty_assessed` tiers directly: a `search_space_limited` or
`curated_panel`/seed scope means `publication_grade = false` and `novelty_assessed =
not_established`, *without* lowering `answer_ready` or the entity-identity confidence.

### 3. Novelty becomes opt-in and emergent

- **Opt-in:** `novelty_required` defaults **false**. It is true only when the user explicitly
  requests a novelty/original claim (`paper_type ∈ {original_research, novel_synthesis_preprint}`
  or an explicit ask). Default routing biases toward answer/synthesis types
  (`evidence_report`, `analysis_report`, `literature_review`).
- **Emergent:** even when not requested, the run *may* surface a **candidate-novelty signal**
  as a byproduct of answering — e.g., "no prior match within the searched scope
  (SwissProt + curated panel)" or "claim unsupported by retrieved literature." This is a
  scoped annotation ("candidate novelty, bounded by scope X; not a publication-grade novelty
  claim"), explicitly distinct from an asserted novelty result.

### 4. Report structure: answer-first

Replace the "block-or-manuscript" fork with answer-first composition:

1. **Answer** — the graded answer to the question (identity/function/mechanism/synthesis),
   always present when `answer_ready`, with its own confidence.
2. **Evidence & scope** — what was searched, `database_scope`, `pipeline_run_status`,
   `search_space_limited`, the provenance split (`function_inference.source`,
   `report_synthesis.source`, `homology_backend`) — all already implemented.
3. **Readiness & novelty** — the tier labels: `answer_ready` (always true if shipped),
   `publication_grade` (+ what's missing), and `novelty` (`not_requested` /
   `candidate_within_scope` / `not_established_publication_grade` / `supported`), each with a
   one-line "to strengthen this, do X."

`"Preprint Readiness Blocked"` stops being a whole-document replacement; it becomes the
`publication_grade: false` label inside the **Readiness & novelty** section of a shipped
answer. A true hard block (`answer_ready: false`) keeps a clear blocked document, because an
uncited/hallucinated answer genuinely must not ship.

## Changes by layer (reusing existing machinery)

- **Intent routing/defaults** — `bioagent/research/intent_contract.py`,
  `bioagent/research/execution.py`:
  - `novelty_required` defaults false; classification biases toward answer/synthesis paper
    types unless an original/novel claim is explicitly requested.
  - `gates_for_paper_type` stays, but its output is consumed as two sets (below).
- **Gate semantics** — `bioagent/research/validators.py`:
  - Partition `required_gates` into `answer_gates` (blocking) and `publication_gates`
    (advisory) via a fixed classification of the gate names.
  - `report.passed` / `answer_ready` = AND over `answer_gates` only. Compute
    `publication_grade` and `novelty_assessed` as separate booleans/enums over the
    publication/novelty gates; **do not** fold them into `passed`.
  - Keep `claims_supported`/`citations_valid` strict — the anti-hallucination floor is
    non-negotiable.
- **Executor/reporting** — `bioagent/workflow/executor.py`,
  `bioagent/pipeline/reporting.py`:
  - When `answer_ready` but not `publication_grade`/`novelty_assessed`, ship the answer with
    the Readiness & novelty labels instead of replacing it with the blocked document.
  - Surface the tier ladder + candidate-novelty annotation in both `report.json` and the
    final markdown, composed with the existing scope/provenance fields.
- **Sequence workflow** — largely already answer-first: identity is the answer; breadth is
  `search_space_limited`/`database_scope`. Change is to (a) present identity as the headline
  answer regardless of homology breadth, and (b) render novelty as a scoped annotation, not a
  readiness blocker. (Most of this landed with `honest-scope-and-provenance`.)

## Honesty invariants (must hold)

- **Answer-quality stays blocking.** `claims_supported`, `citations_valid`,
  `intent_classification_complete`, `limitations_present`, `style_within_range` still hard-gate
  the answer. No shipping uncited/hallucinated content.
- **No overclaiming.** A shipped answer that is not `publication_grade` must say so in the
  Readiness section; `novelty_assessed` must never read as `supported` on scoped/seed/curated
  evidence.
- **Identity ≠ breadth ≠ novelty.** A confident entity identity does not imply broad homology
  or novelty; the three are reported separately (already the design of `search_space_limited`).
- **Opt-in novelty is honestly bounded.** When `novelty_required` and novelty can't be
  established, return `not_established_publication_grade` + requirements, never an opaque block.

## What this dissolves

With novelty opt-in and deferred, **exhaustive `nr`/remote BLAST leaves the critical path**:
DIAMOND/SwissProt/curated panels become *sufficient* for the answer, with breadth/novelty
honestly deferred. The remote-BLAST-dependence problem stops being a blocker and becomes a
label — which is the cleaner resolution than any backend change alone.

## Phasing (each → its own implementation spec)

1. **Gate reclassification + tier computation** (`validators.py`, `intent_contract.py`):
   `answer_ready` = answer-gates only; `publication_grade`/`novelty_assessed` as labels.
   Lowest-risk, highest-leverage; everything else builds on it.
2. **Answer-first report composition** (`executor.py`, `reporting.py`): ship the answer +
   Readiness & novelty section instead of the blocked-document replacement when only
   publication/novelty gates fail; add the candidate-novelty annotation.
3. **Routing defaults** (`intent_contract.py`, `execution.py`, the three Hermes prompts):
   `novelty_required` default false; bias classification toward answer/synthesis types; make
   original/novel an explicit opt-in.
4. **Opt-in novelty mode** (`novelty.py`, validators): when `novelty_required`, produce an
   honest `not_established_publication_grade` + requirements outcome instead of a block.

## Open decisions (confirm before phase specs)

1. **Gate split membership.** Proposed answer-gates = `{intent_classification_complete,
   claims_supported, citations_valid, limitations_present, style_within_range}`; everything
   else advisory. Confirm `methods_complete` and `reproducibility_complete` are advisory
   (I argue yes — they're preprint-completeness, not answer-correctness), and confirm
   `results_consistent` is advisory (it only applies to runs that actually computed results).
2. **Hard-block floor.** Confirm the only conditions that block a deliverable outright are
   (a) `answer_ready: false` (answer-quality failure) and (b) an explicit pipeline-required
   run that could not execute (`PIPELINE_BLOCKED` with the user having demanded execution).
   Everything else ships with labels.
3. **Backward-compat for `preprint_ready`.** Keep emitting `preprint_ready` (= `publication_grade`)
   for existing consumers, or migrate them? Recommend: keep it as an alias of `publication_grade`
   during transition, with the tier ladder as the source of truth.

## Out of scope
- The DIAMOND/SwissProt backend, async RID, MMseqs2 (separate specs) — this design is about
  *what godsgate is trying to produce*, and composes with whatever similarity backends exist.
- Changing the answer-quality bar itself (citation/claim validation logic is unchanged).
