# V1 Refinement Report

## Summary

This refinement pass changed the protein-function agent so a run succeeds only
when mechanistic function inference is strong enough. The previous V1 could
return `confident_result` when a family or identity hypothesis crossed the
global confidence threshold. That was too permissive for the product goal,
because identifying what a sequence is similar to is not the same as inferring
what the encoded protein does.

The refined system now separates:

- what the sample is similar to
- what the protein likely does mechanistically
- what role that function likely plays in the organism

It also cleans BLAST/homology labels, reduces signal-peptide/domain noise, adds
per-kind confidence reporting, and adds regression tests for the behavior that
motivated the refinement.

## Main Behavioral Change

`confident_result` is now gated by mechanistic-function confidence.

A strong identity match, exact self-hit, or high-confidence family assignment is
not enough by itself. The run must have at least one `mechanistic_function`
hypothesis meeting the configured mechanistic threshold.

If family confidence is high but mechanistic confidence is weak, the run now
abstains with a specific explanation, for example:

```text
Family assignment is strong, but mechanistic-function confidence is below the
required threshold.
```

## Files Changed

### Core schemas

Changed:

- `protein_function_agent/models/schemas.py`

Added per-kind threshold fields to `RunOptions`:

- `family_threshold`
- `mechanistic_threshold`
- `organism_role_threshold`

Added helper methods:

- `threshold_for(kind)`
- `kind_thresholds()`

Added final-report fields:

- `best_hypothesis_by_kind`
- `confidence_by_kind`
- `acceptance_reason`

These make the report and API output explicit about which kind of inference was
actually strong.

### Run loop and stopping logic

Changed:

- `protein_function_agent/services/run_service.py`

The run loop now:

- scores hypotheses with per-kind thresholds
- tracks best confidence by hypothesis kind
- stops successfully only when a mechanistic hypothesis crosses threshold
- sets `best_hypothesis_id` to the accepted mechanistic hypothesis
- produces clearer abstention reasons
- reports strong-family / weak-function cases explicitly

Removed the old behavior where the top hypothesis of any kind could make the
whole run confident.

### Confidence scoring

Changed:

- `protein_function_agent/services/scoring_service.py`

The scorer now accepts `kind_thresholds` and applies the correct threshold per
hypothesis kind.

Domain scoring was adjusted so:

- core functional domains can strongly support mechanism
- supporting domains provide smaller support
- preprocessing/localization features do not inflate mechanistic confidence

The scorer also supports both old and new homology field names:

- old: `identity_percent`, `query_coverage`, `evalue`, `bitscore`
- new: `identity`, `coverage`, `e_value`, `bit_score`

### Hypothesis generation

Changed:

- `protein_function_agent/services/hypothesis_service.py`

Hypothesis kinds now have cleaner semantics.

`family` hypotheses answer:

```text
What known protein or family is this most similar to?
```

`mechanistic_function` hypotheses answer:

```text
What does the protein do mechanistically?
```

`organism_role` hypotheses answer:

```text
What role does that function likely play in the organism?
```

Protein names are no longer used directly as mechanistic labels. For example,
the system should not emit:

```text
Likely Insulin
```

as a mechanistic-function hypothesis.

It now synthesizes more functional labels such as:

```text
Secreted peptide hormone that activates insulin receptor signaling
```

Added deterministic function synthesis rules for several common patterns:

- insulin / glucose / hormone signaling
- TP53 / p53 / tumor suppressor function
- hemoglobin / oxygen transport / heme binding
- Ras / GTPase signaling
- transcription factors
- kinases
- phosphatases
- proteases
- helicases
- polymerases
- transporters
- receptors
- GO molecular-function fallback labels

### Label cleanup utilities

Added:

- `protein_function_agent/utils/labels.py`

This module centralizes human-facing cleanup and biological feature
classification.

Added helpers for:

- splitting concatenated BLAST titles
- extracting organism names
- extracting accessions
- removing UniProt title clutter such as `RecName: Full=`
- removing `OS=`, `OX=`, `GN=`, `PE=`, and `SV=` metadata
- removing evidence tags
- normalizing labels without chopping words awkwardly
- classifying domain evidence

Domain evidence classes:

- `core_functional_domain`
- `supporting_feature`
- `preprocessing_or_localization_feature`

### Homology parsing

Changed:

- `protein_function_agent/tools/homology.py`

BLAST hit parsing now produces one clean structured record per hit:

```json
{
  "accession": "P01308",
  "name": "Insulin Precursor",
  "organism": "Homo sapiens",
  "identity": 100.0,
  "coverage": 100.0,
  "e_value": 1.57e-76,
  "bit_score": 123.4,
  "raw_title": "..."
}
```

The parser now avoids passing concatenated raw title blobs into:

- closest-known-match
- family hypothesis labels
- annotation lookups
- reports

Backward-compatible fields are still emitted for existing scoring/tests:

- `identity_percent`
- `query_coverage`
- `evalue`
- `bitscore`

### Domain parsing

Changed:

- `protein_function_agent/tools/domains.py`

Parsed domain records now include `evidence_class`.

Signal peptide-like features are classified as
`preprocessing_or_localization_feature`, preventing them from crowding top-level
mechanistic outputs.

### Identifier and annotation label cleanup

Changed:

- `protein_function_agent/tools/resolver.py`

UniProt-derived protein names are now cleaned before being stored in resolved
candidate records.

### Planner policy

Changed:

- `protein_function_agent/agent/planner.py`

The first homology action now requests a broad curated search rather than an
organism-scoped search.

The search strategy changed from:

```text
blastp_swissprot with organism_scope set to the resolved organism
```

to:

```text
blastp_swissprot_broad with no organism_scope
```

This prevents exact self-match recovery from prematurely dominating the run and
encourages the agent to gather functional homolog context first.

### Report formatting

Changed:

- `protein_function_agent/services/reporting_service.py`

Reports now include:

- per-kind confidence
- best family hypothesis
- best mechanistic-function hypothesis
- best organism-role hypothesis
- acceptance reason when a run is accepted
- clearer statement that final success requires mechanistic-function confidence

### CLI

Changed:

- `protein_function_agent/app/main.py`

Added CLI flags:

```bash
--family-threshold
--mechanistic-threshold
--organism-role-threshold
```

These map to the new `RunOptions` threshold fields.

### Documentation

Changed:

- `README.md`
- `docs/IMPLEMENTATION_REPORT.md`

The README now mentions that final success is mechanistic-gated and documents
the new optional threshold fields.

The original implementation report now has an appended refinement section.

This document is the standalone summary of the refinement pass.

## Regression Tests Added

Added:

- `tests/unit/test_refinement_regressions.py`

New coverage includes:

### Family-only abstention

Verifies that a strong identity/family hit alone does not produce
`confident_result`.

Expected behavior:

- family confidence can be high
- mechanistic confidence remains below threshold
- final status is `abstained`
- abstention reason mentions strong family evidence but weak mechanism

### Insulin regression

Verifies that an insulin-like example produces:

- clean closest-known-match name
- strong family hypothesis
- mechanistic hypothesis about insulin receptor signaling
- organism-role hypothesis about glucose homeostasis
- no top-level signal peptide hypothesis
- no `RecName` or concatenated BLAST title clutter in labels

### BLAST parser cleanup

Verifies that a concatenated BLAST title containing both human and gorilla
records is parsed into one clean hit:

- accession: `P01308`
- name: `Insulin Precursor`
- organism: `Homo sapiens`
- identity: `100.0`
- coverage: `100.0`

### TP53 / p53 synthesis

Verifies that TP53 annotation creates a functional mechanistic label, not an
identity label.

Expected kind of output:

```text
DNA-binding transcription factor that regulates stress-response and cell-cycle genes
```

### Hemoglobin synthesis

Verifies that hemoglobin annotation creates a functional mechanistic label.

Expected kind of output:

```text
Oxygen-binding heme protein that transports respiratory gases
```

## Verification

Unit tests:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests
```

Result:

```text
Ran 10 tests in 0.002s
OK
```

Compile check:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m compileall protein_function_agent tests
```

Result:

```text
All modules compiled successfully.
```

CLI help check:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m protein_function_agent.app.main run --help
```

Confirmed the new threshold flags are exposed.

Offline report smoke test:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m protein_function_agent.app.main run \
  --input MTEYKLVVVGAGGVGKSALTIQLIQNHFVDEYDPTIEDSYRKQVVIDGETCLLDILDTAG \
  --offline \
  --markdown
```

Confirmed that offline/insufficient evidence produces abstention with per-kind
confidence:

- family confidence shown
- mechanistic confidence shown as `0.00`
- organism-role confidence shown as `0.00`
- abstention reason says no mechanistic-function hypothesis could be generated

## Network Testing Status

Live online calls were not executed in this environment because network access
is restricted.

The refinement was verified with deterministic unit fixtures for:

- homology results
- domain results
- annotation results
- agent-loop behavior

Production deployment should still live-test:

- UniProtKB lookup
- NCBI E-utilities
- NCBI BLAST URL API
- EMBL-EBI InterProScan
- PubMed context retrieval

## Definition of Done Status

Completed:

- Strong identity/family match alone no longer produces `confident_result`.
- The system distinguishes family, mechanism, and organism role.
- Output labels are cleaner and no longer expose raw `RecName` clutter.
- Signal peptide-like domain noise does not dominate top hypotheses.
- Mechanistic hypotheses are functional statements, not renamed proteins.
- Insulin regression behavior is covered.
- TP53 and hemoglobin synthesis examples are covered.
- Per-kind confidence is reported.
- Abstention semantics now explain strong-family / weak-mechanism cases.

Remaining future work:

- Live online adapter verification.
- More biological templates for deterministic function synthesis.
- Richer contradiction handling beyond top-hit functional-signature disagreement.
- Optional LLM phrasing after deterministic synthesis.
- External scoring configuration file.

## 15. Follow-up Calibration and Presentation Pass

This follow-up pass addressed four additional refinement points:

- canonical protein-name cleanup
- confidence calibration for exact/self matches
- mechanistic-first presentation
- contradiction handling when top hits disagree

### Canonical protein-name cleanup

Changed:

- `protein_function_agent/utils/labels.py`
- `protein_function_agent/tools/homology.py`
- `protein_function_agent/tools/resolver.py`
- `protein_function_agent/services/hypothesis_service.py`

Protein names now pass through a canonical cleanup layer. This collapses noisy
chain-expanded labels such as:

```text
Insulin Insulin B chain Insulin A chain Precursor
```

into:

```text
Insulin Precursor
```

The cleanup also continues to remove BLAST/UniProt clutter such as:

- `RecName:`
- `Full=`
- `Contains:`
- `Flags:`
- `OS=`
- `OX=`
- `GN=`
- `PE=`
- `SV=`

### Confidence calibration

Changed:

- `protein_function_agent/services/scoring_service.py`

The scorer now applies confidence ceilings so exact self-matches do not
automatically become `1.0`.

Examples:

- exact family/self-match evidence is capped below perfect confidence
- exact mechanistic evidence with curated annotation is still allowed to be
  high, but remains below `1.0`
- domain-only mechanistic hypotheses are capped lower
- hypotheses with contradiction evidence receive both a penalty and a ceiling

This keeps confidence from implying false certainty when the evidence is mostly
identity recovery rather than independent functional support.

### Mechanistic-first presentation

Changed:

- `protein_function_agent/services/reporting_service.py`

Reports now present the best hypotheses by kind in this order:

1. mechanistic function
2. organism role
3. family / similarity

The ranked hypothesis section is also rendered in mechanistic-first order for
human readability. The family match remains visible, but it is supporting
context rather than the main answer.

### Contradiction handling

Changed:

- `protein_function_agent/services/hypothesis_service.py`
- `protein_function_agent/services/scoring_service.py`
- `protein_function_agent/services/reporting_service.py`

The hypothesis layer now detects conflicting high-quality top hits by assigning
simple functional signatures to strong homology hits. When strong top hits
belong to different functional signatures, hypotheses receive
`contradicting_evidence_ids`.

The scorer then lowers confidence for hypotheses with contradiction evidence.
The report renders contradiction IDs beneath affected hypotheses.

### Additional tests

Expanded:

- `tests/unit/test_refinement_regressions.py`

New assertions cover:

- chain-expanded insulin names collapse to a canonical name
- exact self-match mechanistic confidence is high but below `1.0`
- conflicting top hits attach contradiction evidence
- conflicting top hits lower mechanistic confidence
- Markdown report output presents mechanistic hypotheses before family context

### Verification for this pass

Unit tests:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests
```

Result:

```text
Ran 13 tests in 0.006s
OK
```

Compile check:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m compileall protein_function_agent tests
```

Result:

```text
All modules compiled successfully.
```
