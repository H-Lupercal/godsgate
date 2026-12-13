# Godsgate V1 Completion — Full-Stack Upgrade Package

## 1. Purpose & What "V1" Means

This is the single, ordered upgrade package that finishes **Godsgate V1**: the point at
which Godsgate reliably fulfils its **core role as a bioinformatics / preprint automator**
— turn a biological question or sequence into **either** an honest, evidence-backed
preprint **or** an honest, actionable "here is exactly why this is blocked and the shortest
path to unblock it."

V1 is **not** about scientific breadth. It does **not** add new science executors
(AlphaFold/ESM/Foldseek/structure/variant/design tools). Those are TODO.md Tracks B–F and
are explicitly the **next** phase, to begin only after this package lands. V1 is about the
four things that actually fail runs today (per `docs/codex-next-steps.md` and the run
audit: evidence/execution quality, not model breadth):

1. **Evidence quality** — gather relevant sources well; verify citations.
2. **Execution truth** — every advertised route is either really runnable or honestly blocked.
3. **Guidance & legibility** — blocks become actionable next steps; runs are navigable.
4. **Operability** — a fresh clone reaches a first successful run; regressions are visible.

This document is the **orchestration plan**. Most workstreams already have detailed,
Codex-ready specs (named below); three remaining V1 slices are scoped here and get their
own spec at execution time. Each workstream is an independent merge unit — ship them in the
build order in §6, not as one commit.

## 2. Full-Stack Analysis (grounded, layer by layer)

Legend: ✅ works · ⚠️ partial/broken · ❌ missing. Each line cites code.

### L1 — Input & parsing
- ✅ `parse_input` handles gene symbol / accession / sequence / NL topic + organism hint
  (`bioagent/pipeline/input_parser.py:95`, `_split_organism_hint:184`).
- ⚠️ Bare symbols with no organism (`TP53`) raise `OrganismHintRequiredError`
  (`pipeline/retrieval.py:25/94`) but the UX is a traceback, not guidance — a whole class of
  avoidable failures (`docs/codex-next-steps.md`). → **A4**.
- ❌ No file-role detection; routing depends on explicit CLI flags
  (`--count-matrix`, `--sample-sheet`, …). → **A7**.

### L2 — Intent, clarification & routing
- ✅ `build_intent_profile` (`research/execution.py:98`) returns
  `{needs_followup, questions, …}`; `decide_execution_mode` (`:175`) classifies
  `local_pipeline | galaxy_pipeline | literature_only | blocked` and
  `build_capability_status` (`:378`) reports tool/DB/Galaxy readiness.
- ⚠️ Clarification is shallow and TTY-only (`cli.py:775` handles 3 hardcoded prompts); the
  **web app does no clarification** and never previews the plan before running. The
  capability/plan data exists but is never shown to the user *before* committing a run.
  → **Plan-gate slice**.

### L3 — Retrieval & evidence recall (the #1 audited blocker)
- ✅ Broad connectors: PubMed/Europe PMC/Crossref/OpenAlex/bioRxiv/medRxiv
  (`research/literature_connectors.py`); role-based query plan exists
  (`research/sources.py:90`, `build_literature_query_plan:114`).
- ⚠️ **Silent-degradation bug**: `http_client._request` returns bare `None` on any HTTP
  failure (`integrations/http_client.py:96/101`); the four API connectors treat `None` as
  "no results" → emit `_placeholder_payload`, so a `401`/`429` is indistinguishable from a
  genuine empty search. → **Connector hardening**.
- ⚠️ **OpenAlex now requires an API key** (enforced 2026-02-13; mailto polite pool gone) —
  the connector sends only `mailto`. → **Connector hardening**.
- ⚠️ Facets are **diagnostic only**: `matched_topic_facets` measured
  (`research/source_relevance.py:158`) and `source_topic_facets_missing` blocks
  (`research/validators.py:200`), but retrieval runs **one query per facet, once**, with no
  variant expansion or per-facet retry. The system detects missing facets but never tries
  harder to fill them. → **A1** (the single highest-leverage win).

### L4 — Compute / execution
- ✅ Local tools genuinely run: BLAST+/DIAMOND/MAFFT/Clustal/hmmscan
  (`integrations/{blast,diamond,alignment}.py`, `pipeline/domains.py`).
- ⚠️ Galaxy is plumbed (BioBlend, honest auth probe `integrations/galaxy.py:102`) and DESeq2
  is `trusted_validated` in `configs/galaxy_tools.toml:4`, but **no trusted Galaxy route is
  proven end-to-end** (no active trusted workflows; `configs/galaxy_workflows.toml` is
  header-only). Runs are already resumable (`workflow/executor.py:179` `resume_state_path`).
  → **A6** (prove the one trusted route e2e, or honestly block it).

### L5 — Evidence assembly & integrity
- ✅ Sources, claims, citations, evidence-graph, relevance, novelty all generated
  (`research/{sources,claims,citations,evidence_graph,source_relevance,novelty}.py`).
- ❌ **No citation verification**: `citations.py` has only `build_citations` +
  `write_citation_outputs`; no live DOI resolution. `docs/codex-next-steps.md`: "citation
  truth still needs manual audit." → **A3**.

### L6 — Honesty gates & guidance
- ✅ Honest preprint gate (`workflow/executor.py:1859` emits `# Preprint Readiness Blocked`);
  post-run verification classifies `feasible_next_checks` / `blocked_checks`
  (`research/post_run_verification.py:118`).
- ⚠️ Remediation is **scattered**: `blocking_issues` assembled ad hoc across `executor.py`
  (`:950, :1133, :1219, :1281, …`) and `pipeline/inference.py:125`; no single surface maps
  block reasons → concrete user actions. → **A2**.
- ⚠️ Galaxy trusted-vs-runnable states (`galaxy_sources/`, `galaxy_tools/`,
  `galaxy_capabilities/`) are not surfaced as one honest readiness matrix; a 401 can read as
  "supported." → **A9**.

### L7 — Manuscript, validation & export
- ✅ Drafting, validation, supplement, packaging exist; export writes `run_manifest.json` +
  submission bundle (`export/repo_packager.py`); ~20 artifacts per run
  (`evidence_contract.json`, `execution_summary.json`, `claims_matrix.json`,
  `evidence_graph.json`, `references.*`, `citation_errors.json`, `submission_readiness.json`,
  validation reports, …).
- ❌ **No navigable per-run index** tying artifacts + blockers + next-actions together;
  `inspect-run` (`cli.py:825`) just lists file paths. → **A12**.

### L8 — Surfaces (CLI / web / agent)
- ✅ CLI is rich (`cli.py`); a stdlib web app exists with a run store + **event stream** +
  human-review gates (`bioagent/app/main.py`, `app/store.py`); Hermes/OpenClaw agent
  adapters orchestrate runs (`agent/{hermes,openclaw}.py`).
- ⚠️ The web app runs synchronously to completion with no pre-run clarify/preview and no
  iterate-on-block. → **Plan-gate slice** (V1 scope); full session loop is post-V1.

### L9 — Operability & onboarding
- ✅ `init`/`doctor`/`quickstart` exist (`onboarding.py:11/56/75`, `cli.py:110/114/122`).
- ❌ No fresh-clone wizard proving a first run / `ready_for_first_run`; → **G1**.
- ❌ The run-audit script (`scripts/audit_godsgate_runs.py`) is not a CLI subcommand. → **A5**.

## 3. V1 Exit Criteria (verifiable "V1 done")

V1 is complete when **all** hold:

- [ ] **No silent source degradation**: a connector auth/rate-limit/5xx failure is reported
      `unavailable` (with status + reason), never as an empty result.
- [ ] **Recall**: a topic with missing facets gets variant-expanded, per-facet retrieval;
      facet coverage is reported as `covered`/`sparse`/`uncovered`/`blocked_by_source`.
- [ ] **Citation integrity**: every cited DOI is resolved or flagged
      (`fabricated`/`mismatched`/`unresolved`/`duplicate`/`citation_unverified`) in
      `quality_checks/citation_errors.json`.
- [ ] **Input robustness**: a bare gene symbol yields guided disambiguation (not a
      traceback); mixed input files get a role→route eligibility map.
- [ ] **Execution truth**: the one trusted Galaxy route (DESeq2 count-matrix) runs end to
      end with a key, or blocks with `api_key_missing`/`auth_required_401` and fabricates
      nothing; a capability matrix never shows `runnable=yes` for a trusted-but-unimported
      tool, and a 401 reads as BLOCKED.
- [ ] **Guidance**: every blocked run prints an ordered "shortest path to unblock"
      (blocker → exact fix → re-run command).
- [ ] **Pre-run legibility**: before a run executes, the user sees a plan + capability
      preview (what will run locally, what's Galaxy-gated, what's BLOCKED) and confirms.
- [ ] **Output legibility**: every run directory has an `index.json`/`index.html`
      enumerating inputs, tools, artifacts, evidence, warnings, blockers, and next actions.
- [ ] **Onboarding**: a clean clone reaches `ready_for_first_run=true` (or a prioritized
      blocker list) via one command, with secrets kept out of tracked files.
- [ ] **Operability**: `bioagent.cli audit` prints the top-blockers histogram across runs.
- [ ] Full test suite green; honesty gate never relaxed to force a manuscript.

## 4. The Upgrade Package (workstreams → specs)

Grouped by theme. "Spec" = the Codex-ready file; "scoped here" = §5 of this document.

| # | Workstream | Theme | Spec |
|---|---|---|---|
| 0 | Connector hardening (honest failures + OpenAlex key) | Foundation | `specs/literature-connector-hardening.md` |
| 1 | A1 — topic-facet query expansion | Evidence quality | `specs/a1-topic-facet-query-expansion.md` |
| 2 | A3 — citation verification | Evidence integrity | `specs/track-a2-a9-evidence-execution-honesty.md` (slice A3) |
| 3 | A4 — bare-symbol/organism disambiguation | Input robustness | (slice A4) |
| 4 | A7 — file-type/role detector | Input robustness | (slice A7) |
| 5 | A2 — explain-the-block → shortest-path-to-unblock | Guidance | (slice A2) |
| 6 | A9 — Galaxy capability matrix | Execution truth | (slice A9) |
| 7 | A6 — trusted Galaxy DESeq2 end-to-end | Execution truth | (slice A6) |
| 8 | A5 — audit CLI | Operability | (slice A5) |
| 9 | Pre-run **plan-gate** (clarify → preview → confirm) | Legibility/UX | `specs/v1-pre-run-plan-gate.md` |
| 10 | A12 — per-run artifact index | Output legibility | `specs/v1-run-artifact-index.md` |
| 11 | G1 — fresh-clone onboarding wizard | Onboarding | `specs/v1-onboarding-wizard.md` |

The source-fact snapshot `docs/external-tool-sources.md` is already authored and supports
A3/A6/A9.

## 5. New V1 Slices Scoped Here

These complete V1. **Each now has a full Codex-ready spec** (`specs/v1-pre-run-plan-gate.md`,
`specs/v1-run-artifact-index.md`, `specs/v1-onboarding-wizard.md`); the scopes below are the
summary. The two heavier ones (plan-gate, G1) warrant a `/handoff` pass.

### 5.1 Pre-run plan-gate (clarify → preview → confirm)
- **Goal:** before a run executes, show the user (CLI **and** web) a plan + capability
  preview and get confirmation, replacing "run blind into a wall." This is Phase 1 of the
  interactive loop; the full iterate-on-block session (resume-rerun) is **post-V1**.
- **Affected files:** new `bioagent/research/run_preview.py`
  (`build_run_preview(topic, runtime_options, settings) -> dict` combining
  `build_intent_profile` clarification questions + `decide_execution_mode` +
  `build_capability_status` + the A9 matrix into `{clarifications:[...],
  plan:{will_run:[...], galaxy_gated:[...], blocked:[{step, reason}]}, confirm_required:bool}`);
  surface in `cli.py` (`run`/`research-paper` print the preview, deepen
  `_interactive_research_intent` to ask the profile's full `questions` list, add
  `--yes`/`--non-interactive` to skip) and in `app/main.py` (a `POST /v1/research/preview`
  endpoint returning the same payload before `POST /v1/research/runs`).
- **Acceptance:** a topic prints/returns a plan listing local steps, Galaxy-gated steps
  (with the auth blocker), and BLOCKED steps with reasons, before any execution; bare-symbol
  topics surface the A4 clarification here; `--non-interactive` proceeds with recorded
  defaults; covered by a CLI test + a web handler test (capability boundary mocked).

### 5.2 A12 — Per-run artifact index
- **Goal:** every run directory gets a navigable `index.json` (+ optional `index.html`)
  enumerating inputs, tools used, Galaxy jobs, downloaded outputs, evidence claims,
  citations + citation-verification status (A3), facet coverage (A1), warnings, blockers,
  and the A2 next-actions — one place that ties the ~20 artifacts together.
- **Affected files:** new `bioagent/export/run_index.py`
  (`build_run_index(run_dir) -> dict`, `write_run_index(run_dir) -> dict[str,str]`);
  call it from the run finalization path (where `package_repo_export`/validation artifacts
  are written) and make `inspect-run` (`cli.py:825`) render it.
- **Acceptance:** every completed run has `index.json` enumerating artifacts + blockers +
  next actions; `inspect-run` prints a readable summary; a blocked run's index includes the
  A2 unblock plan; covered by a test over a fixture run dir.

### 5.3 G1 — Fresh-clone onboarding wizard
- **Goal:** `onboard` (interactive) / `doctor --onboarding` (scriptable): confirm config
  path, env, output/cache dirs, Hermes host/port (offer to start the bridge), Galaxy
  URL/key source, optional NCBI/OpenAlex keys, BLAST mode (`remote_mode="always"` when no
  local nt/nr mirror), run the same checks as `doctor`, show the A9 capability matrix, then
  offer tiny GPU-free starter flows and emit a first-run report ending in
  `ready_for_first_run=true` + exact next commands, or a prioritized blocker list. Secrets
  stay out of tracked files; tokens never printed.
- **Affected files:** extend `bioagent/onboarding.py` (`run_onboarding(...) ->
  {ready_for_first_run, blockers, next_commands}`), reuse `doctor_report` +
  `build_capability_matrix` (A9); add `onboard` subparser + `doctor --onboarding` in
  `cli.py`; tests in `tests/test_onboarding.py` for interactive and `--non-interactive`.
- **Acceptance:** a clean clone runs one command and ends with `ready_for_first_run=true` +
  next commands, or a named blocker list (missing Hermes/Galaxy/BLAST/NCBI/env); no success
  state unless required checks pass; no starter flow implies unsupported computation.

## 6. Build Order & Phasing

Dependency-ordered; phases are shippable checkpoints.

**Phase 0 — Foundation (unblocks honest evidence):**
1. Connector hardening (`specs/literature-connector-hardening.md`).

**Phase 1 — Evidence quality & integrity:**
2. A1 facet expansion (`specs/a1-topic-facet-query-expansion.md`) — depends on Phase 0.
3. A3 citation verification — depends on Phase 0.
4. A4 organism disambiguation — independent.
5. A7 file-role detector — independent.

**Phase 2 — Execution truth & guidance:**
6. A5 audit CLI — independent (do early; it measures the rest).
7. A2 unblock planner — consumes A1 coverage + A3 states + capability status.
8. A9 capability matrix — reused by A2 and onboarding; `/handoff` first.
9. A6 trusted Galaxy DESeq2 e2e — heaviest; `/handoff` first.

**Phase 3 — Legibility & onboarding (the V1 capstone):**
10. A12 artifact index — consumes A1/A2/A3 outputs.
11. Plan-gate — consumes intent profile + capability status + A9; `/handoff` first.
12. G1 onboarding wizard — consumes doctor + A9 matrix.

Each phase leaves Godsgate strictly better and independently demoable. A1 (step 2) is the
single highest-ROI item and can be front-loaded right after hardening.

## 7. Explicitly Out of Scope (the NEXT phase — "add tools")

Begin only after V1's exit criteria pass:
- **TODO.md Tracks B–F** — AlphaFold DB, RCSB extend, InterPro, Foldseek, ESM Atlas, ESMC,
  ESMFold2, structure compare/rank, Boltz-2/Chai-1/AF3, RFdiffusion/ProteinMPNN, docking,
  AlphaMissense, GigaTIME, Parabricks, BioNeMo, skills.
- **A8** (Bakta/Prokka/BUSCO Galaxy templates), **A10** (workflow import helper), **A11**
  (live Galaxy smoke) — the first slices of Galaxy *tool expansion*.
- **Phylogenetics + custom-HMM pack** (`specs/phylogenetics-custom-hmm-pack.md`) — deferred.
- **Shared Evidence Contract** (`foundation_model_evidence`) — prerequisite for *model-backed*
  evidence; only needed once Tracks B–F begin.
- **Full interactive session loop** (persisted Session + iterate-on-block resume + live
  streaming + Hermes free-form dialogue) — post-V1 experience polish; V1 ships only the
  pre-run plan-gate (§5.1).

## 8. Scope Calls (stated, not assumed)

- **A6 is V1-in** because DESeq2 is *already advertised* as `trusted_validated`; V1 honesty
  requires that route to be real or honestly blocked. Adding *new* tools (A8) is V1-out.
- **A12 + G1 + plan-gate are V1-in** because a preprint automator whose outputs you can't
  navigate, that a new user can't start, and that runs blind, is not "finished" — even if
  every tool works. If scope must be trimmed, the plan-gate (§5.1) is the trim point; A2+A9
  still deliver post-run guidance and transparency without it.
- Everything model/tool-shaped is V1-out by the user's explicit framing.
