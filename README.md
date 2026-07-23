# Godsgate

`Godsgate` is a workflow-driven research-paper system for biology and bioinformatics. Hermes is the orchestrator and all model inference and scientific-tool execution runs through hosted APIs. Godsgate performs orchestration, validation, parsing, caching, and artifact storage locally; it never loads model weights or runs scientific binaries in production.

It is designed around your target stack:

- `Hermes` as the primary default agent runtime
- `OpenClaw` as an alternate supported agent runtime
- an external Hermes inference service for manuscript intent classification and structured model-assisted tasks
- authenticated Galaxy execution through `https://usegalaxy.org`, with exact tool contracts and a trusted workflow registry
- guarded public dataset discovery/staging for Galaxy-backed pipelines when local input files are not supplied
- hosted model providers (Biohub and NVIDIA) plus an authenticated Modal gateway for models without stable vendor APIs

The repository gives you:

- a Python pipeline controller and workflow executor for end-to-end runs
- a routed database layer covering the phase 1-4 connector roadmap
- a tool registry shaped for agent use
- retrieval wrappers for `NCBI`, `Ensembl`, and `UniProt`, plus local mirror support
- preprocessing, adaptive homology search orchestration, hit analysis, alignment follow-up, and function inference
- evidence, claim, citation, contradiction, and evidence-graph artifact generation
- manuscript drafting, style rewrite, supplement generation, and run-state persistence
- validation and export packaging for manuscript runs
- Hermes-first defaults plus OpenClaw and Hermes workflow configs, runtimes, and system prompts

## Project Layout

```text
bioagent/
  agent/          Agent prompt + backend adapters for OpenClaw and Hermes
  galaxy_workflows/ Trusted Galaxy workflow registry loading, validation, and promotion
  integrations/   Hosted-provider clients and remote execution contracts
  pipeline/       Domain logic for parsing, preprocessing, search, alignment, analysis, inference, reporting
  tools/          Agent-callable tool registry
configs/          Example TOML config + OpenClaw/Hermes workflows
docs/             Build workflow notes
prompts/          System prompt for the autonomous agent
```

## Quick Start

Hermes is the default runtime for new configs and starter flows. Readiness depends on hosted credentials, provider licenses, live endpoint probes, and exact Galaxy contracts—not installed local models or scientific tools.

Create the reproducible orchestration environment:

```bash
conda env create -f environment.yml
conda activate godsgate
```

1. Initialize the workspace:

```bash
python3 -m bioagent.cli init
```

2. Start the local console and use the Provider Setup dialog that opens on a fresh configuration:

```bash
make serve
```

Open <http://127.0.0.1:8080/app> if the browser is not already there. Select
the hosted tools you want and approve the fixed setup actions. Modal launches
its official browser authentication and deploys the gateway automatically;
Hermes bridge setup generates local bridge authentication, installs a portable
user service, and starts it. Galaxy, Biohub, NVIDIA, NCBI, and OpenAlex require
keys from their official pages, so the dialog opens the right page and provides
a masked input. Paste the key there and press Enter. Biohub setup also installs
its pinned hosted-client environment after consent; no provider model weights
are run locally.

Keys are atomically stored in
`~/.config/godsgate/hosted-services.env` with mode `0600`, never returned to the
browser, and automatically loaded on later Godsgate starts. Provider
authentication does not mark an undeployed Modal model worker as ready.

3. Run a hosted analysis:

```bash
python3 -m bioagent.cli run "TP53" --config configs/system.toml
```

You can also pass a FASTA string or a raw nucleotide/protein sequence.

For the research-paper workflow, user intent now drives routing more explicitly:

```bash
python3 -m bioagent.cli research-paper "Tomato root RNA-seq differential expression" \
  --pipeline-mode always \
  --research-mode always
```

Use `--pipeline-mode always|auto|never` to control computational routing and `--research-mode always|auto|never` to control literature/evidence gathering.

When a Galaxy-backed pipeline needs files and none are supplied, Hermes asks Godsgate to search and stage public data first. Input files may be staged locally, but all scientific execution remains hosted.

Useful support commands:

```bash
python3 -m bioagent.cli quickstart --config configs/system.toml
python3 -m bioagent.cli show-agent-manifest --agent hermes --config configs/system.toml
python3 -m bioagent.cli show-tools --config configs/system.toml
python3 -m bioagent.cli galaxy-workflows list --config configs/system.toml
python3 -m bioagent.cli inspect-run outputs/<run-id>
python3 -m bioagent.cli validate-run outputs/<run-id>
```

The web API defaults to `127.0.0.1` and needs no token for local use. To bind it to a non-loopback address, set a bearer token first; Godsgate refuses an unauthenticated remote bind:

```bash
export GODSGATE_API_TOKEN="replace-with-a-long-random-token"
python3 -m bioagent.cli serve --host 0.0.0.0 --config configs/system.toml
```

API clients must then send `Authorization: Bearer <token>` on every `/v1/*` request. Static frontend files remain public, but the current frontend does not provide a token-entry flow, so authenticated remote use requires an API client or reverse proxy that supplies the header.

Contributor quality commands:

```bash
make test-fast   # excludes end-to-end, external-tool, and slow workflow tests
make test        # complete suite
make lint        # enforced high-confidence Ruff checks
make typecheck   # clean initial mypy gate for config and Hermes bridge boundaries
make coverage    # fast-suite branch coverage; enforces the measured 70% baseline
make lock        # regenerate runtime and development Python lockfiles
```

Commit both `requirements.lock` and `requirements-dev.lock` whenever Python dependency declarations change.

## What Works Now

- input parsing for gene symbols, accession IDs, FASTA, and raw sequences
- sequence typing and validation
- routed connector selection for database evidence across gene, sequence, protein, pathway, orthology, interaction, ncRNA, and browser tasks
- public dataset acquisition for Galaxy input contracts from direct URLs and supported archive/accession hints, with placeholder records rejected as pipeline data
- public dataset URL staging blocks private, loopback, link-local, reserved, and unsafe redirect destinations; web API requests cannot stage `file://` paths
- public API retrieval with optional local caching
- remote retrieval across NCBI, Ensembl, UniProt, and other supported providers
- Galaxy-backed BLASTN/P/X/TBLASTN with exact versioned contracts
- workflow-driven homology search plans loaded from YAML
- relaxed-hit fallback when strict filters return no strong evidence
- hit filtering, ranking, and heuristic classification
- hosted InterProScan/Pfam domain annotation
- Galaxy MAFFT alignment follow-up on low-confidence runs; Clustal Omega blocks until an exact hosted contract exists
- heuristic function inference for low-level sequence runs, with Hermes service refinement when available
- BioBlend-first Galaxy execution, trusted workflow-registry selection, dynamic published-workflow discovery, and domain-routed server selection for supported external analysis routes when configured
- Galaxy workflow submission waits for terminal success before output download and blocks failed or timed-out invocations honestly
- multi-result literature source collection with DOI/accession/title deduplication, source diagnostics, source summaries, claims matrix, citation map, contradictions, and evidence graph artifacts
- Markdown + HTML manuscript compilation with optional DOCX/PDF conversion through `pandoc`
- validation artifacts including unsupported claims, citation errors, and reproducibility checks
- frontend/API surfaces for provider onboarding and reviewing runs, artifacts, sources, claims, citations, contradictions, and evidence graph inspection through the local backend
- automatic config creation, setup validation, and quickstart guidance
- Hermes-first execution by default, with explicit `OpenClaw` and `Hermes` runtime selection still supported

## Core Run Outputs

Each research-paper run now centers on these local artifacts:

- `final_research_paper.md`, `final_research_paper.html`, and optional `docx`/`pdf`
- `evidence/sources.json`
- `evidence/source_diagnostics.json`
- `evidence/source_summaries.json`
- `evidence/claims_matrix.json` and `.csv`
- `evidence/citation_map.json`
- `evidence/contradictions.json`
- `evidence/evidence_graph.json`
- `quality_checks/final_validation_report.md`
- `quality_checks/paper_score.json`
- `quality_checks/unsupported_claims.json`
- `quality_checks/citation_errors.json`
- `quality_checks/reproducibility_check.json`

## What You Need To Connect

- a reachable Hermes bridge configured in `[hermes]`; Hermes itself uses hosted inference
- `pandoc` for DOCX/PDF export
- one or more Galaxy API keys in `galaxy_servers.<name>` for hosted scientific-tool execution, or `GODSGATE_GALAXY_BASE_API_KEY` for the base `usegalaxy.org` profile
- Biohub, NVIDIA, or Modal credentials for the hosted model operations you intend to use; follow [`docs/hosted-provider-runbook.md`](docs/hosted-provider-runbook.md)
- subtype-specific runtime inputs for dynamic Galaxy runs:
  - `--count-matrix` and `--sample-sheet` for bulk RNA-seq and single-cell matrix workflows
  - `--taxonomy-table` for microbiology taxonomy-table workflows
  - `--assembly-fasta` for biodiversity assembly/annotation workflows
  - `--image-input` for imaging workflows
  - repeated `--galaxy-input role=/absolute/path` for generic dynamic Galaxy workflow execution
- optional public-data hints for auto-acquisition when those files are missing:
  - `--data-accession GSE...`, `--data-accession SRR...`, `--data-accession E-MTAB-...`
  - `--data-url https://...` or another direct supported public data URL
  - `--no-auto-data` to disable public-data acquisition for a run
- a trusted Galaxy workflow registry in `configs/galaxy_workflows.toml`; use `galaxy-workflows discover`, review candidates, then `galaxy-workflows promote` to approve legitimate workflows for future auto-runs
- optional legacy fallback workflow mappings in `workflow_mappings.<analysis_type>`; real workflow IDs are treated as trusted compatibility entries, while empty or placeholder IDs remain unconfigured
- your exact Hermes or OpenClaw workflow schema if it differs from the example manifests in `configs/`

### Public and hosted model lookups

The public lookup routes do not require API keys:

- **AlphaFold DB** is enabled by default and sends the requested UniProt accession to the public AlphaFold DB API. It returns a validated precomputed PDB/mmCIF artifact; it does not run a local model.
- **ESM Atlas** is disabled by default. Set `[esm_atlas].enabled = true` for best-effort lookup of an `MGYP...` identifier. The identifier is sent to the public ESM Atlas API. This shared, rate-limited service is not used as a required execution backend or bulk folding service.

**AlphaMissense** uses the managed Modal gateway. The indexed dataset and worker
remain remote; the Godsgate host never downloads the full prediction table.

Inspect lookup and hosted-provider readiness with:

```bash
python3 -m bioagent.cli doctor --config configs/system.toml
python3 -m bioagent.cli capability-matrix --config configs/system.toml --json
```

AlphaFold DB, ESM Atlas, and AlphaMissense fail closed when their hosted services are unavailable; they do not fabricate structures or reinterpret provider failures as missing predictions.

### Hosted AI model tools

Create the reproducible lightweight provider-client environment:

```bash
make setup-hosted
# Equivalent reproducible install:
uv venv --python 3.12 .venv-hosted --allow-existing
uv pip sync --python .venv-hosted/bin/python requirements-hosted-models.lock
uv pip install --python .venv-hosted/bin/python --no-deps -e .
```

The lock contains no model runtime. Biohub and NVIDIA use direct HTTPS clients;
ESM, PyTorch, CUDA, weights, and model repositories are not installed locally.
Galaxy's `bioblend` client is a core dependency, and BioLib is intentionally absent.

Modal is a separate opt-in deployment environment. Users who want Modal-backed
models run one command:

```bash
make setup-modal
```

That target installs the locked Modal tooling, opens Modal's browser login when
needed, creates or reuses the `prod` environment, deploys the authenticated
gateway, creates and scopes a runtime proxy token, and writes the gateway URL
and proxy-token pair to `~/.config/godsgate/hosted-services.env` with mode 600.
Modal deployment credentials remain in Modal's own CLI profile. Re-running the
target reuses the existing runtime token; deliberate rotation is available via
`.venv-modal/bin/python -m bioagent.cli setup-modal --modal-bin
.venv-modal/bin/modal --rotate-proxy-token`.

Worker images and cloud assets are then managed with `make
deploy-model-workers`, `make bootstrap-model-workers`, and `make
smoke-model-workers`. License-gated datasets or weights require their exact
gate name; Godsgate never treats general Modal consent as acceptance of a model
or dataset license.

The supported hosted model tools use two credentials:

- `GODSGATE_BIOHUB_API_TOKEN` for ESM C embeddings and ESMFold2 structure prediction at Biohub.
- `GODSGATE_NGC_API_KEY` for hosted NVIDIA Boltz-2 and OpenFold3 NIM requests.

Evo2 genomic scoring remains blocked because NVIDIA's documented generation/forward APIs do not define the variant score Godsgate's interface promises. DeepLoc 2.1 is routed through the managed model gateway but remains blocked until that remote worker is deployed. Godsgate will not silently substitute a biologically different tool for either operation.

## Remote-only production contract

Godsgate keeps orchestration, validation, parsing, caching, document compilation,
and artifact storage on the host. Model inference and scientific-tool execution
must occur at Biohub, NVIDIA, Galaxy, another documented public API, or
the authenticated Modal gateway. A provider outage produces a typed blocker and
never selects a local model or scientific binary.

Run the safe live readiness probes with:

```bash
.venv-hosted/bin/python -m bioagent.cli doctor --config configs/system.toml --hosted --json \
  --env-file "$HOME/.config/godsgate/hosted-services.env"
```

See the [exhaustive hosted-tool ledger](docs/tool-availability-audit.md) for the
current live state and the [provider runbook](docs/hosted-provider-runbook.md) for
account, license, deployment, and credential steps.
