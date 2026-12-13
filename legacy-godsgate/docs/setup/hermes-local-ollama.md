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

## Hermes inference bridge

Godsgate does not call Ollama directly for paper intent classification. Start the Godsgate-side Hermes bridge before running paper-producing workflows:

```bash
python3 -m bioagent.cli serve-hermes --config configs/system.toml
```

For normal local use on `127.0.0.1`, no bridge token is required. If you intentionally bind the bridge to a non-loopback host, configure a bearer token first:

```bash
export GODSGATE_HERMES_BRIDGE_TOKEN="replace-with-local-secret"
```

Clients must then send `Authorization: Bearer <token>` for `POST /v1/inference/function`; `GET /health` remains unauthenticated for readiness checks.

The bridge listens on the `[hermes].base_url` host and port, answers `GET /health`, and fulfills `POST /v1/inference/function` by invoking:

```bash
hermes chat -Q --max-turns 1 --accept-hooks -q "<Godsgate task prompt>"
```

Leave `[hermes].model` empty to use Hermes's configured provider. Set it only when you intentionally want to pass `-m` to the Hermes CLI.

Confirm readiness for submission-oriented runs with:

```bash
python3 -m bioagent.cli doctor --config configs/system.toml --workflow configs/hermes_research_paper_workflow.yaml
```

The `hermes_inference` check must report `ok` before expecting a paper-producing workflow to pass. If it reports failed, Godsgate will honestly block with `hermes_required_unavailable`.

## Smoke test expectation

A healthy Hermes-on-local-Ollama setup should be able to:

- perform a file action
- invoke Godsgate tools
- start a Godsgate research-paper workflow
- report capability and submission-readiness artifacts in the run directory
