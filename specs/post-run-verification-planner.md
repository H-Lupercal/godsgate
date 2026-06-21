# Post-Run Verification Planner (v1: deterministic, plan-only, sequence/protein-first)

## Summary

Add a `post_run_verification_planner` layer that runs after a research/paper run's
validation artifacts are written and, **without changing any readiness verdict**,
produces a structured "delta" between the standard the user requested and the evidence
the run actually has. It answers: *given what was asked for, what is still scientifically
checkable, locally feasible, and claim-critical?*

It does **not** replace the honest preprint gate. When the gate correctly blocks (or marks
a run answer-ready-but-not-publication-grade), the planner adds a concrete, claim-aware,
tool-aware verification plan: which checks are completed, which are missing, which are
feasible to run locally now, which are blocked (and why), and how each missing check maps to
the run's claims and their risk.

This spec is the executable version of the design report at
`docs/post-run-verification-planner-report.md`. Where this spec and the report disagree,
**this spec wins** (the report lists several "feasible" checks that have no implementation in
this codebase — see Constraints).

v1 is:
- **Deterministic** (no LLM/Hermes call; pure rules over existing artifacts).
- **Plan-only** (never auto-runs any tool).
- **Sequence/protein-first** (full required-evidence matrix for sequence/protein-family
  manuscripts; a minimal generic plan for non-sequence runs).
- **Additive** to user-facing output (writes new artifacts AND appends one subsection to the
  blocked notice / readiness section; removes nothing, flips no flags).

## Constraints & Assumptions

1. **The planner is read-only with respect to readiness.** It must never set, recompute, or
   flip `answer_ready`, `publication_grade`, `preprint_ready`, `submission_ready`, or
   `novelty_assessed`. It must not write to `quality_checks/submission_readiness.json` or
   `analysis/execution_summary.json`. It only consumes those values.

2. **Tool reality (authoritative).** Only these scientific compute tools have real runners in
   the codebase and may ever be classified *feasible*:
   - **Similarity search** — `run_blast` (local BLAST + NCBI remote fallback) and DIAMOND
     (`bioagent/integrations/blast.py`, `bioagent/integrations/diamond.py`,
     `bioagent/pipeline/homology.py`).
   - **Multiple sequence alignment** — MAFFT / Clustal Omega
     (`bioagent/integrations/alignment.py`).
   - **Domain annotation (Pfam via hmmscan)** — `bioagent/pipeline/domains.py::_run_hmmscan`.

   The following have **no implementation anywhere** and MUST be classified `blocked` with
   `blocked_by="no_local_tool_integration"` (never feasible), regardless of inputs:
   **formal topology prediction** (TMbed/Phobius/DeepTMHMM), **coiled-coil prediction**
   (NCOILS/DeepCoil), **custom profile-HMM construction/search** (hmmbuild/hmmsearch — note
   hmmscan-against-Pfam exists and is the *domain annotation* check, which is different),
   **phylogeny** (RAxML/IQ-TREE/FastTree), **family-scale synteny** (MCScanX), and
   **partner-gene classification**. This is the single most important rule: the planner must
   not hallucinate capabilities. Candidate tool names may still be *listed for context* inside
   a blocked check, but the check stays in `blocked_checks`.

3. **Requested standard is derived, not stored.** There is no "publication standard" field.
   Derive it from `ManuscriptIntentContract` (`paper_type`, `novelty_required`,
   `required_gates`) and the gate tier tuples in `bioagent/research/intent_contract.py`
   (`ANSWER_QUALITY_GATES`, `PUBLICATION_GRADE_GATES`, `NOVELTY_ASSESSMENT_GATES`). Read the
   contract from `analysis/intent_contract.json` via `ManuscriptIntentContract.from_dict`, or
   from `context.intent_contract` in-process. Do not recompute gates.

4. **Current status is read from existing readiness.** Source of truth is
   `quality_checks/submission_readiness.json["readiness_tiers"]` (on disk) or
   `context.validation_report.readiness_tiers` (in-process). Both have the same shape
   (`answer_ready`, `publication_grade`, `novelty_assessed`, `hard_blocking_checks`,
   `hard_blocking_reasons`, `publication_blocking_checks`, `publication_blocking_reasons`,
   `novelty_*`, `format_*`).

5. **Search provenance gotcha.** Sequence *paper* runs persist `analysis/pipeline_state.json`
   with keys `mode, query_input, paper_question, record, preprocessing, top_hits, domains,
   errors` and **omit** `search_provenance`. So "remote search timed out/failed" must be
   detected from `analysis_summary["errors"]` (strings such as `"... returned non-zero exit
   status 255."`, `"timed out"`, `"timeout"`, `"remote"`), from empty `top_hits` combined
   with seed-only BLAST capability, and from `search_provenance` **only when present**. Degrade
   gracefully when fields are absent (older/thin runs).

6. **No new dependencies.** Standard library + existing `bioagent` modules only. Python ≥3.11.

7. **In-process vs standalone parity.** The same pure `build_post_run_verification_plan`
   function powers both the executor hook (live `WorkflowContext`) and the `verify-run` CLI
   command / historical reprocessing (artifacts on disk). Both paths assemble the same
   `PostRunVerificationInputs` dataclass.

8. **v1 covers the paper compile path only** (`_step_compile_final_paper`). The non-paper
   sequence analyze path (`bioagent/pipeline/reporting.py::write_report`) is out of scope for
   v1; note it as future work in the module docstring. Do not modify `write_report`.

Open questions: none blocking. (Future: optional Hermes assist for claim→channel mapping;
optional auto-run of safe local checks; real integrations for topology/phylogeny/etc.)

## Affected Files

- **Create** `bioagent/research/post_run_verification.py` — all planner logic (pure builder,
  input dataclass, disk loader, context adapter, writer, markdown renderers, constants).
- **Create** `tests/test_post_run_verification_planner.py` — unit + fixture tests.
- **Modify** `bioagent/workflow/executor.py` — call the planner inside
  `_step_compile_final_paper` (append a subsection to `sections` before compile; write
  artifacts and persist context after the validation rebuild).
- **Modify** `bioagent/cli.py` — add a `verify-run` subcommand (register in
  `KNOWN_COMMANDS`, add a subparser, add a dispatch block, add a `_verify_run` helper).
- No other files change. Do **not** modify `validators.py`, `intent_contract.py`,
  `novelty.py`, `reporting.py`, or any existing readiness writer.

## Public Interfaces

All in `bioagent/research/post_run_verification.py` unless noted.

### Schema version constant
```python
POST_RUN_VERIFICATION_SCHEMA_VERSION = "post_run_verification_plan/v1"
```

### Input dataclass
```python
@dataclass(frozen=True)
class PostRunVerificationInputs:
    request_text: str
    intent_contract: dict | None          # ManuscriptIntentContract.to_dict() form, or None
    readiness_tiers: dict                  # submission_readiness["readiness_tiers"] / report.readiness_tiers
    submission_readiness: dict             # full submission_readiness.json (may be {})
    evidence_check: dict                   # quality_checks/evidence_quality.json (may be {})
    novelty_check: dict                    # quality_checks/novelty_readiness.json (may be {})
    execution_decision: dict               # analysis/workflow_decisions.json (may be {})
    analysis_summary: dict                 # analysis/pipeline_state.json (may be {})
    execution_summary: dict                # analysis/execution_summary.json (may be {})
    capability_status: dict                # environment/capability_status.json (may be {})
    claims: list[dict]                     # evidence/claims_matrix.json (ClaimRecord dicts)
    novelty_claims: list[dict]             # evidence/novelty_claims.json
    manuscript_text: str                   # final_research_paper.md text (may be "")
    run_dir: str | None = None             # for artifact-existence checks (alignment, etc.)
```

### Core builder (pure, deterministic)
```python
def build_post_run_verification_plan(inputs: PostRunVerificationInputs) -> dict:
    """Return a plan dict matching the Output Schema below. Pure; no I/O except optional
    run_dir existence checks. Never raises on missing/thin fields — degrades gracefully."""
```

### Adapters / IO
```python
def collect_inputs_from_run_dir(run_dir: str | Path) -> PostRunVerificationInputs:
    """Load all artifacts from a completed run directory. Missing files -> {} / [] / ''.
    Accepts a run dir or a path to state.json (resolve parent if name == 'state.json')."""

def collect_inputs_from_context(context) -> PostRunVerificationInputs:
    """Build inputs from a live WorkflowContext (typed as object to avoid import cycle).
    readiness_tiers from context.validation_report.readiness_tiers; evidence_check from
    context.state_store.state.context['evidence_check']; novelty_check from
    context.novelty_check; analysis_summary from context.analysis; capability_status from
    context.capability_status; claims from [to_jsonable(c) for c in context.claims];
    novelty_claims from context.novelty_claims; intent_contract from
    context.intent_contract.to_dict() if present; execution_decision from
    context.execution_decision; manuscript_text read from context.paper_outputs markdown if
    present else ''; run_dir = context.state_store.state.output_dir."""

def write_post_run_verification_outputs(run_dir: str | Path, plan: dict) -> dict[str, str]:
    """Write the three artifacts; return {'plan_json':..., 'plan_md':..., 'readiness_json':...}.
    JSON via json.dumps(to_jsonable(plan), indent=2, sort_keys=True). Creates parent dirs."""

def render_post_run_verification_markdown(plan: dict) -> str:
    """Full standalone markdown document for analysis/post_run_verification_plan.md."""

def render_verification_plan_section(plan: dict) -> str:
    """Compact markdown body (starting with '## Verification plan (post-run)') to embed in
    the manuscript. Returns '' when the plan has no missing/feasible/blocked checks."""
```

### Executor integration (in `bioagent/workflow/executor.py`)
No new public signature; insert calls inside `_step_compile_final_paper` (see Implementation
Plan). Persist via `context.state_store.set_context("post_run_verification", plan)`.

### CLI (in `bioagent/cli.py`)
- Add `"verify-run"` to `KNOWN_COMMANDS`.
- Subparser:
  ```python
  verify_parser = subparsers.add_parser("verify-run",
      help="Generate a post-run verification plan for an existing run directory.")
  verify_parser.add_argument("run_path", help="Path to an existing run directory or state.json.")
  verify_parser.add_argument("--json", action="store_true", help="Print the plan as JSON.")
  ```
- Dispatch block (mirrors `validate-run` at cli.py:343):
  ```python
  if args.command == "verify-run":
      result = _verify_run(args.run_path)
      print(json.dumps(to_jsonable(result), indent=2) if args.json else result["summary"])
      return
  ```
- Helper:
  ```python
  def _verify_run(run_path: str) -> dict[str, object]:
      path = Path(run_path)
      run_dir = path.parent if path.name == "state.json" else path
      inputs = collect_inputs_from_run_dir(run_dir)
      plan = build_post_run_verification_plan(inputs)
      paths = write_post_run_verification_outputs(run_dir, plan)
      return {"run_dir": str(run_dir), "plan": plan, "artifacts": paths,
              "summary": f"Wrote {paths['plan_md']} ({plan['current_status']}; "
                         f"{len(plan['feasible_next_checks'])} feasible, "
                         f"{len(plan['blocked_checks'])} blocked checks)."}
  ```

## Output Schema

`build_post_run_verification_plan` returns a dict with EXACTLY these top-level keys (order
irrelevant; values typed):

```json
{
  "schema_version": "post_run_verification_plan/v1",
  "requested_standard": "preprint_worthy | publication_grade_report | feasibility_or_review_plan | cautious_report",
  "current_status": "publication_grade | answer_ready_not_publication_grade | exploratory_not_publication_grade | blocked_not_answer_ready",
  "status_reason": ["string", "..."],
  "run_kind": "sequence_protein | non_sequence | unknown",
  "completed_checks": [
    {"check": "publication_grade_similarity_search", "status": "completed",
     "evidence_artifact": "analysis/pipeline_state.json", "readiness_contribution": "homology"}
  ],
  "missing_checks": [
    {"check": "formal_topology_prediction",
     "required_for": ["membrane_effector"], "reason_missing": "not_executed | no_local_tool_integration | tool_unavailable | inputs_unavailable",
     "claim_risk": "high | medium | low"}
  ],
  "feasible_next_checks": [
    {"check": "publication_grade_similarity_search",
     "tool_candidates": ["NCBI remote BLAST (run_blast)", "DIAMOND"],
     "inputs_available": true, "expected_artifacts": ["analysis/pipeline_state.json"],
     "auto_runnable": false, "reason": "plan-only in v1; requires user confirmation"}
  ],
  "blocked_checks": [
    {"check": "formal_topology_prediction",
     "blocked_by": "no_local_tool_integration",
     "candidate_tools": ["TMbed", "Phobius", "DeepTMHMM"]}
  ],
  "claim_risk_table": [
    {"claim_id": "C-001", "claim": "...", "risk": "high | medium | low",
     "missing_evidence": ["formal_topology_prediction"],
     "allowed_wording": "candidate, not established"}
  ],
  "publication_readiness_delta": {
    "current": "blocked | answer_ready | publication_grade",
    "after_feasible_checks": "stronger_computational_preprint_candidate_if_checks_pass | unchanged_no_feasible_checks | already_publication_grade",
    "irreducible_limitations": ["string", "..."]
  },
  "rerun_policy": {
    "auto_run_strengthening_pass": false,
    "emit_plan": true,
    "requires_user_confirmation": ["remote searches", "large database downloads", "long-running jobs"]
  }
}
```

## Planner Logic (deterministic)

### Module constants

```python
# Check ids
CHECK_SIMILARITY = "publication_grade_similarity_search"
CHECK_DOMAIN     = "domain_profile_annotation"
CHECK_ALIGNMENT  = "multiple_sequence_alignment"
CHECK_CLAIMVAL   = "manuscript_claim_validation"
CHECK_TOPOLOGY   = "formal_topology_prediction"
CHECK_COILEDCOIL = "coiled_coil_prediction"
CHECK_PROFILEHMM = "profile_hmm_build_and_search"
CHECK_PHYLOGENY  = "phylogeny"
CHECK_SYNTENY    = "family_scale_synteny"
CHECK_PARTNER    = "partner_gene_classification"

# Which checks have a real runner (can be feasible) vs none (always blocked_no_tool)
REAL_TOOL_CHECKS = {CHECK_SIMILARITY, CHECK_DOMAIN, CHECK_ALIGNMENT, CHECK_CLAIMVAL}
NO_TOOL_CHECKS   = {CHECK_TOPOLOGY, CHECK_COILEDCOIL, CHECK_PROFILEHMM,
                    CHECK_PHYLOGENY, CHECK_SYNTENY, CHECK_PARTNER}

CANDIDATE_TOOLS = {
    CHECK_TOPOLOGY:   ["TMbed", "Phobius", "DeepTMHMM"],
    CHECK_COILEDCOIL: ["NCOILS", "DeepCoil", "Paircoil2"],
    CHECK_PROFILEHMM: ["hmmbuild", "hmmsearch (HMMER)"],
    CHECK_PHYLOGENY:  ["IQ-TREE", "RAxML", "FastTree"],
    CHECK_SYNTENY:    ["MCScanX", "local GenBank neighborhood extraction"],
    CHECK_PARTNER:    ["neighborhood domain annotation + defense-system classifier"],
    CHECK_SIMILARITY: ["NCBI remote BLAST (run_blast)", "DIAMOND", "publication-grade local BLAST DB"],
    CHECK_DOMAIN:     ["hmmscan against Pfam-A (annotate_domains)"],
    CHECK_ALIGNMENT:  ["MAFFT (run_alignment)", "Clustal Omega"],
    CHECK_CLAIMVAL:   ["internal claim/evidence re-validation"],
}

READINESS_CONTRIBUTION = {
    CHECK_SIMILARITY: "homology", CHECK_DOMAIN: "family_membership",
    CHECK_ALIGNMENT: "alignment", CHECK_CLAIMVAL: "claim_support",
    CHECK_TOPOLOGY: "membrane_mechanism", CHECK_COILEDCOIL: "structural_mechanism",
    CHECK_PROFILEHMM: "broad_homolog_discovery", CHECK_PHYLOGENY: "common_ancestry",
    CHECK_SYNTENY: "genomic_context", CHECK_PARTNER: "defense_architecture",
}

# Claim-category detection (re.IGNORECASE, re.search)
CLAIM_CATEGORY_PATTERNS = {
    "membrane_effector": r"\b(membrane|transmembrane|pore[- ]?forming|pore|channel|effector)\b",
    "coiled_coil":       r"coiled[- ]?coil",
    "homology_family":   r"\b(homolog|homologous|ortholog|paralog|superfamily|gene family|protein family|common ancestry|evolutionarily related)\b",
    "novelty":           r"\b(novel|novelty|previously (unknown|uncharacteri[sz]ed|undescribed|unreported)|new (protein|gene|family|mechanism|sequence)|first (report|description))\b",
    "defense_system":    r"\b(anti[- ]?phage|antiphage|defen[cs]e (system|module|operon)|toxin[- ]?antitoxin|abortive infection|operon|synteny|gene neighbou?rhood)\b",
}

CATEGORY_REQUIRED_CHECKS = {
    "membrane_effector": [CHECK_TOPOLOGY],
    "coiled_coil":       [CHECK_COILEDCOIL],
    "homology_family":   [CHECK_SIMILARITY, CHECK_DOMAIN, CHECK_PROFILEHMM, CHECK_PHYLOGENY],
    "novelty":           [CHECK_SIMILARITY, CHECK_PHYLOGENY],
    "defense_system":    [CHECK_SYNTENY, CHECK_PARTNER],
}

ALLOWED_WORDING = {
    "homology_family": "do not assert common ancestry or family membership; describe as a sequence-similarity candidate only",
    "membrane_effector": "candidate membrane-associated protein; do not assert pore-forming function",
    "coiled_coil": "do not assert a coiled-coil structural mechanism without prediction support",
    "novelty": "bounded novelty assessment only; do not claim absence from public databases",
    "_medium_default": "candidate, not established",
    "_low_default": "supported by completed checks",
}
```

### Flow (implement in `build_post_run_verification_plan`)

1. **Derive `run_kind`.** `sequence_protein` if any of: `analysis_summary.get("mode")` in
   `{"local_pipeline","sequence_pipeline_local","sequence_pipeline_galaxy"}`,
   `analysis_summary.get("analysis_subtype") == "sequence"`, `analysis_summary` has a
   `record` or `top_hits` key, or `execution_summary.get("input_type")` in
   `{"sequence","accession"}`. Else `non_sequence` if `analysis_summary`/`execution_summary`
   non-empty, else `unknown`.

2. **Derive `requested_standard`** from `intent_contract` (use defaults when None):
   - `paper_type == "feasibility_or_review_plan"` or contract None/blocked → `"feasibility_or_review_plan"`.
   - `paper_type in {"original_research","novel_synthesis_preprint"}` OR `novelty_required` true → `"preprint_worthy"`.
   - else if `set(required_gates) & set(PUBLICATION_GRADE_GATES)` → `"publication_grade_report"`.
   - else → `"cautious_report"`.
   (Import `PUBLICATION_GRADE_GATES` from `bioagent.research.intent_contract`.)

3. **Derive `current_status`** from `readiness_tiers`:
   - `publication_grade` true → `"publication_grade"`.
   - `answer_ready` true and not publication_grade:
     - if `run_kind=="sequence_protein"` and (`_seed_only_blast(capability_status, analysis_summary)` or `"sequence_similarity_evidence_missing"` in publication_blocking_reasons) → `"exploratory_not_publication_grade"`.
     - else → `"answer_ready_not_publication_grade"`.
   - else → `"blocked_not_answer_ready"` (but if sequence and seed-only/similarity-missing, prefer `"exploratory_not_publication_grade"`).

4. **Build `status_reason`** (ordered, de-duplicated human strings) from these rules:
   - seed-only BLAST (any of `"non_publication_blast_databases"`, `"blast_nt"`, `"blast_nr"`
     in `publication_blocking_reasons` OR `_seed_only_blast(...)` true) →
     `"local BLAST databases are smoke-test seeds (not publication-grade)"`.
   - remote search failed/timed out (`_remote_search_failed(analysis_summary, capability_status)`) →
     `"remote similarity search timed out or failed"`.
   - `"sequence_similarity_evidence_missing"` in reasons → `"sequence similarity evidence is incomplete"`.
   - `"minimum_relevant_resolved_sources"` in reasons → `"insufficient resolved literature/database evidence"`.
   - `"placeholder_dominated_evidence"` in reasons → `"evidence is placeholder-dominated"`.
   - for every required+missing check in `NO_TOOL_CHECKS` → `f"{human_label(check)} not run"`.
   (`publication_blocking_reasons` = `readiness_tiers.get("publication_blocking_reasons", [])`
   plus `hard_blocking_reasons`.)

5. **Determine required checks.** Build `present_categories` by `re.search`-ing each
   `CLAIM_CATEGORY_PATTERNS` value against the combined corpus = `request_text` + all
   `claims[*]["claim"]` + all `novelty_claims[*].get("claim","")` + `manuscript_text`.
   `required_checks = union(CATEGORY_REQUIRED_CHECKS[c] for c in present_categories)`. If
   `run_kind=="sequence_protein"`, always add `CHECK_SIMILARITY`. Always add `CHECK_CLAIMVAL`
   if `"claims_supported"` ∈ `hard_blocking_checks`.

6. **Classify each required check** via `_classify_check(check, inputs)` → one of:
   `("completed", artifact)`, `("feasible", tool_candidates, expected_artifacts, inputs_available)`,
   `("blocked", blocked_by, candidate_tools)`. Rules:
   - **Completion detection:**
     - `CHECK_SIMILARITY`: completed iff `sequence_similarity_evidence_available(analysis_summary)`
       or `publication_grade_search_completed(analysis_summary)` (import from
       `bioagent.research.novelty`). Artifact `"analysis/pipeline_state.json"`.
     - `CHECK_DOMAIN`: completed iff `analysis_summary.get("domains")` non-empty.
     - `CHECK_ALIGNMENT`: completed iff `analysis_summary.get("alignment")` truthy OR
       `run_dir and (Path(run_dir)/"analysis"/"alignment_summary.json").exists()`.
     - `CHECK_CLAIMVAL`: completed iff `"claims_supported"` not in `hard_blocking_checks`.
     - `NO_TOOL_CHECKS`: never completed.
   - **Feasibility (only for non-completed REAL_TOOL_CHECKS):**
     - `CHECK_SIMILARITY`: feasible iff `_remote_blast_ready(capability_status)` (i.e.
       `capability_status["remote_blast"]["ready"]`) OR `_publication_ready_blast(capability_status)`
       (any of `blast_nt`/`blast_nr` with `metadata.publication_ready` true). Else blocked,
       `blocked_by="no_publication_grade_database"`.
     - `CHECK_DOMAIN`: feasible iff `capability_status.get("pfam",{}).get("ready")`. Else
       blocked, `blocked_by="pfam_database_unavailable"`.
     - `CHECK_ALIGNMENT`: feasible iff `capability_status.get("alignment",{}).get("ready")`
       AND `_homolog_count(analysis_summary) >= 2`. Else blocked,
       `blocked_by="alignment_tool_unavailable"` or `"insufficient_homologs"`
       (`inputs_unavailable` reason_missing).
     - `CHECK_CLAIMVAL`: always feasible (internal recheck), `inputs_available=true`.
   - **NO_TOOL_CHECKS:** always `("blocked", "no_local_tool_integration", CANDIDATE_TOOLS[check])`.

7. **Assemble buckets:**
   - `completed_checks`: all required checks classified completed (+ also include any
     *non-required* check that is completed, so the report shows positive evidence; e.g. a
     completed similarity search even if no homology claim).
   - `missing_checks`: every required check NOT completed, each with `required_for` (the
     categories that demanded it), `reason_missing` (`"no_local_tool_integration"` for
     NO_TOOL; `"tool_unavailable"`/`"inputs_unavailable"`/`"no_publication_grade_database"`
     for blocked-real; `"not_executed"` for feasible), and `claim_risk` = max risk across
     claims that require it (see step 8).
   - `feasible_next_checks`: missing checks classified feasible. `auto_runnable=false`,
     `reason="plan-only in v1; requires user confirmation"`.
   - `blocked_checks`: missing checks classified blocked, with `blocked_by` and
     `candidate_tools`.

8. **Claim risk table.** For each claim in `claims` (and each novelty claim, using its
   `claim_id`/`claim`):
   - categories = those `CLAIM_CATEGORY_PATTERNS` matching that claim's text.
   - required = union of `CATEGORY_REQUIRED_CHECKS[c]`; for a sequence run also implicitly
     `CHECK_SIMILARITY` if the claim is in `homology_family`/`novelty`.
   - missing = required checks not completed.
   - risk: `low` if no missing; `high` if any missing check ∈ `NO_TOOL_CHECKS` AND categories
     ∩ `{"homology_family","novelty","membrane_effector"}`; else `medium` if any missing.
   - `allowed_wording`: pick by dominant category (`homology_family` > `membrane_effector` >
     `coiled_coil` > `novelty`), else `_medium_default`/`_low_default` by risk.
   - `missing_evidence` = the missing check ids.

9. **`publication_readiness_delta`:**
   - `current`: `"publication_grade"` if pub-grade, `"answer_ready"` if answer_ready, else `"blocked"`.
   - `after_feasible_checks`: `"already_publication_grade"` if pub-grade; else
     `"stronger_computational_preprint_candidate_if_checks_pass"` if `feasible_next_checks`
     non-empty; else `"unchanged_no_feasible_checks"`.
   - `irreducible_limitations`: always include `"wet-lab validation is outside computational
     scope"`; add `"membrane topology, coiled-coil, phylogeny, synteny, and custom profile-HMM
     checks require tool integrations not present in this deployment"` if any required check ∈
     `NO_TOOL_CHECKS`; add `"public-database search scope may remain incomplete"` if
     `CHECK_SIMILARITY` is not completed.

10. **`rerun_policy`:** constant `{auto_run_strengthening_pass: False, emit_plan: True,
    requires_user_confirmation: ["remote searches", "large database downloads",
    "long-running jobs"]}`.

### Helper predicates (module-private)
```python
def _seed_only_blast(capability_status, analysis_summary) -> bool:
    # True if neither blast_nt nor blast_nr is publication_ready AND no completed
    # publication-grade search; reuse _publication_ready_blast and
    # publication_grade_search_completed(analysis_summary).
def _publication_ready_blast(capability_status) -> bool: ...
def _remote_blast_ready(capability_status) -> bool: ...
def _remote_search_failed(analysis_summary, capability_status) -> bool:
    # True if any analysis_summary["errors"] string contains "timed out","timeout",
    # "non-zero exit status 255", or "remote"; OR a search_provenance entry (when present)
    # has status/error_kind containing "timeout"/"remote_timeout".
def _homolog_count(analysis_summary) -> int:
    # len(top_hits) (fallback ranked_hits).
def _human_label(check_id) -> str:  # e.g. CHECK_TOPOLOGY -> "formal topology prediction"
```

## Implementation Plan

1. Write `bioagent/research/post_run_verification.py`: module docstring (note v1 scope &
   tool-reality rule), imports (`json`, `re`, `dataclasses`, `pathlib.Path`,
   `from bioagent.models import to_jsonable`,
   `from bioagent.research.intent_contract import PUBLICATION_GRADE_GATES`,
   `from bioagent.research.novelty import sequence_similarity_evidence_available,
   publication_grade_search_completed`), constants, helpers, `PostRunVerificationInputs`,
   `build_post_run_verification_plan`, `collect_inputs_from_run_dir`,
   `collect_inputs_from_context`, `write_post_run_verification_outputs`,
   `render_post_run_verification_markdown`, `render_verification_plan_section`.
   - `collect_inputs_from_run_dir`: read each artifact with a `_read_json(path, default)`
     helper (try/except → default). intent_contract from `analysis/intent_contract.json`;
     readiness_tiers from `submission_readiness.get("readiness_tiers", {})`. manuscript_text
     from `final_research_paper.md` (read_text errors="ignore", default "").
2. Wire the executor. In `_step_compile_final_paper` (`bioagent/workflow/executor.py:1774`):
   - After the `if/elif` that selects `title`/`sections` (after line 1783) and before
     `compile_manuscript` (1785), insert:
     ```python
     verification_plan = None
     try:
         verification_plan = build_post_run_verification_plan(collect_inputs_from_context(context))
         section_md = render_verification_plan_section(verification_plan)
         if section_md and context.validation_report is not None:
             sections = [*sections, SectionDraft(section_name="Verification plan", content=section_md)]
     except Exception:  # planner must never break a run
         verification_plan = None
     ```
   - After the validation rebuild + writes block (after line 1858, still inside the
     `if context.validation_report is not None:` body or just after `context.paper_outputs`
     updates), insert:
     ```python
     if verification_plan is None:
         try:
             verification_plan = build_post_run_verification_plan(collect_inputs_from_context(context))
         except Exception:
             verification_plan = None
     if verification_plan is not None:
         try:
             write_post_run_verification_outputs(context.state_store.state.output_dir, verification_plan)
             context.state_store.set_context("post_run_verification", verification_plan)
         except Exception:
             pass
     ```
   - Add imports at top of executor.py:
     `from bioagent.research.post_run_verification import (build_post_run_verification_plan,
     collect_inputs_from_context, write_post_run_verification_outputs)`.
   - `SectionDraft` and `to_jsonable` are already imported in executor.py (verify; add if not).
3. Wire the CLI as specified in Public Interfaces (KNOWN_COMMANDS, subparser near
   cli.py:83, dispatch near cli.py:343, `_verify_run` helper near the other `_*_run`
   helpers ~cli.py:700, plus
   `from bioagent.research.post_run_verification import build_post_run_verification_plan,
   collect_inputs_from_run_dir, write_post_run_verification_outputs`).
4. Write tests (see Test Plan).
5. Run `python3 -m pytest tests/test_post_run_verification_planner.py -q` then
   `python3 -m pytest tests -q`; report exact output.

Parallelizable: step 1 (module) and step 4 (tests) can be written together TDD-style; steps
2–3 (wiring) depend only on the public names in step 1.

## Error Handling

- The planner must **never** raise into the run. The executor wraps both calls in
  `try/except` (Implementation Plan step 2). `build_post_run_verification_plan` itself must
  also be internally defensive: every `dict.get` uses defaults; lists default to `[]`;
  `re.search` only on `str(...)`-coerced text; file existence checks guarded.
- Thin/old artifacts (missing `readiness_tiers`, empty `analysis_summary`): produce a valid
  plan with `run_kind="unknown"`, empty check lists, `current_status` derived from whatever
  readiness is present (default `"blocked_not_answer_ready"` when unknown), and
  `status_reason=["insufficient run artifacts to plan verification"]`.
- `collect_inputs_from_run_dir` on a non-existent dir: return a `PostRunVerificationInputs`
  with all empty fields and `run_dir=str(path)`; `build_...` then yields the thin-artifact
  plan above (the CLI prints it; does not crash).
- Writing artifacts: `write_post_run_verification_outputs` creates parent dirs
  (`mkdir(parents=True, exist_ok=True)`); on `OSError` the executor's `try/except` swallows it
  (run still completes).
- Planner output must be JSON-serializable: pass everything through `to_jsonable` before
  `json.dumps`.

## Test Plan

File `tests/test_post_run_verification_planner.py`, `unittest.TestCase` classes, std-lib
only. Build `PostRunVerificationInputs` directly with hand-authored dicts (no live pipeline).

**Unit tests (build_post_run_verification_plan):**
1. `test_seed_blast_no_search_yields_missing_similarity`: capability_status with
   `blast_nt/blast_nr metadata.publication_ready=False, scientific_quality="seed"`,
   `remote_blast.ready=False`; analysis_summary `{mode:"local_pipeline", top_hits:[],
   domains:[], errors:[]}`; a homology claim → `CHECK_SIMILARITY` in missing_checks and in
   `blocked_checks` with `blocked_by="no_publication_grade_database"`; `status_reason`
   contains the smoke-test-seed string; `current_status=="exploratory_not_publication_grade"`.
2. `test_membrane_claim_requires_topology_blocked_no_tool`: a claim containing "membrane
   pore-forming effector" → `CHECK_TOPOLOGY` in missing_checks (reason
   `"no_local_tool_integration"`) and in blocked_checks with candidate tools; claim risk
   `high`.
3. `test_coiled_coil_claim_requires_coiled_coil_check`: claim with "coiled-coil" →
   `CHECK_COILEDCOIL` missing+blocked.
4. `test_pfam_available_makes_domain_feasible`: homology claim, `capability_status.pfam.ready
   = True`, `analysis_summary.domains=[]` → `CHECK_DOMAIN` in feasible_next_checks
   (`auto_runnable=False`).
5. `test_pfam_unavailable_blocks_domain`: same but `pfam.ready=False` → `CHECK_DOMAIN` in
   blocked_checks (`pfam_database_unavailable`).
6. `test_remote_blast_ready_makes_similarity_feasible`: `remote_blast.ready=True`,
   no completed search → `CHECK_SIMILARITY` feasible.
7. `test_completed_similarity_marks_completed`: analysis_summary with a `top_hits` entry whose
   `annotations.remote=True` → `CHECK_SIMILARITY` in completed_checks, not missing.
8. `test_alignment_feasible_requires_tool_and_homologs`: `alignment.ready=True`,
   `top_hits` length ≥2, homology claim present (so alignment chain relevant via profile path)
   — assert `CHECK_ALIGNMENT` feasible when required; and blocked (`insufficient_homologs`)
   when `top_hits` length <2.
9. `test_publication_grade_run_emits_empty_plan`: readiness_tiers `publication_grade=True,
   answer_ready=True`, no blocking → `missing_checks==[]`, `feasible_next_checks==[]`,
   `current_status=="publication_grade"`, and `render_verification_plan_section(plan)==""`.
10. `test_planner_never_flips_readiness`: given `publication_grade=False`, assert the returned
    plan contains no key that sets publication_grade/answer_ready True and that
    `current_status != "publication_grade"`. (Guards the core invariant.)
11. `test_requested_standard_preprint_from_contract`: intent_contract
    `paper_type="novel_synthesis_preprint", novelty_required=True` → `requested_standard ==
    "preprint_worthy"`; `feasibility_or_review_plan` contract → that standard.
12. `test_thin_artifacts_degrade_gracefully`: empty inputs → valid plan, `run_kind=="unknown"`,
    no exception, `status_reason` non-empty.

**Fixture tests (write small run dirs in tmp, then `collect_inputs_from_run_dir` + build):**
13. `test_zora_like_fixture`: build a tmp run dir with `analysis/intent_contract.json`
    (preprint), `analysis/pipeline_state.json` (seed blast, `errors` containing
    `"returned non-zero exit status 255."`, empty top_hits), `environment/capability_status.json`
    (seed `blast_nt/blast_nr`, `remote_blast.ready=False`, `pfam.ready=False`),
    `quality_checks/submission_readiness.json` (publication_grade=False with
    `non_publication_blast_databases`, `sequence_similarity_evidence_missing`),
    `evidence/claims_matrix.json` with membrane/pore + homology claims. Assert
    `current_status=="exploratory_not_publication_grade"`; missing_checks include topology,
    coiled-coil (if claim), similarity, domain, profile-hmm, phylogeny per claim set;
    `status_reason` includes seed + remote-timeout strings; topology/phylogeny/synteny in
    blocked_checks (no_local_tool_integration); claim_risk_table has high-risk homology claim.
14. `test_verify_run_writes_artifacts`: call `write_post_run_verification_outputs` (or
    `_verify_run` via importing the cli helper) on the fixture; assert
    `analysis/post_run_verification_plan.json`, `.md`, and
    `quality_checks/post_run_verification_readiness.json` exist and the JSON round-trips.
15. `test_publication_grade_search_completed_path`: fixture where `search_provenance` IS
    present with a completed remote entry → `CHECK_SIMILARITY` completed.

**Integration test (lightweight):**
16. `test_executor_hook_smoke` (only if a cheap in-memory run harness already exists in the
    suite — otherwise skip): run a blocked paper workflow to completion and assert
    `analysis/post_run_verification_plan.json` exists and the manuscript text contains
    `"## Verification plan (post-run)"`. If no such harness exists, instead assert that
    `render_verification_plan_section` output begins with that heading for a non-empty plan
    (covered by unit tests) and document that full executor integration is exercised manually.

Mocks/fixtures: none beyond hand-built dicts and `tempfile.TemporaryDirectory`. No live
services, no network.

## Acceptance Criteria

- [ ] `bioagent/research/post_run_verification.py` exists with all public interfaces above;
      no new third-party dependencies.
- [ ] A ZorA-like run (seed BLAST DBs, remote search failed/timed out, missing
      topology/coiled-coil/profile/synteny/phylogeny) yields
      `current_status="exploratory_not_publication_grade"`.
- [ ] That run lists topology, coiled-coil, broader profile-HMM, synteny, partner
      classification, phylogeny, and manuscript claim validation as **missing** checks **only
      when the claim set requires them**.
- [ ] A check is in `feasible_next_checks` **only** when a real runner exists
      (similarity/domain/alignment/claim-validation) AND its capability is ready AND inputs
      exist. Topology, coiled-coil, custom profile-HMM, phylogeny, synteny, partner
      classification are **always** in `blocked_checks` with `blocked_by="no_local_tool_integration"`.
- [ ] Checks needing wet-lab/unavailable DB/unavailable tool are blocked with a reason.
- [ ] Claims are mapped to missing evidence channels with `risk` ∈ {low,medium,high} and an
      `allowed_wording` string.
- [ ] The plan distinguishes completed / missing / feasible-with-confirmation / blocked /
      future, and `rerun_policy.auto_run_strengthening_pass` is `False`.
- [ ] The planner never sets `publication_grade`/`preprint_ready`/`answer_ready`/
      `submission_ready` true and never writes `submission_readiness.json` or
      `execution_summary.json` (verified by test 10 and by grep: the module writes only the
      three new artifact paths).
- [ ] Historical runs are processable: `python3 -m bioagent.cli verify-run <run_dir>` writes
      `analysis/post_run_verification_plan.json`, `analysis/post_run_verification_plan.md`,
      and `quality_checks/post_run_verification_readiness.json`.
- [ ] For blocked / answer-ready-not-publication-grade paper runs, the compiled
      `final_research_paper.md` gains a `## Verification plan (post-run)` subsection; existing
      "Next steps" text and all readiness flags are unchanged.
- [ ] A fully publication-grade run produces an empty/informational plan and adds **no**
      manuscript subsection.
- [ ] `python3 -m pytest tests/test_post_run_verification_planner.py -q` passes; full
      `python3 -m pytest tests` shows no new failures vs. the pre-change baseline.
- [ ] The planner runs deterministically (no Hermes/LLM/network call) and never raises into
      the run (wrapped in try/except at both executor call sites).
```
