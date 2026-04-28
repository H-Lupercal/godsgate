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

The agent-facing surface is the tool registry in `bioagent/tools/registry.py`, and the runtime-facing surface is the workflow executor in `bioagent/workflow/`, which now drives both OpenClaw and Hermes behavior from configuration.
