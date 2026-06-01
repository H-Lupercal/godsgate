# Hermes On Local Ollama

Godsgate does not run on Ollama directly. The supported architecture is:

- Hermes runs on your local Ollama/Qwen model.
- Hermes orchestrates Godsgate workflows and tool calls.
- Godsgate requires the Hermes inference helper service for manuscript intent classification in paper-producing workflows, and may also call it for structured function inference.

## Required checks

Run these before expecting a full research-paper workflow to pass:

```bash
python3 -m bioagent.cli doctor --config configs/system.toml
python3 -m bioagent.cli quickstart --config configs/system.toml
```

For submission-oriented runs, the local environment should also provide:

- BLAST+ with queryable `nt` and `nr`
- HMMER with indexed `Pfam-A.hmm`
- `mafft` or `clustalo`
- `pandoc`
- a reachable Hermes inference service

## Smoke test expectation

A healthy Hermes-on-local-Ollama setup should be able to:

- perform a file action
- invoke Godsgate tools
- start a Godsgate research-paper workflow
- report capability and submission-readiness artifacts in the run directory
