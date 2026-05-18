# Galaxy Integration

Godsgate supports a registry of Galaxy server profiles and can route projects to a domain workbench automatically.

## Supported architecture

- API-first submission, polling, and artifact download
- BioBlend-first automation with HTTP fallback during migration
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
browser_fallback = true

[galaxy_servers.singlecell]
enabled = true
url = "https://singlecell.usegalaxy.org"
api_key = "..."
history_name_prefix = "godsgate"
domains = ["single_cell_rnaseq", "spatial_omics", "cell_clustering", "marker_gene_analysis"]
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
- selected `server_name`, `server_url`, and tool identifiers in Galaxy job metadata
- downloaded artifacts under the configured Galaxy download directory
