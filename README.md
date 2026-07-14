# Godsgate

`Godsgate` is a workflow-driven, single-user local research-paper system for biology and bioinformatics. Hermes is the orchestrator, local Ollama/Qwen powers Hermes, and Hermes runs Godsgate workflows. Godsgate combines routed database access, literature evidence collection, optional local or Galaxy-backed sequence analysis, manuscript drafting, validation, and export packaging.

It is designed around your target stack:

- `Hermes` as the primary default agent runtime
- `OpenClaw` as an alternate supported agent runtime
- an external Hermes inference service for manuscript intent classification and structured model-assisted tasks
- optional Galaxy execution through `https://usegalaxy.org`, with a trusted workflow registry plus guarded discovery for supported analysis subtypes
- guarded public dataset discovery/staging for Galaxy-backed pipelines when local input files are not supplied
- local bioinformatics tools such as `BLAST+`, `MAFFT`, `Clustal Omega`, and optionally `HMMER`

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
  integrations/   External and local-tool wrappers
  pipeline/       Domain logic for parsing, preprocessing, search, alignment, analysis, inference, reporting
  tools/          Agent-callable tool registry
configs/          Example TOML config + OpenClaw/Hermes workflows
docs/             Build workflow notes
prompts/          System prompt for the autonomous agent
```

## Quick Start

Hermes is the default runtime for new configs and starter flows. Local success still depends on your config plus any required tools and datasets being installed.

1. Initialize the workspace:

```bash
python3 -m bioagent.cli init
```

2. Check what is ready locally:

```bash
python3 -m bioagent.cli doctor
```

3. Run a local analysis:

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

When a Galaxy-backed pipeline needs files and none are supplied, Hermes now asks Godsgate to search and stage public data first. Existing local files still take precedence; use `--no-auto-data` when you want missing files to block immediately.

Useful support commands:

```bash
python3 -m bioagent.cli quickstart --config configs/system.toml
python3 -m bioagent.cli show-agent-manifest --agent hermes --config configs/system.toml
python3 -m bioagent.cli show-tools --config configs/system.toml
python3 -m bioagent.cli galaxy-workflows list --config configs/system.toml
python3 -m bioagent.cli inspect-run outputs/<run-id>
python3 -m bioagent.cli validate-run outputs/<run-id>
```

## What Works Now

- input parsing for gene symbols, accession IDs, FASTA, and raw sequences
- sequence typing and validation
- routed connector selection for database evidence across gene, sequence, protein, pathway, orthology, interaction, ncRNA, and browser tasks
- public dataset acquisition for Galaxy input contracts from direct URLs and supported archive/accession hints, with placeholder records rejected as pipeline data
- local mirror retrieval with optional remote caching
- retrieval fallback order: `local mirror -> NCBI -> Ensembl -> UniProt`
- BLAST program selection with local execution first and NCBI remote BLAST fallback when local `nt`/`nr` are missing or seed-only
- workflow-driven homology search plans loaded from YAML
- relaxed-hit fallback when strict filters return no strong evidence
- hit filtering, ranking, and heuristic classification
- optional domain detection through `hmmscan` or keyword heuristics
- alignment follow-up on low-confidence runs
- heuristic function inference for low-level sequence runs, with Hermes service refinement when available
- BioBlend-first Galaxy execution, trusted workflow-registry selection, dynamic published-workflow discovery, and domain-routed server selection for supported external analysis routes when configured
- Galaxy workflow submission waits for terminal success before output download and blocks failed or timed-out invocations honestly
- multi-result literature source collection with DOI/accession/title deduplication, source diagnostics, source summaries, claims matrix, citation map, contradictions, and evidence graph artifacts
- Markdown + HTML manuscript compilation with optional DOCX/PDF conversion through `pandoc`
- validation artifacts including unsupported claims, citation errors, and reproducibility checks
- frontend/API surfaces for reviewing runs, artifacts, sources, claims, citations, contradictions, and evidence graph inspection through the local backend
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

## What You Need To Wire Locally

- BLAST+ binaries for sequence-search capabilities. Publication-grade local `nt` and `nr` mirrors are optional and very large; when you intentionally do not keep local mirrors, set `[blast] remote_mode = "always"` and use NCBI remote BLAST for `nt`/`nr`. The default `[blast] remote_mode = "fallback"` uses remote BLAST when local databases are missing, seed-only, or tiny.
- `hmmscan` + `Pfam-A.hmm` for domain annotation features
- `mafft` or `clustalo` for alignment follow-up
- a reachable Hermes inference service configured in `[hermes]`; paper-producing workflows require Hermes manuscript intent classification, while low-level sequence function inference can still degrade to explicitly labeled heuristics
- `pandoc` for DOCX/PDF export
- one or more Galaxy API keys in `galaxy_servers.<name>` for Galaxy-backed execution, or `GODSGATE_GALAXY_BASE_API_KEY` for the base `usegalaxy.org` profile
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

### Public and precomputed model lookups

These three lookup tools do not require API keys:

- **AlphaFold DB** is enabled by default and sends the requested UniProt accession to the public AlphaFold DB API. It returns a validated precomputed PDB/mmCIF artifact; it does not run a local model.
- **AlphaMissense** is fully local after setup. Download `AlphaMissense_aa_substitutions.tsv.gz` from `gs://dm_alphamissense/` (or the matching Google Cloud Storage HTTPS object), decompress it, set `[alphamissense].predictions_path`, and preferably set `dataset_version`. Godsgate builds a versioned sidecar index on first use and rebuilds it when the source identity changes. The distributed file currently embeds a CC-BY-NC-SA-4.0 notice even though the upstream repository describes CC BY 4.0; Godsgate uses the more restrictive default pending clarification. Outputs are predicted, human missense-only, and non-clinical.
- **ESM Atlas** is disabled by default. Set `[esm_atlas].enabled = true` for best-effort lookup of an `MGYP...` identifier. The identifier is sent to the public ESM Atlas API. This shared, rate-limited service is not used as a required execution backend or bulk folding service.

Inspect lookup readiness and AlphaMissense file/index metadata with:

```bash
python3 -m bioagent.cli doctor --config configs/system.toml
python3 -m bioagent.cli capability-matrix --config configs/system.toml --json
```

Offline, AlphaMissense continues to work from its local TSV and index. AlphaFold DB and ESM Atlas fail closed when their services are unavailable; they do not fabricate structures or silently reinterpret provider failures as a missing prediction.

### Optional hosted AI model tools

Install the provider SDKs only when you intend to use hosted models:

```bash
python -m pip install -r requirements-hosted-models.txt
```

The hosted tools use three credentials:

- `GODSGATE_BIOHUB_API_TOKEN` for ESM C embeddings and ESMFold2 structure prediction at Biohub.
- `GODSGATE_NGC_API_KEY` for hosted NVIDIA Boltz-2 and OpenFold3 NIM requests.
- `GODSGATE_BIOLIB_TOKEN` (or provider-native `BIOLIB_TOKEN`) for DeepTMHMM and SignalP 6 jobs on BioLib; `protein_features.license_accepted=true` is also required.

Evo2 genomic scoring remains blocked because NVIDIA's documented generation/forward APIs do not define the variant score Godsgate's interface promises. DeepLoc 2.1 also remains blocked because the configured DTU app is not published on BioLib. Godsgate will not silently substitute a biologically different tool for either operation.

## Notes On "Fully Local"

The orchestration, reasoning, state management, and tool execution are local. The frontend is primarily a review/dashboard layer over the local Godsgate API, while database retrieval wrappers are included for public sources and can prefer local mirrors or persist remote results into a local cache tree for lower-network or zero-network workflows.

Remote BLAST fallback is not fully local: it sends sequence queries to NCBI BLAST through the installed BLAST+ `-remote` mode and records `execution_backend: ncbi_remote_blast` in hit provenance.

The normal doctor command is intentionally fast and checks only that remote BLAST is configured and BLAST+ binaries are available. To prove that online `nt`/`nr` searches currently complete from this machine, run:

```bash
python3 -m bioagent.cli doctor --config configs/system.toml --deep-blast
```

Tiny or seed-style files under `data/blast/nt*` or `data/blast/nr*` are treated as smoke-test fixtures, not publication-ready mirrors. Tests create tiny BLAST databases in temporary directories instead of relying on committed runtime seed databases.
