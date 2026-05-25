# Galaxy Integration

Godsgate targets one Galaxy host: `https://usegalaxy.org`. Domain-specific work still uses dynamic workflow discovery and configured mappings, but all Galaxy-capable branches route through the single `base` server profile.

## Supported architecture

- API-first workflow discovery, submission, polling, and artifact download
- BioBlend-first automation with HTTP fallback during migration
- dynamic selection of published/importable workflows when metadata and confidence are strong enough
- configured workflow mappings used as stable fallbacks and output-role hints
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
workflow_mappings = { bulk_rnaseq_count_matrix = { workflow_id = "bulk_rnaseq_count_matrix", selection_keywords = ["bulk rna-seq", "differential expression", "count matrix", "deseq"], preferred_workflow_names = [], minimum_selection_confidence = 0.7, input_roles = { count_matrix = "count_matrix", sample_sheet = "sample_sheet" }, output_roles = { qc_summary = "qc_summary", differential_expression = "differential_expression", enrichment = "enrichment", contrasts = "contrasts" } } }
dynamic_workflow_discovery = true
minimum_workflow_metadata_score = 0.6
minimum_workflow_confidence = 0.7
browser_fallback = true
```

The legacy `[galaxy]` section is still loaded as a compatibility fallback into `galaxy_servers.base`.

## Routing

Godsgate routes all Galaxy-suitable work to `base`:

- bulk RNA-seq, single-cell, microbiology, biodiversity-genomics, imaging, and generic Galaxy workflows all use `https://usegalaxy.org`
- project classification still chooses the analysis subtype and input contract
- explicit `--galaxy-server base` is accepted; any non-base override is rejected

Do not configure `singlecell.usegalaxy.org`, `microbiology.usegalaxy.org`, `biodiversity-genomics.usegalaxy.org`, or `imaging.usegalaxy.org` as Godsgate server profiles.

## Dynamic execution model

For Galaxy-backed work, Godsgate now follows this flow:

1. choose the `base` Galaxy server
2. validate the subtype-specific input contract
3. discover published or importable workflows on that server
4. filter and heuristic-score candidates by domain, input contract, and metadata completeness
5. let Hermes rerank the shortlist when Hermes is available
6. auto-run only when the selected workflow clears metadata, confidence, input-mapping, and output-mapping guardrails
7. otherwise fall back to the configured `workflow_mappings.<analysis_type>.workflow_id`
8. if neither path is safe, block with structured diagnostics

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

- discover candidate workflows on the target Galaxy server
- heuristic pre-score and shortlist them
- let Hermes choose from that shortlist when Hermes is available and confident
- fall back to the configured `workflow_id` on any uncertainty

The same selection model is used for the other dynamic Galaxy subtypes, with domain-specific scoring and role-mapping expectations.

## Artifacts

Galaxy-backed runs write:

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
