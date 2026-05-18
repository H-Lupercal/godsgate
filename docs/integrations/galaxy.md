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

## Artifacts

Galaxy-backed runs write:

- `analysis/galaxy_jobs.json`
- `analysis/workflow_decisions.json`
- `analysis/execution_summary.json`
- selected `server_name`, `server_url`, and tool identifiers in Galaxy job metadata
- downloaded artifacts under the configured Galaxy download directory
