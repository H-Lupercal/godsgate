# Frontend Implementation Report

## Purpose

This pass added a lightweight browser UI for human review of protein-function
agent runs. The UI is not part of the autonomous reasoning path. It submits
inputs to the existing HTTP API, polls for run status, and renders the structured
report in a clearer format.

## Architecture Boundary

The frontend is a static web app served by the existing standard-library HTTP
server.

It does not:

- make planning decisions
- call biological tools directly
- perform browser automation for the agent
- route ClawBot or autonomous agent execution through the browser

The backend still owns normalization, identification, planning, tool routing,
evidence storage, hypothesis generation, confidence scoring, abstention, and
report generation.

## Files Added

- `frontend/index.html`
- `frontend/styles.css`
- `frontend/app.js`

## Backend Touch Points

Small API-serving and history changes were added without changing core
inference logic:

- `/` and `/app` serve the human review UI.
- `/frontend/app.js` and `/frontend/styles.css` serve static assets.
- `GET /runs` returns compact run-history summaries from persistence.

The existing endpoints remain the primary contracts:

- `POST /runs`
- `GET /runs/{run_id}`
- `GET /runs/{run_id}/report`

## UI Behavior

The UI provides:

- identifier or raw-sequence input
- optional organism hint
- run options for max iterations and all confidence thresholds
- submit and polling flow
- visible status states for `confident_result`, `abstained`, and `failed`
- prominent sample summary
- clean closest-known-match panel
- mechanistic hypothesis as the primary result card
- family and organism-role hypotheses as secondary cards
- compact confidence-by-kind bars
- acceptance or abstention reason
- limitations and next evidence sections
- collapsible developer/debug panel with trace and raw JSON
- copy and download actions for JSON and Markdown
- run history when SQLite persistence is available

Internal run identifiers are kept out of the main report surface and remain
available only in the debug/raw JSON panel.

## Startup

Start the API and UI together:

```bash
python3 -m protein_function_agent.app.main serve --host 127.0.0.1 --port 8080
```

Then open:

```text
http://127.0.0.1:8080/
```

The UI includes seed examples for insulin (`P01308`) and TP53 (`P04637`).

## Verification Target

The frontend is considered successful when a user can submit an identifier or
sequence, observe run status, read a mechanistic-first result, inspect secondary
family and organism-role hypotheses, export the result, and review trace details
without involving the autonomous agent in browser-based decision making.
