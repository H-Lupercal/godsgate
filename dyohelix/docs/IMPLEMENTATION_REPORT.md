# Protein Function Agent Implementation Report

## 1. Executive Summary

This workspace now contains a V1 implementation of an autonomous,
evidence-traceable protein-function inference agent. The system accepts known
biological identifiers or raw biological sequences, validates what the sample
appears to be, converts nucleotide inputs into a protein-centric reasoning
problem when possible, gathers evidence through structured online tool
adapters, generates ranked hypotheses, scores confidence, and abstains when
available evidence is insufficient.

The implementation is dependency-light by design. It uses Python standard
library modules for dataclasses, HTTP, SQLite, CLI parsing, a small HTTP API,
and unit testing. This was intentional because the current environment has
Python 3.12 available but no pip or pytest installation.

## 2. Repository State Before Work

The target workspace was essentially empty:

- `rg --files` found no source files.
- The directory was not a git repository.
- `python3` was available.
- `python`, `pip`, and `pytest` were not available.

Because there was no existing application structure to integrate with, the V1
agent was scaffolded from the requested architecture.

## 3. Implemented Project Layout

```text
protein_function_agent/
  app/
    config.py
    main.py
  agent/
    planner.py
    policy.py
    prompts.py
    state_machine.py
  models/
    schemas.py
    run_state.py
    evidence.py
    hypothesis.py
  tools/
    base.py
    registry.py
    resolver.py
    sequence_classifier.py
    homology.py
    domains.py
    annotations.py
    literature.py
    browser_pipeline.py
  services/
    identification_service.py
    evidence_service.py
    hypothesis_service.py
    scoring_service.py
    reporting_service.py
    run_service.py
  storage/
    db.py
    repositories.py
  utils/
    parsing.py
    normalization.py
    http.py
    retries.py
tests/
  unit/
    test_agent_loop.py
    test_sequence_classifier.py
    test_scoring_service.py
docs/
  IMPLEMENTATION_REPORT.md
README.md
pyproject.toml
```

## 4. Major Capabilities Implemented

### 4.1 Input Normalization

Implemented in:

- `protein_function_agent/utils/normalization.py`
- `protein_function_agent/utils/parsing.py`

The normalizer:

- Accepts plain identifiers, raw sequence strings, and FASTA-like input.
- Removes FASTA headers and whitespace for sequence inputs.
- Detects identifier-like input.
- Distinguishes candidate DNA, RNA, protein, and unknown sequence types.
- Produces a canonical `NormalizedInput` model.

### 4.2 Sequence Classification and Translation

Implemented in:

- `protein_function_agent/tools/sequence_classifier.py`
- `protein_function_agent/utils/parsing.py`

The classifier:

- Validates DNA, RNA, and protein alphabets.
- Detects short or ambiguous inputs.
- Calculates coding plausibility for nucleotide sequences.
- Produces six-frame translation candidates.
- Scores translation candidates using start codon, stop codon, internal stop,
  ambiguity, frame, and length signals.
- Converts coding DNA/RNA into protein candidates for downstream reasoning.

### 4.3 Strongly Typed Schemas

Implemented in:

- `protein_function_agent/models/schemas.py`

The core schemas include:

- `NormalizedInput`
- `SequenceClassification`
- `TranslationCandidate`
- `ResolvedEntity`
- `ToolSpec`
- `ToolCall`
- `ToolResult`
- `Evidence`
- `Hypothesis`
- `ClosestKnownMatch`
- `TraceEvent`
- `SampleSummary`
- `FinalReport`
- `RunOptions`

These schemas mirror the requested product contract and keep tool outputs,
evidence, hypotheses, confidence values, and final reports structured.

### 4.4 Identifier Resolution

Implemented in:

- `protein_function_agent/tools/resolver.py`
- `protein_function_agent/services/identification_service.py`

The resolver adapter can query:

- UniProtKB for protein accessions and search terms.
- NCBI E-utilities for protein and nucleotide records.

It standardizes candidate records into a common shape with:

- source
- primary ID
- name
- organism
- symbol
- sequence type
- protein sequence
- nucleotide sequence
- coding status
- reviewed status when available
- curated annotation snippets when available

When a nucleotide record is resolved, the identification service classifies and
translates it before the rest of the agent proceeds.

### 4.5 Online Tool Router

Implemented in:

- `protein_function_agent/tools/base.py`
- `protein_function_agent/tools/registry.py`

The tool router:

- Registers structured tools by name.
- Exposes tool specs with names, descriptions, input schemas, and output
  schemas.
- Executes tool calls through a deterministic boundary.
- Converts thrown exceptions into structured `ToolResult` failures.

Registered V1 tools:

- `classify_sequence`
- `resolve_identifier`
- `run_homology_search`
- `run_domain_search`
- `fetch_annotation_context`
- `fetch_literature_context`
- `run_browser_pipeline`

### 4.6 Homology Search Adapter

Implemented in:

- `protein_function_agent/tools/homology.py`

The adapter targets the NCBI BLAST URL API. It:

- Submits BLAST jobs.
- Polls by RID.
- Fetches XML results.
- Parses ranked hits with accession, name, identity, coverage, E-value,
  bit score, and alignment summary.

Protein inputs use `blastp`; nucleotide inputs are routed as `blastx` if used
directly.

### 4.7 Domain and Motif Search Adapter

Implemented in:

- `protein_function_agent/tools/domains.py`

The adapter targets EMBL-EBI Job Dispatcher InterProScan 5. It:

- Submits protein sequences.
- Polls job status.
- Fetches JSON results.
- Parses domains, signatures, descriptions, locations, GO terms, and pathway
  cross-references.

### 4.8 Annotation Context Adapter

Implemented in:

- `protein_function_agent/tools/annotations.py`

The adapter fetches UniProtKB annotation context for matched entities. It can
look up accessions directly or search by matched names. It extracts:

- recommended protein names
- organism
- gene symbol
- function comments
- keywords
- GO terms
- reviewed status

### 4.9 Literature Context Adapter

Implemented in:

- `protein_function_agent/tools/literature.py`

The adapter fetches PubMed summaries through NCBI E-utilities. Literature is
treated as secondary context only, not as primary evidence. This preserves the
V1 rule that sequence/domain/curated annotation evidence should dominate
confidence.

### 4.10 Optional Browser Pipeline Adapter

Implemented in:

- `protein_function_agent/tools/browser_pipeline.py`

This adapter is disabled unless `PFA_BROWSER_PIPELINE_URL` is configured. It
provides a structured handoff point for browser-based bioinformatics workflows
or external workflow systems.

### 4.11 Evidence Store

Implemented in:

- `protein_function_agent/services/evidence_service.py`

The evidence store:

- Ingests standardized tool results.
- Creates evidence objects with provenance.
- Deduplicates equivalent records.
- Preserves retrieved timestamps, source type, source name, entity type,
  relevance score, content, query, tool, and URL when available.

Evidence entity types include:

- `classification`
- `resolution`
- `sequence_hit`
- `domain`
- `annotation`
- `paper_context`
- `taxonomy`
- `pathway`
- `other`

### 4.12 Planner / Orchestrator

Implemented in:

- `protein_function_agent/agent/planner.py`
- `protein_function_agent/services/run_service.py`

The default V1 planner is deterministic and rule-based. It keeps the control
plane out of the LLM, as required. It chooses the next tool based on current
evidence gaps:

1. Homology evidence if missing.
2. Domain/motif evidence if missing.
3. Curated annotation context if missing.
4. Literature context only after primary evidence has been gathered.

An optional `OllamaPlanner` adapter is present as a replaceable planning layer,
but it is not used by default. This preserves testability and deterministic
threshold behavior.

### 4.13 Hypothesis Engine

Implemented in:

- `protein_function_agent/services/hypothesis_service.py`

The hypothesis service generates hypotheses across the requested dimensions:

1. Similarity/family membership.
2. Mechanistic protein function.
3. Organism role.

It uses explicit evidence only. It merges duplicate hypotheses and preserves
supporting evidence IDs and closest-known-match links.

### 4.14 Confidence Scoring

Implemented in:

- `protein_function_agent/services/scoring_service.py`

The scorer assigns quantitative confidence using:

- sequence identity
- query coverage
- E-value
- bit score
- domain evidence
- annotation evidence
- pathway/context signals
- literature context as a small secondary signal
- penalties for partial sequences
- penalties for uncertain or noncoding status

Confidence bands:

- High: `>= 0.80`
- Medium: `>= 0.50` and `< 0.80`
- Low: `< 0.50`

### 4.15 Abstention Logic

Implemented in:

- `protein_function_agent/services/run_service.py`

The system abstains when:

- No hypothesis crosses the configured confidence threshold.
- No useful next action remains.
- Online evidence gathering is disabled and evidence is insufficient.
- The maximum iteration count is reached before confidence is high enough.
- No protein sequence can be confidently derived.

Even when abstaining, the final report includes:

- closest known match if available
- ranked low-confidence hypotheses
- abstention reason
- limitations
- suggested next evidence directions
- full trace

### 4.16 Reporting

Implemented in:

- `protein_function_agent/services/reporting_service.py`

The reporting service renders a human-readable Markdown report with:

1. Sample identification.
2. What the agent determined.
3. Closest known matches.
4. Ranked hypotheses.
5. Confidence explanation.
6. Why weaker hypotheses were ranked lower.
7. Limitations.
8. Abstention explanation when relevant.
9. Suggested next evidence directions.

The structured JSON report is also always available.

### 4.17 Persistence

Implemented in:

- `protein_function_agent/storage/db.py`
- `protein_function_agent/storage/repositories.py`

Persistence includes:

- SQLite-backed run repository.
- In-memory repository for tests or embedded usage.
- Stored run status.
- Stored final report JSON.
- Error field for failed runs.

SQLite uses a simple `runs` table with:

- `run_id`
- `status`
- `created_at`
- `updated_at`
- `report_json`
- `error`

### 4.18 CLI

Implemented in:

- `protein_function_agent/app/main.py`

Synchronous run:

```bash
python3 -m protein_function_agent.app.main run --input "P01308" --max-iterations 5
```

Run from file:

```bash
python3 -m protein_function_agent.app.main run --input-file sample.fasta
```

Render Markdown:

```bash
python3 -m protein_function_agent.app.main run \
  --input "MTEYKLVVVGAGGVGKSALTIQLIQNHFVDEYDPTIEDSYRKQV" \
  --offline \
  --markdown
```

### 4.19 HTTP API

Implemented in:

- `protein_function_agent/app/main.py`
- `protein_function_agent/services/run_service.py`

Start server:

```bash
python3 -m protein_function_agent.app.main serve --host 127.0.0.1 --port 8080
```

Create run:

```bash
curl -s http://127.0.0.1:8080/runs \
  -H 'content-type: application/json' \
  -d '{
    "input": "P01308",
    "organism_hint": null,
    "options": {
      "max_iterations": 5,
      "confidence_threshold": 0.8
    }
  }'
```

Get run state:

```bash
curl -s http://127.0.0.1:8080/runs/<run_id>
```

Get report:

```bash
curl -s http://127.0.0.1:8080/runs/<run_id>/report
```

## 5. Requirement Mapping

### Accept identifiers or raw sequences

Implemented through the input normalizer and API/CLI input contract. Identifier
resolution is handled through the resolver tool when online mode is enabled.

### Confirm sample type before deep analysis

Implemented through `classify_sequence` and `IdentificationService`. Raw
sequences are classified before homology/domain analysis.

### Use online resources and browser-based tools

Implemented structured adapters for UniProtKB, NCBI E-utilities, NCBI BLAST,
EMBL-EBI InterProScan, PubMed, and an optional browser pipeline endpoint.

### Iteratively gather evidence

Implemented in `ProteinFunctionAgent.analyze`. The loop repeatedly generates
and scores hypotheses, identifies evidence gaps, calls the next tool, ingests
evidence, and repeats until threshold, max iterations, or no useful next action.

### Return ranked hypotheses

Implemented by `HypothesisService` and `ScoringService`. Hypotheses are sorted
by confidence descending.

### Confidence scores

Implemented as quantitative `0.0` to `1.0` values with low/medium/high bands.

### Evidence summaries and traceability

Every hypothesis stores supporting evidence IDs. Every run stores trace events
with timestamps, state transitions, tool calls, parameters, summaries, and
errors.

### Closest-known-match summary

Implemented by `determine_closest_match`, prioritizing top homology hits and
falling back to resolved input identity when necessary.

### Abstention

Implemented as first-class status `abstained`, with `abstention_reason`,
limitations, low-confidence candidate hypotheses, and next evidence directions.

### Deterministic vs LLM split

Deterministic components implemented:

- input parsing
- sequence validation
- translation
- retries
- tool routing
- evidence storage
- scoring
- threshold checks
- run lifecycle
- persistence

LLM-pluggable components:

- planner adapter
- prompt templates
- future hypothesis wording/synthesis layer

The default implementation does not let an LLM own the control plane.

## 6. Configuration

Implemented in:

- `protein_function_agent/app/config.py`

Supported environment variables:

- `PFA_NCBI_EMAIL`
- `PFA_NCBI_TOOL`
- `PFA_NCBI_API_KEY`
- `PFA_HTTP_TIMEOUT_SECONDS`
- `PFA_BLAST_MAX_WAIT_SECONDS`
- `PFA_BLAST_POLL_SECONDS`
- `PFA_EBI_MAX_WAIT_SECONDS`
- `PFA_EBI_POLL_SECONDS`
- `PFA_BROWSER_PIPELINE_URL`
- `PFA_DATABASE_PATH`
- `PFA_USER_AGENT`

## 7. Verification Performed

The following commands passed:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests
```

Result:

```text
Ran 6 tests in 0.001s
OK
```

Compile check:

```bash
python3 -m compileall protein_function_agent tests
```

Result:

```text
All modules compiled successfully.
```

CLI smoke test:

```bash
python3 -m protein_function_agent.app.main run \
  --input MTEYKLVVVGAGGVGKSALTIQLIQNHFVDEYDPTIEDSYRKQVVIDGETCLLDILDTAG \
  --offline \
  --markdown
```

Result:

- The sequence was classified as a protein.
- Online evidence was disabled.
- The system abstained correctly.
- The report included limitations and suggested next evidence directions.

## 8. Unit Tests Added

### `tests/unit/test_sequence_classifier.py`

Covers:

- coding DNA classification
- translation candidate creation
- protein sequence classification
- gene-symbol-like identifier normalization

### `tests/unit/test_agent_loop.py`

Covers:

- confident result path using fake homology, domain, and annotation evidence
- abstention path when online evidence gathering is disabled
- evidence-driven tool sequencing

### `tests/unit/test_scoring_service.py`

Covers:

- strong homology scoring as high-confidence family evidence

## 9. Important Design Decisions

### Standard library only

No external dependencies were added because the environment did not have pip.
This keeps the project runnable immediately with `python3`.

### Tool-agnostic architecture

Online resources are isolated in tool adapters. Adding a new search provider or
swapping BLAST/InterProScan for another online service should require adding a
tool class and registering it, not rewriting the agent loop.

### Evidence-first hypotheses

Hypotheses are produced from evidence objects. This preserves traceability and
prevents narrative-only answers.

### Literature is secondary

PubMed context is implemented, but the scorer gives it only small secondary
weight. It cannot override direct sequence/domain evidence in V1.

### Abstention is a valid endpoint

The system can produce useful output without pretending that weak evidence is
strong. This is especially important for partial, distant, or ambiguous
sequences.

### LLM replaceability

The default planner is deterministic. An Ollama-compatible planner adapter is
included as a future extension point, but the deterministic loop remains the
source of truth for thresholds and state transitions.

## 10. Current Limitations

Live online jobs were not smoke-tested in this environment because network
access is restricted. The adapters are implemented against public API shapes,
but production deployment should verify live behavior for:

- UniProtKB search and accession lookup.
- NCBI E-utilities search/fetch.
- NCBI BLAST URL API submission, polling, and XML parsing.
- EMBL-EBI InterProScan submission, polling, and JSON parsing.
- PubMed summary retrieval.

The scoring formula is configurable in code but not yet externally configured
through a file.

The optional Ollama planner adapter is present but not wired into CLI flags.

The browser pipeline adapter requires an external endpoint and has not been
connected to a concrete workflow system.

The HTTP API uses a minimal standard-library server suitable for MVP usage, not
a hardened production web server.

There is no frontend UI yet.

There is no local full bioinformatics pipeline, by design.

## 11. Recommended Next Steps

1. Live-test each online adapter with a small known protein accession.
2. Add cassette-style integration fixtures for representative online responses.
3. Add CLI/API configuration for selecting the deterministic or Ollama planner.
4. Move scoring weights into a config file.
5. Add richer contradiction detection for conflicting top-hit annotations.
6. Add taxonomy-specific role refinement once organism context is known.
7. Add API authentication/rate limiting before exposing the service outside a
   trusted local environment.
8. Add a small web UI for submitting sequences and reading reports.

## 12. Useful Commands

Run tests:

```bash
python3 -m unittest discover -s tests
```

Run offline smoke test:

```bash
python3 -m protein_function_agent.app.main run \
  --input MTEYKLVVVGAGGVGKSALTIQLIQNHFVDEYDPTIEDSYRKQV \
  --offline \
  --markdown
```

Run online analysis:

```bash
python3 -m protein_function_agent.app.main run \
  --input "P01308" \
  --max-iterations 5 \
  --confidence-threshold 0.8
```

Start API server:

```bash
python3 -m protein_function_agent.app.main serve \
  --host 127.0.0.1 \
  --port 8080
```

## 13. Final Status

The V1 implementation is present, runnable, tested offline, and organized
around the requested product architecture. It implements the core flow from
input normalization through sample identification, evidence gathering,
hypothesis generation, confidence scoring, abstention, persistence, and
structured reporting.

## 14. V1 Refinement Pass

The refinement pass updates the first implementation so final run success is
based on protein-function inference quality rather than identity confidence
alone.

### Mechanistic-gated success

`confident_result` now requires a `mechanistic_function` hypothesis to meet the
mechanistic threshold. A high-confidence family or exact self-match can rank
highly, but it cannot by itself make the run successful. If family confidence is
high while mechanistic confidence is weak, the run abstains and says so
explicitly.

New run options:

```json
{
  "confidence_threshold": 0.8,
  "family_threshold": 0.8,
  "mechanistic_threshold": 0.8,
  "organism_role_threshold": 0.6
}
```

### Cleaner hypothesis semantics

Hypothesis kinds now have clearer meanings:

- `family`: similarity, known protein, or family membership.
- `mechanistic_function`: what the protein does mechanistically.
- `organism_role`: what role that function likely plays in the organism.

Protein names are no longer used directly as mechanistic labels. For example,
an insulin-like annotation becomes a function statement such as secreted
peptide hormone signaling rather than `Likely Insulin`.

### Homology label cleanup

BLAST hit parsing now separates:

- accession
- clean protein name
- organism
- identity
- coverage
- E-value
- bit score
- raw title

Concatenated BLAST titles are split so one parsed hit yields one clean record.
`RecName: Full=` and related UniProt title clutter are removed from user-facing
labels.

### Domain evidence handling

Domain evidence is classified as:

- `core_functional_domain`
- `supporting_feature`
- `preprocessing_or_localization_feature`

Generic preprocessing/localization features, such as signal peptide regions,
are treated as support rather than standalone top-level mechanistic or family
hypotheses.

### Planner policy update

The first homology pass now requests broad curated homology evidence before
organism-specific refinement. Exact self-match recovery no longer short-circuits
mechanistic evidence collection.

### Report update

Reports now include:

- best family confidence
- best mechanistic-function confidence
- best organism-role confidence
- best hypothesis by kind
- final acceptance reason when accepted
- clearer abstention semantics when family evidence is strong but function
  evidence is weak

### Regression tests added

Additional unit coverage now checks:

- identity/family confidence alone does not produce `confident_result`
- insulin produces clean family, mechanistic, and role hypotheses
- signal peptide evidence does not crowd top hypotheses
- concatenated BLAST titles parse into one clean record
- TP53 and hemoglobin examples produce functional mechanistic labels rather
  than identity labels
