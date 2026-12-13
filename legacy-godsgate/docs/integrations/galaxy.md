# Galaxy Integration

Godsgate targets one Galaxy host: `https://usegalaxy.org`. Domain-specific work still uses dynamic workflow discovery and configured mappings, but all Galaxy-capable branches route through the single `base` server profile.

The registry design is grounded in Galaxy's workflow model: workflows are reusable batch analyses that can be shared, published, imported, and executed through the API. Godsgate therefore treats an analysis subtype such as `bulk_rnaseq_count_matrix` as a local contract, not a Galaxy workflow id. The registry maps that contract to a real account-visible or trusted importable workflow id, records whether inputs are addressed by `name`, `step_id`, or `step_index`, and validates workflow metadata such as inputs, outputs, steps, tags, and missing tools before auto-run.

Upstream grounding:

- Galaxy advanced workflow guide: https://galaxyproject.org/learn/advanced-workflow/
- Galaxy workflow API implementation notes: https://docs.galaxyproject.org/en/release_19.09/_modules/galaxy/webapps/galaxy/api/workflows.html
- BioBlend invocation support for `inputs_by`: https://bioblend.readthedocs.io/en/latest/_modules/bioblend/galaxy/invocations.html
- Galaxy workflow format metadata: https://galaxyproject.github.io/gxformat2/v19_09.html

## Supported architecture

- API-first workflow discovery, submission, polling, and artifact download
- BioBlend-first automation with HTTP fallback during migration
- trusted registry selection before dynamic discovery or import of published/importable workflows
- public dataset discovery and staging before Galaxy submission when required input files are missing
- configured workflow mappings used only as legacy compatibility hints when the workflow ID is real on Galaxy
- browser fallback reserved for gaps in API coverage
- Galaxy is used through Hermes-orchestrated Godsgate workflows, not as a separate manual path

## Config

Set `default_galaxy_server` and `[galaxy_servers.base]` in `configs/system.toml`:

```toml
default_galaxy_server = "base"

[galaxy_servers.base]
enabled = true
url = "https://usegalaxy.org"
api_key = "..."
history_name_prefix = "godsgate"
domains = ["general_genomics", "rnaseq", "variant_calling", "basic_workflows", "single_cell_rnaseq", "microbiome", "genome_assembly", "microscopy"]
workflow_mappings = { bulk_rnaseq_count_matrix = { workflow_id = "", selection_keywords = ["bulk rna-seq", "differential expression", "count matrix", "deseq"], preferred_workflow_names = [], minimum_selection_confidence = 0.7, input_roles = { count_matrix = "count_matrix", sample_sheet = "sample_sheet" }, output_roles = { qc_summary = "qc_summary", differential_expression = "differential_expression", enrichment = "enrichment", contrasts = "contrasts" } } }
dynamic_workflow_discovery = true
minimum_workflow_metadata_score = 0.6
minimum_workflow_confidence = 0.7
workflow_timeout_seconds = 3600
browser_fallback = true

[galaxy_workflow_registry]
workflow_registry_path = "configs/galaxy_workflows.toml"
allow_trusted_imports = true
review_required_for_untrusted = true
minimum_registry_confidence = 0.80
```

Set `workflow_id` only to an actual account-visible Galaxy workflow id. Leave it blank to rely on guarded dynamic discovery; placeholder ids such as `bulk_rnaseq_count_matrix` are treated as unconfigured.

Trusted workflows should live in `configs/galaxy_workflows.toml`, not in secret-heavy `configs/system.toml`:

```toml
[workflows.bulk_rnaseq_deseq2]
server_name = "base"
workflow_id = "real-galaxy-workflow-id"
source_type = "account"
status = "trusted"
analysis_subtypes = ["bulk_rnaseq_count_matrix"]
inputs_by = "step_id"
input_roles = { count_matrix = "0", sample_sheet = "1" }
output_roles = { qc_summary = "qc_summary", differential_expression = "de_results", enrichment = "enrichment", contrasts = "contrasts" }
selection_keywords = ["bulk rna-seq", "count matrix", "deseq", "differential expression"]
description = "Trusted bulk RNA-seq workflow from count matrix and sample sheet."
```

The legacy `[galaxy]` section is still loaded as a compatibility fallback into `galaxy_servers.base`.

For local secrets, prefer an environment override instead of committing keys:

```bash
GODSGATE_GALAXY_BASE_API_KEY=...
```

Tracked config files should keep `api_key = ""`. If an API key was ever committed, rotate it in Galaxy and replace local use with the environment override above.

## Routing

Godsgate routes all Galaxy-suitable work to `base`:

- bulk RNA-seq, single-cell, microbiology, biodiversity-genomics, imaging, and generic Galaxy workflows all use `https://usegalaxy.org`
- project classification still chooses the analysis subtype and input contract
- explicit `--galaxy-server base` is accepted; any non-base override is rejected

Do not configure `singlecell.usegalaxy.org`, `microbiology.usegalaxy.org`, `biodiversity-genomics.usegalaxy.org`, or `imaging.usegalaxy.org` as Godsgate server profiles.

## Dynamic execution model

For Galaxy-backed work, Godsgate now follows this flow:

1. choose the `base` Galaxy server
2. validate the subtype-specific input contract when files are supplied
3. when files are missing and auto-data is enabled, discover public dataset candidates, reject placeholder sources, and stage the best candidate into the contract
4. resolve trusted workflows from `configs/galaxy_workflows.toml` plus real legacy mappings
5. if no trusted entry matches, discover account-visible and published/importable workflows
6. filter and heuristic-score candidates by domain, input contract, and metadata completeness
7. let Hermes rerank the shortlist when Hermes is available
8. auto-run only when a trusted workflow clears existence/importability, input-mapping, and output-mapping guardrails
9. write `workflow_review_required` diagnostics for plausible but untrusted candidates so an operator can promote them
10. import a trusted published workflow when it is not already visible in the Galaxy account
11. wait for terminal Galaxy success before downloading outputs
12. otherwise block with structured diagnostics

Doctor checks now report API reachability and workflow catalog readiness for `galaxy.base` only.

## Supported dynamic input contracts

The first dynamic execution classes are:

- `bulk_rnaseq_count_matrix`
- `singlecell_count_matrix`
- `microbiology_taxonomy_table`
- `biodiversity_assembly_annotation`
- `imaging_segmentation`
- `generic_galaxy_workflow`

CLI/runtime inputs for those contracts are:

- `--count-matrix` and `--sample-sheet` for bulk RNA-seq and single-cell matrix-style runs
- `--taxonomy-table` for microbiology/metagenomics taxonomy-table workflows
- `--assembly-fasta` for biodiversity assembly/annotation workflows
- `--image-input` for imaging workflows
- repeated `--galaxy-input role=/absolute/path` for generic dynamic Galaxy execution

If these files are omitted, Godsgate attempts public-data acquisition by default. Hints are optional:

```bash
python -m bioagent.cli research-paper "tomato root RNA-seq drought stress analysis" \
  --pipeline-mode always \
  --data-accession GSE12345

python -m bioagent.cli research-paper "run differential expression from this public count matrix" \
  --pipeline-mode always \
  --data-url https://example.org/counts.tsv
```

Use `--no-auto-data` to disable this and require explicit local files.

## Bulk RNA-seq v1

Godsgate now has a first executable non-sequence branch for bulk RNA-seq from:

- a count matrix
- a sample sheet with sample and condition columns
- an optional `--contrasts` override such as `treated:control`

Use it through `research-paper`:

```bash
python -m bioagent.cli research-paper "tomato root RNA-seq drought stress analysis" \
  --count-matrix path/to/counts.tsv \
  --sample-sheet path/to/samples.tsv \
  --contrasts stress:control
```

The `base` Galaxy server profile is the only route for this branch.

Workflow selection uses a Hermes-first path:

- prefer trusted registry entries on the target Galaxy server
- discover candidate workflows when no trusted entry matches
- heuristic pre-score and shortlist them
- let Hermes choose from that shortlist when Hermes is available and confident
- require review/promotion before untrusted discovered workflows can auto-run
- fall back to legacy configured `workflow_id` only when that workflow exists on Galaxy

Useful registry commands:

```bash
python3 -m bioagent.cli galaxy-workflows list
python3 -m bioagent.cli galaxy-workflows validate
python3 -m bioagent.cli galaxy-workflows discover --analysis-subtype bulk_rnaseq_count_matrix
python3 -m bioagent.cli galaxy-workflows promote --candidate-id <workflow-id> --analysis-subtype bulk_rnaseq_count_matrix
```

The same selection model is used for the other dynamic Galaxy subtypes, with domain-specific scoring and role-mapping expectations.

## Artifacts

Galaxy-backed runs write:

- `analysis/data_acquisition/candidates.json`
- `analysis/data_acquisition/selected_candidate.json`
- `analysis/data_acquisition/staged_contract.json`
- `analysis/data_acquisition/downloads.json`
- `analysis/galaxy_workflows/candidates.json`
- `analysis/galaxy_workflows/selected_workflow.json`
- `analysis/galaxy_workflows/registry_validation.json`
- `analysis/galaxy_workflows/workflow_review_required.json` when a plausible untrusted workflow needs operator promotion
- `analysis/galaxy_jobs.json`
- `analysis/workflow_decisions.json`
- `analysis/execution_summary.json`
- `analysis/qc_summary.json`
- `analysis/differential_expression.json`
- `analysis/enrichment.json`
- `analysis/contrasts.json`
- `analysis/methods_provenance.json`
- `analysis/dynamic_galaxy_output_manifest.json` for dynamic non-bulk runs
- selected `server_name`, `server_url`, and tool identifiers in Galaxy job metadata
- `workflow_selection_mode`, `workflow_selection_confidence`, `workflow_selection_reason`, `workflow_candidates_considered`, `fallback_reason`, `input_role_mapping`, and `output_role_mapping` in execution metadata
- static `workflow_availability` for configured Galaxy workflow mappings in `environment/capability_status.json`
- downloaded artifacts under the configured Galaxy download directory
