# CLAUDE.md — Godsgate

Agent working guide for this repo. Read this first; cross-link to `docs/*` and `AGENTS.md` (the
executor contract) for depth. The home `/home/neil/CLAUDE.md` planner/Codex contract still applies
above this file.

## What this repo is

Godsgate is a **workflow-driven, single-user, local-first research-paper system for biology and
bioinformatics**. Given a research topic it retrieves database + literature evidence, optionally runs
sequence analysis (locally or on Galaxy), drafts and validates a manuscript, and packages it for
export — end to end.

Runtime shape:

- **Hermes** is the default orchestrator agent runtime, powered by local **Ollama/Qwen**. **OpenClaw**
  is the alternate runtime. These are the only two supported runtimes; both are dispatched from
  `AutonomousBioPipeline.agent_adapter` in `bioagent/controller.py`.
- An external **Hermes inference service** handles manuscript intent classification and structured
  model-assisted tasks, reached over the bridge (`bioagent serve-hermes`).
- **Galaxy** execution (`https://usegalaxy.org`) is **optional and guarded** — trusted workflow/tool
  registries plus guarded discovery.
- Local tools: **BLAST+, DIAMOND, MAFFT, Clustal Omega, HMMER** (validated by `bioagent doctor`).

The Python package is `local-bioagent` (module `bioagent`); entry points are the `bioagent` CLI and
the `bioagent-server` API. Requires Python ≥ 3.11.

## The core principle — honest evidence gating (READ FIRST)

Godsgate must **never fabricate or polish a manuscript past the evidence it actually has.** The
*honest preprint gate* blocks weak, placeholder-heavy, or under-executed requests, emitting
`# Preprint Readiness Blocked` instead of a finished paper. It stays blocking whenever literature,
sequence, Galaxy, or citation evidence is sparse. **Do not weaken the gate to force a manuscript
out — a blocked run is a correct run.** The top failure modes are evidence and execution *quality*
(insufficient resolved sources, placeholder-dominated evidence, seed/non-publication BLAST
databases), not manuscript formatting.

Branch context: the gate lives on `honest-preprint-gate`; the current active work is Galaxy
capability + data execution. **Read `docs/codex-next-steps.md` before changing validation, execution
routing, or manuscript-generation behavior.**

## How to reason in this repo

- **Trace the run before you change it.** A run flows agent → workflow → pipeline stages. Find the
  stage that owns the behavior (see the flow below) before editing anything.
- **Config is TOML; workflows are YAML.** Behavior is driven by `configs/system.toml` (loaded into
  `Settings` dataclasses in `bioagent/config.py`) and the per-agent workflow YAML in `configs/`.
  Verify a default in `config.py` before assuming it — the shipped defaults surprise.
- **Guarded by design — don't bypass the gates.** Galaxy workflows/tools run only from trusted
  registries; discovery *proposes*, it does not auto-run. Trusted-source refresh writes a *proposal*
  that is applied deliberately and offline. When a route is plausible but not safe to auto-run, the
  correct output is a plan/review artifact, not a run.
- **Evidence must trace.** Claims tie to evidence, citations are verified, contradictions are
  surfaced. Don't emit a claim the evidence graph can't support.
- **Distinguish environment from code.** `bioagent doctor` validates config + workflow + the local
  toolchain. Run it before assuming a missing-binary or bad-config failure is a code bug.

## Repo map

`bioagent/` (package):

| Dir / module | Purpose |
|---|---|
| `agent/` | Agent prompt + backend adapters: `hermes.py`, `hermes_inference.py`, `hermes_bridge.py`, `openclaw.py`, `prompt.py` |
| `app/` | Research-paper API + frontend server (`bioagent serve`); `store.py` run store |
| `controller.py` | `AutonomousBioPipeline` — top-level orchestrator; `from_config`, `run`, per-capability methods |
| `config.py` | `Settings` dataclasses (pipeline, retrieval, databases, blast, diamond, galaxy, …) |
| `workflow/` | Workflow `executor`, `loader`, `schema` — drives the ordered pipeline stages |
| `pipeline/` | Domain stages: `input_parser`, `preprocessing`, `retrieval`, `homology`, `hit_analysis`, `alignment_analysis`, `inference`, `domains`, `convergence`, `reporting`, `bulk_rnaseq`, `galaxy_contracts`/`galaxy_outputs`, `state` |
| `databases/` | Routed database layer: connector `registry` + `router` across NCBI/Ensembl/UniProt/etc (phase 1–4 roadmap), `health`, `schemas`, domain connectors |
| `data_acquisition/` | Guarded public-dataset discovery/staging for Galaxy-backed pipelines |
| `datasets/` | Local dataset management: `blast`, `diamond`, `pfam` |
| `integrations/` | External + local-tool wrappers: BLAST, DIAMOND, alignment (MAFFT/Clustal), HMMER profiles, AlphaFold/AlphaFold3/AlphaMissense, ESM, Foldseek, IQ-TREE, GeneRax, BioNeMo NIM, `galaxy`, `http_client`, `design_mode`, `function_prediction` |
| `research/` | Evidence/claims/citations + `citation_verification`, `evidence_graph`, `intent_contract`, `novelty`, `methods_planner`, `literature_review`/`literature_connectors`, `query_expansion`, `post_run_verification`, `run_preview` |
| `galaxy_capabilities/` | Galaxy `discovery`, `execution`, capability `matrix`, `planner` |
| `galaxy_workflows/` | Trusted Galaxy workflow registry (load / validate / promote) |
| `galaxy_tools/` | Trusted Galaxy tool registry |
| `galaxy_sources/` | Trusted-source catalog `manifest` + `refresh` (proposal flow) |
| `writing/` | Manuscript `compiler`, `manuscript_plan`, `section_writers`, `style_profile` |
| `figures/` | `evidence_summary`, `table_renderer`, `workflow_diagram` |
| `export/` | `repo_packager`, `run_index` — run packaging + indexing |
| `tools/` | Agent-callable tool `registry` |

Top level: `configs/` (TOML config + workflow YAML + trusted registries), `docs/`, `prompts/`,
`scripts/`, `tests/` (83 test files), `Makefile`.

## Run flow at a glance

`bioagent research-paper "<topic>" --agent hermes --config configs/system.toml --workflow configs/hermes_research_paper_workflow.yaml`
→ `AutonomousBioPipeline.run(raw_input, agent_name, workflow_path, …)` → dispatches to
`HermesAdapter` or `OpenClawAdapter` (by `--agent`, default `hermes`) → the workflow executor runs
the pipeline stages. Order is set by the workflow YAML; the shipped research-paper flow runs roughly:

1. Input parse / intent (`pipeline/input_parser`, `research/intent_contract`)
2. Retrieval — routed databases + literature (`pipeline/retrieval`, `databases/`, `research/literature_*`)
3. Preprocessing (`pipeline/preprocessing`)
4. Homology search — local BLAST/DIAMOND or Galaxy (`pipeline/homology`, `integrations/blast`/`diamond`, `galaxy_capabilities/`)
5. Hit analysis (`pipeline/hit_analysis`)
6. Alignment follow-up — optional, off by default (`pipeline.enable_alignment_followup`)
7. Function inference (`pipeline/inference`, `integrations/function_prediction`)
8. Evidence / claim / citation / contradiction + evidence-graph artifacts (`research/`)
9. Manuscript planning → drafting → style rewrite → supplement (`writing/`)
10. Validation + **honest preprint gate** (`bioagent/validation.py`, `research/post_run_verification`)
11. Export packaging (`export/`)

Each run writes a directory under `outputs/` (`GODSGATE_OUTPUT_ROOT`) containing the paper, an
execution summary, a submission-readiness file, and pipeline-state artifacts.

## Commands

```bash
# Setup (creates the `godsgate` conda env with blast/hmmer/mafft/clustalo/diamond/pandoc + installs the package)
conda env create -f environment.yml
conda activate godsgate
python3 -m bioagent.cli init        # starter config + local dirs   (or: make setup)
python3 -m bioagent.cli doctor      # validate config, workflow, and local toolchain

# Run a paper end to end
make run-example                    # or:
bioagent research-paper "<topic>" --agent hermes --config configs/system.toml --workflow configs/hermes_research_paper_workflow.yaml

# Serve API + frontend / Hermes inference bridge
make serve                          # bioagent serve ...
bioagent serve-hermes               # Hermes inference bridge (needs GODSGATE_HERMES_BRIDGE_TOKEN)

# Tests
make test                           # or: python3 -m pytest tests
make test-fast                      # excludes integration and slow end-to-end workflow tests
make lint                           # Ruff high-confidence error/unused-code rules
make typecheck                      # scoped mypy report
make coverage                       # fast-suite branch coverage report
make lock                           # regenerate requirements.lock + requirements-dev.lock
python3 -m pytest tests/test_controller_workflow.py     # single file

# Inspect / package existing runs
bioagent inspect-run <run_dir>      # also: validate-run, verify-run, paper-from-run, package-run
bioagent capability-matrix          # local + Galaxy capability readiness
python3 scripts/audit_godsgate_runs.py --root outputs --root debug_loops

# Guarded Galaxy curation (never auto-run; promotion is deliberate)
bioagent galaxy-workflows list|validate|discover|promote
bioagent galaxy-tools list|validate|sources|promote|disable
bioagent galaxy-sources list|refresh|diff|apply        # refresh → diff → apply, applied offline

# Local sequence databases
bioagent datasets blast|diamond|pfam
```

## Environment variables

| Var | Purpose |
|---|---|
| `OLLAMA_BASE_URL` | Local Ollama endpoint powering Hermes (default `http://127.0.0.1:11434`) |
| `OLLAMA_MODEL` | Local model id for Hermes (e.g. `qwen2.5:14b-instruct`) |
| `GODSGATE_OUTPUT_ROOT` | Run-output root (default `outputs`) |
| `GODSGATE_GALAXY_BASE_API_KEY` | Galaxy API key — optional, only for Galaxy-backed execution |
| `GODSGATE_NCBI_API_KEY` | NCBI API key — optional, raises retrieval rate limits |
| `GODSGATE_HERMES_BRIDGE_TOKEN` | Auth token for the Hermes inference bridge |

Never bake keys into `configs/*.toml`; supply them via these env vars (see `.env.example`).

## Where state lives

All gitignored and disposable — safe to delete to reset local state:

| Path | Contents |
|---|---|
| `outputs/` (`GODSGATE_OUTPUT_ROOT`) | Per-run directories: paper, execution summary, submission-readiness, pipeline state |
| `debug_loops/` | Debug-loop artifacts (`bioagent summarize-debug-loop`) |
| `data/blast`, `data/diamond` | Local BLAST/DIAMOND databases |

Committed and curated (not disposable): `configs/system.toml`, the workflow YAMLs, and the trusted
registries `configs/galaxy_workflows.toml`, `configs/galaxy_tools.toml`,
`configs/galaxy_trusted_sources.toml`.

## What NOT to do

- **Don't weaken or bypass the honest preprint gate** to force a manuscript from thin evidence. A
  `# Preprint Readiness Blocked` result on sparse evidence is the intended behavior.
- **Don't auto-run untrusted Galaxy workflows or tools.** Everything runs from the trusted registries;
  discovery proposes candidates and writes review artifacts — promotion into a registry is a
  deliberate, separate step.
- **Don't apply trusted-source catalog changes unreviewed.** Follow `galaxy-sources refresh → diff →
  apply`; `apply` is offline and intentional.
- **Don't emit claims the evidence graph can't support**, and don't skip citation verification.
- **Don't add a third agent runtime ad hoc.** Supported runtimes are Hermes (default) and OpenClaw,
  both dispatched in `controller.agent_adapter`.
- **Don't commit run artifacts or local databases** (`outputs/`, `debug_loops/`, `data/`). They're
  gitignored on purpose.
- **Don't bake secrets into configs.** Use the `GODSGATE_*` / `OLLAMA_*` env vars.

## Where to look next

| For | Read |
|---|---|
| Current branch state & priorities | `docs/codex-next-steps.md` |
| Project overview & quick start | `README.md` |
| Executor / safety contract | `AGENTS.md` |
| Run/blocker audits | `docs/run-audit.md`, `docs/run-audit.json` |
| Galaxy capability plan | `docs/superpowers/plans/` |
