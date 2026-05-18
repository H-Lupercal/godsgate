# Galaxy Integration

Godsgate supports a registry of Galaxy server profiles and can route projects to a domain workbench automatically. The primary operating mode is now dynamic workflow discovery with guardrails, with configured mappings kept as a conservative fallback.

## Supported architecture

- API-first workflow discovery, submission, polling, and artifact download
- BioBlend-first automation with HTTP fallback during migration
- dynamic selection of published/importable workflows when metadata and confidence are strong enough
- configured workflow mappings used as stable fallbacks and output-role hints
- browser fallback reserved for gaps in API coverage
- Galaxy is used through Hermes-orchestrated Godsgate workflows, not as a separate manual path

## Config

Set `default_galaxy_server` and one or more `[galaxy_servers.<name>]` sections in `configs/system.toml`:

```toml
default_galaxy_server = "base"

[galaxy_servers.base]
enabled = true
url = "https://usegalaxy.org"
api_key = "..."
history_name_prefix = "godsgate"
domains = ["general_genomics", "rnaseq", "variant_calling", "basic_workflows"]
workflow_mappings = { bulk_rnaseq_count_matrix = { workflow_id = "bulk_rnaseq_count_matrix", selection_keywords = ["bulk rna-seq", "differential expression", "count matrix", "deseq"], preferred_workflow_names = [], minimum_selection_confidence = 0.7, input_roles = { count_matrix = "count_matrix", sample_sheet = "sample_sheet" }, output_roles = { qc_summary = "qc_summary", differential_expression = "differential_expression", enrichment = "enrichment", contrasts = "contrasts" } } }
dynamic_workflow_discovery = true
minimum_workflow_metadata_score = 0.6
minimum_workflow_confidence = 0.7
browser_fallback = true

[galaxy_servers.singlecell]
enabled = true
url = "https://singlecell.usegalaxy.org"
api_key = "..."
history_name_prefix = "godsgate"
domains = ["single_cell_rnaseq", "spatial_omics", "cell_clustering", "marker_gene_analysis"]
workflow_mappings = { singlecell_count_matrix = { workflow_id = "", selection_keywords = ["single cell", "scrna", "clustering", "marker genes"], preferred_workflow_names = [], minimum_selection_confidence = 0.75, input_roles = { count_matrix = "count_matrix", sample_sheet = "sample_sheet" }, output_roles = { qc_summary = "qc_summary", clusters = "clusters", marker_genes = "marker_genes" } } }
dynamic_workflow_discovery = true
browser_fallback = true
```

The legacy `[galaxy]` section is still loaded as a compatibility fallback.

## Routing

Godsgate routes Galaxy-suitable work to these default profiles:

- `singlecell` for single-cell and spatial omics
- `microbiology` for microbiome, metagenomics, taxonomy, and isolate workflows
- `biodiversity_genomics` for genome assembly, annotation, and non-model organism work
- `imaging` for microscopy, segmentation, and bioimage analysis
- `base` for general genomics and everything else Galaxy-suitable

Use `--galaxy-server <name>` to override the automatic choice.

## Dynamic execution model

For Galaxy-backed work, Godsgate now follows this flow:

1. choose the target Galaxy server from project classification or `--galaxy-server`
2. validate the subtype-specific input contract
3. discover published or importable workflows on that server
4. filter and heuristic-score candidates by domain, input contract, and metadata completeness
5. let Hermes rerank the shortlist when Hermes is available
6. auto-run only when the selected workflow clears metadata, confidence, input-mapping, and output-mapping guardrails
7. otherwise fall back to the configured `workflow_mappings.<analysis_type>.workflow_id`
8. if neither path is safe, block with structured diagnostics

Doctor checks now report both API reachability and workflow catalog readiness per configured server.

## Supported dynamic input contracts

The first dynamic execution classes are:

- `base`: `bulk_rnaseq_count_matrix`, `generic_galaxy_workflow`
- `singlecell`: `singlecell_count_matrix`
- `microbiology`: `microbiology_taxonomy_table`
- `biodiversity_genomics`: `biodiversity_assembly_annotation`
- `imaging`: `imaging_segmentation`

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

The `base` Galaxy server profile is the default route for this branch unless `--galaxy-server` overrides it.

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
- downloaded artifacts under the configured Galaxy download directory
