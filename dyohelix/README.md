# Autonomous Protein-Function Inference Agent

This repository contains a V1 implementation of an autonomous, evidence-traceable
protein-function inference agent for identifiers, coding DNA/RNA, and protein
sequences.

The implementation is deliberately dependency-light: the core package uses only
the Python standard library so it can run in constrained environments. Online
adapters target public biological resources through structured tool interfaces,
and the agent loop keeps deterministic control over validation, retries,
scoring, threshold checks, storage, and report generation.

## What Is Included

- Input normalization for identifiers, FASTA, raw DNA/RNA, and raw proteins.
- Sequence classification with coding plausibility checks and six-frame
  translation candidates for nucleotide inputs.
- Replaceable planner interface with a rule-based V1 planner and an optional
  Ollama planner adapter.
- Structured tool router with adapters for:
  - identifier resolution and sequence retrieval
  - NCBI BLAST URL API homology search
  - EMBL-EBI Job Dispatcher / InterProScan 5 domain search
  - UniProt annotation context
  - PubMed literature context
  - optional browser pipeline handoff
- Evidence store with provenance and deduplication.
- Hypothesis generation across family/similarity, mechanistic function, and
  organism role.
- Configurable confidence scoring and abstention logic.
- SQLite run persistence, a small standard-library HTTP API, and a lightweight
  human-facing web UI.
- Unit tests that do not require network access.

## Quick Start

Run tests:

```bash
python3 -m unittest discover -s tests
```

Run a one-shot analysis from the CLI:

```bash
python3 -m protein_function_agent.app.main run --input "P01308" --max-iterations 4
```

For raw sequences, FASTA is accepted:

```bash
python3 -m protein_function_agent.app.main run --input-file sample.fasta
```

Start the API server and web UI:

```bash
python3 -m protein_function_agent.app.main serve --host 127.0.0.1 --port 8080
```

Open the human review UI:

```text
http://127.0.0.1:8080/
```

The UI is intentionally decoupled from the autonomous agent. It only submits
runs, polls backend endpoints, renders final report JSON, and exposes copy /
export actions. Planner decisions, tool routing, evidence gathering, and scoring
remain in the backend agent loop.

Submit a run:

```bash
curl -s http://127.0.0.1:8080/runs \
  -H 'content-type: application/json' \
  -d '{"input":"P01308","options":{"max_iterations":5,"confidence_threshold":0.8,"mechanistic_threshold":0.8}}'
```

Fetch state or a final report:

```bash
curl -s http://127.0.0.1:8080/runs
curl -s http://127.0.0.1:8080/runs/<run_id>
curl -s http://127.0.0.1:8080/runs/<run_id>/report
```

The UI includes seed inputs for insulin (`P01308`) and TP53 (`P04637`) so a
fresh server can be exercised quickly.

## Environment Configuration

The online adapters use polite defaults and support these environment variables:

- `PFA_NCBI_EMAIL`: email sent to NCBI/EBI services.
- `PFA_NCBI_TOOL`: tool name sent to NCBI E-utilities.
- `PFA_NCBI_API_KEY`: optional NCBI API key.
- `PFA_HTTP_TIMEOUT_SECONDS`: request timeout.
- `PFA_BLAST_MAX_WAIT_SECONDS`: maximum BLAST polling time.
- `PFA_BLAST_POLL_SECONDS`: BLAST polling interval.
- `PFA_EBI_MAX_WAIT_SECONDS`: maximum EBI job polling time.
- `PFA_EBI_POLL_SECONDS`: EBI polling interval.
- `PFA_BROWSER_PIPELINE_URL`: optional endpoint for a browser/workflow system.

## API Contract

`POST /runs`

```json
{
  "input": "string",
  "organism_hint": "string|null",
  "options": {
    "max_iterations": 5,
    "confidence_threshold": 0.8,
    "family_threshold": 0.8,
    "mechanistic_threshold": 0.8,
    "organism_role_threshold": 0.6
  }
}
```

`GET /runs`

Returns compact run-history summaries for the web UI and other human-facing
clients.

`GET /runs/{run_id}`

Returns current status and the structured report when available.

`GET /runs/{run_id}/report`

Returns the structured final report, or a `202` response if the run is still
queued/running.

## Design Notes

The LLM does not own the full control plane. The default V1 loop uses
deterministic validation, tool routing, scoring, thresholds, and persistence.
The planner is replaceable, and an Ollama-compatible planner can be wired in
without changing the router, scoring, storage, or report contracts.

Final success is gated by mechanistic-function confidence. A strong identity or
family match is reported and can score highly, but it no longer produces a
`confident_result` by itself. Literature evidence is intentionally treated as
contextual enrichment. Direct sequence similarity, coding/translation
consistency, function-defining domain matches, curated annotations, and strong
taxonomy/pathway context carry the primary score.
