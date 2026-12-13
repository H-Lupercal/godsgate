# Workflow Notes

This scaffold implements the pipeline as a workflow loaded from YAML and executed by the selected agent runtime:

1. `input_parser` classifies and validates the user input.
2. `controller` resolves sequence data using local mirrors first and remote retrieval wrappers second when configured.
3. `preprocessing` computes GC content, ORFs, and a translated protein when applicable.
4. `homology` executes the search plan declared in the workflow and runs BLAST variants in parallel when configured.
5. `branching_rules` can switch from strict hits to relaxed hits without changing Python code.
6. `domains` adds domain evidence through `hmmscan` or keyword heuristics.
7. `branching_rules` can inject alignment follow-up and hypothesis refinement before reporting.
8. `inference` merges heuristics with optional Ollama reasoning and can fold alignment evidence back into the hypothesis.
9. `reporting` writes Markdown, JSON, and run-state outputs.

For research-paper runs, the Hermes workflow extends this into a manuscript pipeline:

1. `build_research_plan` frames the paper question and output target.
2. `online_literature_search` and `online_database_search` collect literature and routed database evidence.
3. `source_quality_ranking` orders evidence by trust and task fit.
4. `evidence_extraction` writes `sources.json`, `source_summaries.json`, `database_raw_results.json`, and `route_plan.json`.
5. `claim_graph_creation` writes the claims matrix, citations, contradictions, citation map, and evidence graph.
6. `decide_if_pipeline_needed` gates optional sequence-level execution.
7. `figure_table_planning` creates workflow/evidence artifacts and summary tables.
8. `draft_sections` and `style_rewrite` build the manuscript in the selected style profile.
9. `citation_validation` and `claim_validation` emit manuscript quality checks and reproducibility artifacts.
10. `compile_final_paper`, `generate_supplement`, and `package_run` produce the final bundle.

The agent-facing surface is the tool registry in `bioagent/tools/registry.py`, and the runtime-facing surface is the workflow executor in `bioagent/workflow/`, which now drives both OpenClaw and Hermes behavior from configuration.
