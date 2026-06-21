# Post-Run Verification Planner Report

Last updated: 2026-06-16.

## Executive Summary

Godsgate needs a `post_run_verification_planner`: a gate that runs after a normal execution and answers one question before the system stops: "Given what the user asked for, what still looks scientifically checkable, locally feasible, and claim-critical?"

This is not a replacement for the honest preprint gate. The current gate is doing the right thing when it blocks weak or under-executed preprint requests. The missing layer is the next step after an honest block or cautious seed result. Godsgate should not merely say "not publication grade"; it should identify the executable verification opportunities that would move the result toward the requested standard, or emit a precise blocked/future-work plan when execution is unavailable.

The ZorA case described in the prompt is the clearest motivating example: Godsgate identified ZorA and correctly marked its native result as non-publication-grade, but a later Hermes-driven layer found additional feasible checks. That gap generalizes across the run audit: Godsgate often knows enough to block, but not enough to plan the strongest next run.

## Evidence Base

This report uses four local evidence streams:

- `docs/codex-next-steps.md`: branch handoff for the honest preprint gate.
- `docs/run-audit.md` and `docs/run-audit.json`: historical run audit across local outputs, debug loops, and `/home/neil/godsgate_results`.
- Representative run bundles:
  - `/home/neil/godsgate_results/hala-csx28-comparison/...`
  - `outputs/mktayiakqrqisfvkshfsrqleerlglievq-20260615T070643Z/...`
- Current validation implementation in `bioagent/research/validators.py`.

The branch handoff says the honest preprint gate is implemented and correctly blocks weak, placeholder-heavy, or under-executed preprint requests with `# Preprint Readiness Blocked`. It also says the next work is execution capability, especially writing clear plan/review artifacts when a route is plausible but unsafe to auto-run, while continuing to block sparse literature, sequence, Galaxy, or citation evidence.

The current run audit covers 2,195 runs, 1,688 papers, 1,761 execution summaries, 1,656 submission readiness files, and 1,700 pipeline states. Its top blocking checks are methods, claims, citations, resolved evidence, novelty, and result consistency. Its top reasons include placeholder-dominated evidence, insufficient resolved sources, missing literature/database bridge evidence, missing independent source support, non-publication BLAST databases, `blast_nt`, `blast_nr`, and missing sequence similarity evidence. It classifies 1,050 cases as still actionable.

That pattern is exactly where a post-run planner belongs. These are not formatting misses. They are latent scientific work items.

## What Already Works

Godsgate already has several pieces of the answer:

- `validate_methods` detects non-publication BLAST databases for sequence branches and flags pipeline requests that were not actually executed.
- `validate_results` detects missing sequence similarity evidence, manifest-only dynamic outputs, scaffold leakage, and missing bulk RNA-seq artifacts.
- `validate_novelty` can report `not_established_publication_grade` with requirements to establish stronger novelty.
- `build_finish_validation_report` separates `answer_ready`, `publication_grade`, `novelty_assessed`, `pipeline_execution_blocked`, hard blockers, publication blockers, and novelty blockers.
- `_non_publication_blast_databases` rejects seed/tiny/smoke-test BLAST databases unless a publication-grade search completed.

This means the proposed planner does not need to invent honesty. It should reuse the existing validation signals and add a second, tool-aware reasoning pass over what remains executable.

## What Is Missing

The missing behavior is not "make a manuscript anyway." It is "make the gap executable."

In the ZorA prompt, the native run had enough evidence to be cautious but not enough to meet a preprint-worthy request:

- local BLAST databases were smoke-test seeds
- remote `tblastn` timed out
- homology evidence was incomplete
- publication grade was false
- formal topology prediction had not run
- formal coiled-coil prediction had not run
- broader profile-HMM search had not run
- family-scale synteny had not run
- partner-gene classification had not run
- phylogeny had not run
- manuscript claims had not been revalidated against the stronger evidence standard

The same shape appears in the HalA/Csx28 run. The user explicitly asked Godsgate to use homolog search, domain annotation, topology prediction, and literature evidence to compare HalA against membrane-based antiphage pore effectors. Godsgate completed a sequence-side local pipeline route, captured 25 hits and 11 domain records, and blocked final manuscript readiness because evidence remained placeholder-dominated. The archived run report says the final paper was a blocked notice, not a biologically complete paper.

That was correct, but too shallow. The blocked notice listed generic next steps: add topic-specific resolved evidence, provide real pipeline inputs or completed remote/institutional/user-provided backend, and re-run validation. It did not say which local checks were missing, which were feasible, which claims were risky, or which next execution would most increase publication readiness.

A June 15 protein-sequence run shows the newer gate is more explicit but still not a planner. It reported `publication_grade=false`, `answer_ready=false`, `claims_supported` and `citations_valid` as hard blockers, and publication blockers including `minimum_relevant_resolved_sources`, `placeholder_dominated_evidence`, `non_publication_blast_databases`, `blast_nt`, `blast_nr`, and `sequence_similarity_evidence_missing`. That is honest. It is not yet an executable strengthening plan.

## Product Need

Godsgate has two different user promises:

1. "Give me a cautious function or evidence report."
2. "Give me a preprint-worthy paper."

The system currently blocks when promise 2 is not met. It should also detect when promise 2 is close enough to warrant a strengthening pass.

The planner should trigger when any of these are true:

- The user requested a preprint, paper, manuscript, publication-grade answer, novelty claim, or family/mechanism claim.
- The run is `answer_ready=false`, `publication_grade=false`, or `preprint_ready=false`.
- The run is answer-ready but `publication_grade=false`.
- The run completed sequence/domain/literature work but has missing evidence channels.
- The run produced claims whose required evidence type is stronger than the executed evidence.
- The run has blocked or degraded capabilities but other local tools remain available.
- The output contains generic next steps instead of a concrete executable plan.

## Proposed Feature

Name: `post_run_verification_planner`

Purpose: inspect a completed run and produce a structured delta between the requested standard and the current evidence state.

Inputs:

- user request
- manuscript intent contract
- execution decision
- pipeline state
- analysis summary
- evidence quality report
- submission readiness report
- claim matrix
- novelty readiness
- source diagnostics
- capability status
- local database metadata
- tool registry
- generated manuscript or blocked notice
- run events and errors

Outputs:

- `requested_standard`
- `current_status`
- `completed_checks`
- `missing_checks`
- `feasible_next_checks`
- `blocked_checks`
- `claim_risk_table`
- `publication_readiness_delta`
- `optional_executable_plan`
- `rerun_policy`

## Output Schema

```json
{
  "requested_standard": "preprint_worthy",
  "current_status": "exploratory_not_publication_grade",
  "status_reason": [
    "local BLAST databases are smoke-test seeds",
    "remote tblastn timed out",
    "formal topology prediction not run",
    "formal coiled-coil prediction not run",
    "family-scale synteny not run",
    "phylogeny not run"
  ],
  "completed_checks": [
    {
      "check": "seed sequence parsed",
      "status": "completed",
      "evidence_artifact": "analysis/pipeline_state.json",
      "readiness_contribution": "identity"
    }
  ],
  "missing_checks": [
    {
      "check": "formal topology prediction",
      "required_for": ["membrane effector claim", "pore-forming plausibility"],
      "reason_missing": "not executed",
      "claim_risk": "high"
    }
  ],
  "feasible_next_checks": [
    {
      "check": "run local topology predictor",
      "tool_candidates": ["TMbed", "Phobius", "DeepTMHMM if configured"],
      "inputs_available": true,
      "expected_artifacts": ["analysis/topology_prediction.json"],
      "auto_runnable": false,
      "reason": "tool availability must be confirmed"
    },
    {
      "check": "run coiled-coil prediction",
      "tool_candidates": ["NCOILS", "DeepCoil", "local equivalent"],
      "inputs_available": true,
      "expected_artifacts": ["analysis/coiled_coil_prediction.json"],
      "auto_runnable": false,
      "reason": "no configured local predictor recorded"
    },
    {
      "check": "build profile HMM from homolog alignment",
      "tool_candidates": ["hmmbuild", "hmmsearch"],
      "inputs_available": "conditional",
      "expected_artifacts": ["analysis/profile_hmm_search.json"],
      "auto_runnable": false,
      "reason": "needs homolog set quality threshold"
    },
    {
      "check": "extract family-scale genomic neighborhoods",
      "tool_candidates": ["NCBI datasets", "Entrez", "local GenBank mirror"],
      "inputs_available": "conditional",
      "expected_artifacts": ["analysis/synteny_neighborhoods.json"],
      "auto_runnable": false,
      "reason": "requires accession-to-genome mapping"
    }
  ],
  "blocked_checks": [
    {
      "check": "wet-lab validation",
      "blocked_by": "outside computational scope"
    },
    {
      "check": "full all-nr/all-UniRef search",
      "blocked_by": "database/HPC not available"
    }
  ],
  "claim_risk_table": [
    {
      "claim": "ZorA is a membrane-associated antiphage effector candidate",
      "risk": "medium",
      "missing_evidence": ["formal topology prediction", "publication-grade homology search"],
      "allowed_wording": "candidate, not established"
    },
    {
      "claim": "ZorA is homologous to a named pore-forming family",
      "risk": "high",
      "missing_evidence": ["profile HMM", "phylogeny", "domain support"],
      "allowed_wording": "do not claim common ancestry"
    }
  ],
  "publication_readiness_delta": {
    "current": "blocked",
    "after_feasible_checks": "stronger_computational_preprint_candidate_if_checks_pass",
    "irreducible_limitations": ["wet-lab validation absent", "database search scope may remain incomplete"]
  },
  "rerun_policy": {
    "auto_run_strengthening_pass": false,
    "emit_plan": true,
    "requires_user_confirmation": ["remote searches", "large database downloads", "long-running HMM/synteny jobs"]
  }
}
```

## Planner Logic

The planner should be mostly deterministic. LLM/Hermes help is useful for mapping claim language to evidence channels, but the planner should not let a model lower readiness bars.

Recommended flow:

1. Derive requested standard from the intent contract and user text.
2. Load readiness tiers, evidence quality, methods, results, novelty, capability status, and claims.
3. Build a required-evidence matrix by request type.
4. Mark completed checks from concrete artifacts only.
5. Mark missing checks from failed gates, claim/evidence mismatches, and absent expected artifacts.
6. Intersect missing checks with available tools and local databases.
7. Split missing checks into feasible, blocked, and human/wet-lab.
8. Attach each missing check to claims it would strengthen or invalidate.
9. Decide whether to auto-run, require confirmation, or emit a plan only.
10. Write `analysis/post_run_verification_plan.json` and a human-readable `analysis/post_run_verification_plan.md`.

## Evidence Channel Matrix

For sequence-family or antiphage-effector manuscripts:

| Evidence channel | Why it matters | Planner source |
| --- | --- | --- |
| Publication-grade similarity search | prevents smoke-test BLAST or timed-out remote search from supporting homology/novelty claims | `search_provenance`, `capability_status`, `results_check` |
| Domain/profile evidence | distinguishes family membership from loose functional analogy | Pfam/HMMER artifacts, database raw results |
| Topology prediction | required for membrane/pore/effector claims | expected topology artifact plus tool availability |
| Coiled-coil or low-complexity prediction | supports or weakens structural mechanism claims | expected predictor artifact |
| Multiple alignment | required before profile HMM or phylogeny | alignment artifact |
| Profile HMM search | broader homolog discovery than single-sequence BLAST | HMMER capability and homolog alignment |
| Synteny/genomic neighborhood | tests family-scale defense-module context | genome neighborhood artifacts |
| Partner-gene classification | tests toxin-antitoxin or defense-system architecture | neighborhood protein annotations |
| Phylogeny | tests common ancestry and family structure | tree artifact |
| Claim validation | prevents stronger manuscript from overclaiming weak results | claims matrix plus generated manuscript |

For non-sequence data manuscripts, the same pattern applies with different channels: staged data, input contract binding, trusted workflow or supported single-tool route, completed jobs, downloaded outputs, QC, contrast definitions, statistical results, reproducibility, and claim support.

## Integration Point

The best integration point is after validation artifacts are written and before final user-facing completion. It should also be callable as a standalone command against an existing run directory.

Suggested files:

- `bioagent/research/post_run_verification.py`
- `bioagent/workflow/executor.py` integration after final validation
- `bioagent/pipeline/reporting.py` rendering hook
- `tests/test_post_run_verification_planner.py`

Suggested artifacts:

- `analysis/post_run_verification_plan.json`
- `analysis/post_run_verification_plan.md`
- `quality_checks/post_run_verification_readiness.json`

The planner should not mutate existing readiness results. It should explain the delta.

## Relationship To Current Gates

This feature should strengthen the current gates, not weaken them.

Current behavior:

- `# Preprint Readiness Blocked` is correct when evidence is sparse or execution is incomplete.
- Seed/tiny/smoke-test BLAST databases do not satisfy publication-grade sequence evidence.
- Hermes is required for paper-producing workflow intent classification.
- Galaxy/tool matches require trusted execution contracts before auto-run.

New behavior:

- A blocked run also gets a concrete, ranked verification plan.
- An answer-ready but non-publication-grade run gets a publication-readiness delta.
- Claim risk is surfaced explicitly, with allowed wording.
- Feasible local next checks are identified instead of being buried in generic next steps.
- Blocked checks are separated from executable checks, so users know what Godsgate can do next.

## Acceptance Criteria

- A ZorA-like run with seed BLAST databases, timed-out remote search, and missing topology/coiled-coil/profile/synteny/phylogeny artifacts emits `current_status=exploratory_not_publication_grade`.
- The same run lists topology prediction, coiled-coil prediction, broader HMM/profile search, synteny, partner classification, phylogeny, and manuscript claim validation as missing checks when requested by the claim set.
- Checks are marked feasible only when required inputs exist and a configured/local/approved tool route exists.
- Checks that require wet-lab validation, unavailable databases, unavailable HPC, or unconfigured proprietary/web services are blocked with a reason.
- Claims are mapped to missing evidence channels and assigned risk levels.
- The final report distinguishes "can auto-run now", "can run with confirmation", "blocked", and "future/manual".
- The planner never flips `publication_grade` or `preprint_ready` to true by itself.
- Historical blocked runs can be processed from their saved artifacts.

## Test Plan

Unit tests:

- Seed BLAST plus no completed publication-grade search produces missing publication-grade similarity check.
- Missing topology artifact plus membrane/pore claim produces missing topology check.
- Missing coiled-coil artifact plus coiled-coil claim produces missing coiled-coil check.
- Missing HMMER capability marks profile-HMM search blocked, not feasible.
- HMMER available plus alignment artifact marks profile-HMM search feasible.
- `publication_grade=true` with no missing claim-critical checks produces an empty or informational plan.
- `publication_grade=false` never becomes true from the planner result.

Fixture tests:

- Use a ZorA-style fixture with smoke-test BLAST DB metadata and remote `tblastn` timeout.
- Use the HalA/Csx28 archived shape to verify that a topology-requesting prompt produces missing topology/similarity/claim-risk entries instead of only generic next steps.
- Use the June 15 protein-sequence run shape to verify the planner consumes modern readiness tiers and maps `non_publication_blast_databases`, `blast_nt`, `blast_nr`, and `sequence_similarity_evidence_missing` into concrete next checks.

Integration tests:

- Run a paper workflow to blocked readiness and assert `analysis/post_run_verification_plan.json` exists.
- Run a sequence-only low-level workflow and assert the planner emits a scoped diagnostic plan without requiring manuscript-only channels.
- Confirm docs-only/generic blocked notices are not replaced by polished manuscripts.

## Implementation Risks

- Tool hallucination: the planner must use the actual registry/capability status, not assume tools exist.
- Over-running: remote BLAST, full database downloads, synteny extraction, and profile searches can be slow or expensive. Default to plan-only unless configured policy allows auto-run.
- Claim overreach: the planner should recommend wording restrictions, not upgrade claims.
- Artifact drift: older runs have thinner metadata. The planner must degrade gracefully and label unknown fields.
- Duplicated gate logic: keep readiness enforcement in validators; keep opportunity planning in the new planner.

## Recommendation

Build `post_run_verification_planner` as the next layer after the honest preprint gate. Start with sequence/manuscript cases because the ZorA and HalA/Csx28 evidence shows the clearest missing behavior: Godsgate can identify a candidate and block publication readiness, but it does not yet produce a claim-aware, tool-aware strengthening path.

The first version should be plan-only by default. Once the artifacts and tests are stable, add optional execution policies for safe local checks.
