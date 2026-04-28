# Local BioAgent

`Local BioAgent` is a workflow-driven, local-first scaffold for an autonomous bioinformatics reasoning system. It is designed around your target stack:

- `OpenClaw` for agent orchestration
- `Hermes` for agent orchestration
- `Ollama` for local reasoning
- local bioinformatics tools such as `BLAST+`, `MAFFT`, `Clustal Omega`, and optionally `HMMER`

The repository gives you:

- a Python pipeline controller and workflow executor for end-to-end runs
- a tool registry shaped for agent use
- retrieval wrappers for `NCBI`, `Ensembl`, and `UniProt`, plus local mirror support
- preprocessing, adaptive homology search orchestration, hit analysis, alignment follow-up, and function inference
- report generation and run-state persistence
- OpenClaw and Hermes workflow configs, runtimes, and system prompts

## Project Layout

```text
bioagent/
  agent/          Agent prompt + backend adapters for OpenClaw and Hermes
  integrations/   External and local-tool wrappers
  pipeline/       Domain logic for parsing, preprocessing, search, alignment, analysis, inference, reporting
  tools/          Agent-callable tool registry
configs/          Example TOML config + OpenClaw/Hermes workflows
docs/             Build workflow notes
prompts/          System prompt for the autonomous agent
```

## Quick Start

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
python3 -m bioagent.cli run "TP53" --agent openclaw --config configs/system.toml
```

You can also pass a FASTA string or a raw nucleotide/protein sequence.

Useful support commands:

```bash
python3 -m bioagent.cli quickstart --agent hermes --config configs/system.toml
python3 -m bioagent.cli show-agent-manifest --agent hermes --config configs/system.toml
python3 -m bioagent.cli show-tools --config configs/system.toml
```

## What Works Now

- input parsing for gene symbols, accession IDs, FASTA, and raw sequences
- sequence typing and validation
- local mirror retrieval with optional remote caching
- retrieval fallback order: `local mirror -> NCBI -> Ensembl -> UniProt`
- BLAST program selection and local execution wrappers
- workflow-driven homology search plans loaded from YAML
- relaxed-hit fallback when strict filters return no strong evidence
- hit filtering, ranking, and heuristic classification
- optional domain detection through `hmmscan` or keyword heuristics
- alignment follow-up on low-confidence runs
- heuristic function inference with optional Ollama refinement
- Markdown + JSON reports with persisted pipeline state
- automatic config creation, setup validation, and quickstart guidance
- agent-specific execution through `OpenClaw` and `Hermes`

## What You Need To Wire Locally

- local BLAST databases such as `nt` and `nr`
- optional `hmmscan` + `Pfam-A.hmm`
- optional `mafft` or `clustalo`
- a running local Ollama instance with your preferred model
- your exact OpenClaw or Hermes workflow schema if it differs from the example manifests in `configs/`

## Notes On "Fully Local"

The orchestration, reasoning, state management, and tool execution are local. Database retrieval wrappers are included for public sources, and the retrieval layer can now prefer local mirrors and persist remote results into a local cache tree for lower-network or zero-network workflows.
