# Model Evidence Contract + AlphaMissense (first model tool)

## Summary

Godsgate today runs only classical, deterministic executors (BLAST/DIAMOND, MAFFT/Clustal,
HMMER, IQ-TREE, GeneRax, Foldseek) plus AlphaFold **lookup**. It has no first-party way to
attach an AI/ML **prediction** to a manuscript claim without risking that the prediction is
presented as if it were an observation. This spec delivers, as **one merge unit**, the
foundation that every future model tool depends on, proven end-to-end by the lowest-risk
first tool:

1. **Model Evidence Contract** — a new, tool-agnostic layer (`bioagent/research/model_evidence.py`)
   that wraps any model output in a confidence-typed, source-traced, claim-tiered record and a
   gate that guarantees a model output is **never** classified as an observed fact.
2. **AlphaMissense** — a Mode-A precomputed **local lookup** (Google Cloud Storage bucket
   `dm_alphamissense`, CC-BY 4.0, **download-only, no REST API**) that predicts human missense
   variant pathogenicity, wired through the contract and **honestly gated**: when the local
   predictions file is absent, the capability is `BLOCKED` with an exact download-to-unblock
   message — it never crashes and never fabricates.

This is deliberately the smallest complete slice: it closes the *variant-effect* capability
gap at zero GPU cost and establishes the contract pattern (`build_model_evidence` →
`ModelEvidenceRecord` → `SourceRecord` + `model_evidence.json`) that DeepTMHMM/SignalP/DeepLoc,
CLEAN/DeepFRI, BioNeMo NIM, ESMFold2, etc. will reuse in later specs.

**Naming caution (do not collide):** a class named `EvidenceContract` **already exists** in
`bioagent/research/evidence_contract.py` and means the *literature* topic/source-coverage
contract — a completely different concept. The new model-prediction layer MUST live in a new
module `bioagent/research/model_evidence.py` and use the names below (`ModelEvidenceRecord`,
`ClaimTier`, `build_model_evidence`, `gate_model_claim`). Do not rename, reuse, or import the
existing `EvidenceContract` for model evidence.

## Executor Verification Protocol (MANDATORY — do this before writing parsing/gating code)

The requester requires that the implementer independently verify current external facts against
live sources, not trust this spec's snapshot. **These facts are perishable.** Before implementing:

1. **AlphaMissense hosting + license.** Open the official GitHub README
   (`https://github.com/google-deepmind/alphamissense`) and the data bucket
   (`https://console.cloud.google.com/storage/browser/dm_alphamissense`, `gs://dm_alphamissense/`).
   Confirm: (a) predictions are download-only from that GCS bucket, (b) license is CC-BY 4.0,
   (c) **there is no per-variant REST API** (if one now exists, STILL implement the local-lookup
   path in this spec; add the API only as a later spec). Record the exact download URL/`gsutil`
   command and file list you observe.
2. **File schema.** For the amino-acid substitutions file (spec assumes
   `AlphaMissense_aa_substitutions.tsv.gz`), verify the **actual column header** and order in the
   downloaded file (or from the README's documented schema). The spec assumes columns
   `uniprot_id`, `protein_variant`, `am_pathogenicity`, `am_class`. If the real header differs,
   parse by **column name from the header row**, not by fixed position, and **fail closed**
   (raise, do not guess) if a required column is absent.
3. **Class thresholds.** Verify the `am_class` label set and the pathogenicity thresholds
   (spec assumes: `likely_benign` if `am_pathogenicity < 0.34`, `likely_pathogenic` if
   `> 0.564`, else `ambiguous`) against the AlphaMissense paper/README before using them as the
   default tier policy. Use the verified values.
4. **Snapshot.** Write what you verified (URLs, access date `YYYY-MM-DD`, checked fields,
   license, column header, thresholds) into `docs/external-tool-sources.md` as a new
   `## AlphaMissense` subsection, matching the existing entries' style. Fail-closed behavior is
   mandatory: an unverified/absent column or file is `BLOCKED`, never a silent default.

Facts already verified by the planner on 2026-07-03 (re-verify, do not assume still current):
GCS bucket `dm_alphamissense`, CC-BY 4.0, download-only (no REST API), predictions cover all
~216M possible human amino-acid substitutions for major transcripts + isoforms.

## Constraints & Assumptions

- **Local-first, single-user, often GPU-free.** AlphaMissense adds **zero** GPU/inference cost;
  it is a keyed lookup over a local precomputed file. This is why it is the first model tool.
- **Honesty gate is non-negotiable.** A missing data file/index is `BLOCKED` with a
  shortest-path-to-unblock message; a model output is always tagged `predicted`/`hypothesis`,
  never `observed`; a variant absent from the dataset is a clean `NotFound`, not a fabricated 0.
- **No auto-download of multi-GB data.** The `aa_substitutions` file is several GB. Godsgate
  does NOT download it automatically. The user points config at a file they placed; if absent,
  the tool blocks with exact instructions. (An opt-in downloader is out of scope, see below.)
- **Non-clinical, human-only.** AlphaMissense is human missense only and explicitly not for
  clinical diagnosis. The tool card and every emitted record must state this; claim tier caps at
  `predicted_high` and never implies clinical actionability.
- **Test boundary is a tiny fixture TSV**, never the real multi-GB file and never the network.
  Follow the existing convention: real-network/real-data tests are `@unittest.skipUnless(
  os.environ.get("GODSGATE_RUN_NETWORK_TESTS"), ...)` (see `tests/test_integration_alphafold.py`).
- **Python/stdlib only** for parsing and indexing (no pandas/pysam dependency). `tabix`-based
  fast access is explicitly deferred (see Out of Scope); the required implementation is a
  stdlib byte-offset index over a sorted, uncompressed TSV.
- Test runner is `python3 -m pytest tests` (Makefile `test` target). Tests use `unittest`.

**Open question (pick the stated default if unanswered):** protein-variant input format. Default:
accept the AlphaMissense native short form `^[A-Za-z]\d+[A-Za-z]$` (e.g. `R175H`), case-normalized
to upper. `p.Arg175His` HGVS parsing is **out of scope** for this slice.

## Affected Files

Create:
- `bioagent/research/model_evidence.py` — the Model Evidence Contract (record, enum, gate,
  builder, artifact writer). No import of `research/evidence_contract.py`.
- `bioagent/integrations/alphamissense.py` — `AlphaMissenseClient` (availability check, offset
  index build, keyed lookup). Modeled on `bioagent/integrations/alphafold.py`.
- `tests/test_model_evidence.py` — unit tests for the contract + gate (no network, no data file).
- `tests/test_integration_alphamissense.py` — lookup tests over a fixture TSV + BLOCKED path.

Modify:
- `bioagent/models.py` — add `MissensePrediction` dataclass (place near `AlphaFoldStructure`,
  after `StructureSearchResult`, ~line 233).
- `bioagent/config.py` — add `AlphaMissenseSettings` (after `AlphafoldSettings`, ~line 272); add
  field to `Settings` (near line 493); wire into `Settings.load()` (near line 524) and the
  serialization dict (near line 551), mirroring `alphafold` exactly.
- `bioagent/controller.py` — instantiate `self.alphamissense = AlphaMissenseClient(
  self.settings.alphamissense)` in `__init__` (next to line 80 `self.alphafold = ...`); add
  method `predict_variant_effect(...)` (next to `fetch_alphafold_structure`, ~line 166).
- `bioagent/tools/registry.py` — register a `predict_variant_effect` `ToolSpec` (after the
  `fetch_alphafold_structure` block, ~line 598) and add a module-level convenience function
  (near the other module-level wrappers, ~line 830+).
- `bioagent/research/execution.py` — add a `variant_effect_missense` entry to the `statuses`
  dict returned by `build_capability_status` (next to the `alphafold_db` entry).
- `configs/system.example.toml` — add a commented `[alphamissense]` section.
- `docs/external-tool-sources.md` — add the verified `## AlphaMissense` snapshot (per protocol).
- `tests/test_capability_matrix.py` — add assertions that the `variant_effect_missense` local
  row is BLOCKED when no file is configured and runnable when a fixture file is configured.

Delete: none.

## Public Interfaces

### `bioagent/research/model_evidence.py`

```python
from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

class ClaimTier(str, Enum):
    OBSERVED = "observed"            # measured/experimental; a model output MUST NEVER be this
    PREDICTED_HIGH = "predicted_high"
    PREDICTED_LOW = "predicted_low"
    HYPOTHESIS = "hypothesis"        # generative/uncalibrated or missing confidence

# Maps a model's native calibration classes to a tier. `high_classes`/`low_classes` are the
# calibration_class strings that map to PREDICTED_HIGH / PREDICTED_LOW respectively.
@dataclass
class TierPolicy:
    high_classes: frozenset[str] = frozenset()
    low_classes: frozenset[str] = frozenset()
    # If a numeric score is present but no class matched, scores >= high_score_min => HIGH,
    # scores <= low_score_max but > 0 => LOW; otherwise HYPOTHESIS. Set to None to disable.
    high_score_min: float | None = None
    low_score_max: float | None = None

@dataclass
class ModelEvidenceRecord:
    model: str                       # e.g. "AlphaMissense"
    model_version: str               # dataset/model version string (verified), "" if unknown
    tool: str                        # e.g. "predict_variant_effect"
    input_ref: dict[str, Any]        # e.g. {"uniprot_accession": "P04637", "protein_variant": "R175H"}
    prediction: dict[str, Any]       # tool-specific payload (see MissensePrediction.to_dict())
    confidence_name: str             # e.g. "am_pathogenicity"
    confidence_value: float | None   # native numeric score, or None
    calibration_class: str           # native class label, e.g. "likely_pathogenic", or ""
    claim_tier: str                  # ClaimTier value assigned by the gate
    provenance: dict[str, Any]       # {"source","source_url","license","access_date","dataset_version"}
    warnings: list[str] = field(default_factory=list)
    blockers: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]: ...
    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "ModelEvidenceRecord": ...
    def to_source_record(self) -> "SourceRecord":  # bioagent.models.SourceRecord
        # source_type="model_prediction", provider=self.model, database_name=self.model,
        # evidence_level="predicted", version=self.model_version,
        # url=self.provenance.get("source_url",""), retrieved_at=self.provenance.get("access_date"),
        # notes includes the human-readable prediction + "predicted, not observed" + non-clinical note,
        # metadata carries the full self.to_dict() under key "model_evidence".
        ...

def gate_model_claim(
    *, confidence_value: float | None, calibration_class: str, policy: TierPolicy
) -> tuple[ClaimTier, list[str], list[str]]:
    """Return (tier, blockers, warnings). Rules:
    - A model output is NEVER ClaimTier.OBSERVED.
    - calibration_class in policy.high_classes -> PREDICTED_HIGH.
    - calibration_class in policy.low_classes  -> PREDICTED_LOW.
    - else if numeric thresholds set and confidence_value present, apply high_score_min/low_score_max.
    - if confidence_value is None AND calibration_class == "" -> HYPOTHESIS,
      blockers += ["model_confidence_missing"].
    - unrecognized calibration_class (non-empty, not in policy) -> PREDICTED_LOW,
      warnings += ["unrecognized_calibration_class:<value>"]."""

def build_model_evidence(
    *, model: str, model_version: str, tool: str,
    input_ref: dict[str, Any], prediction: dict[str, Any],
    confidence_name: str, confidence_value: float | None, calibration_class: str,
    provenance: dict[str, Any], policy: TierPolicy,
) -> ModelEvidenceRecord:
    """Run gate_model_claim, assemble and return a ModelEvidenceRecord (claim_tier/blockers/
    warnings filled from the gate)."""

def write_model_evidence_artifact(
    records: list[ModelEvidenceRecord], analysis_dir: str | "Path"
) -> str:
    """Write [r.to_dict() for r in records] to <analysis_dir>/model_evidence.json (indent=2,
    via bioagent.models.to_jsonable) and return the path. No-op file with [] if records empty."""
```

### `bioagent/models.py` — new dataclass

```python
@dataclass
class MissensePrediction:
    uniprot_accession: str
    protein_variant: str        # normalized upper, e.g. "R175H"
    am_pathogenicity: float     # 0.0..1.0
    am_class: str               # "likely_benign" | "ambiguous" | "likely_pathogenic" (as verified)
    dataset_version: str = ""
    source_url: str = ""

    def to_dict(self) -> dict[str, Any]: ...  # follow existing dataclass to_dict style; or rely on to_jsonable
```

### `bioagent/config.py` — new settings

```python
@dataclass
class AlphaMissenseSettings:
    enabled: bool = True
    # Path to the AlphaMissense amino-acid substitutions TSV (UNCOMPRESSED, sorted by uniprot_id).
    # Empty => capability is BLOCKED with download guidance. No auto-download.
    predictions_path: str = ""
    # Sidecar offset index (uniprot_id -> [offset,length]); built on first use if absent.
    index_path: str = ""                     # default: predictions_path + ".uindex.json"
    dataset_version: str = ""                # user-recorded, e.g. "AlphaMissense_hg38 v1"
    source_url: str = "https://console.cloud.google.com/storage/browser/dm_alphamissense"
    license: str = "CC-BY-4.0"
    # Tier policy thresholds (VERIFY against AlphaMissense docs before trusting defaults):
    likely_benign_max: float = 0.34
    likely_pathogenic_min: float = 0.564
    timeout_seconds: int = 30                # reserved; local lookup, unused for now
```
Wire into `Settings` exactly like `alphafold`: field with `default_factory=AlphaMissenseSettings`;
`Settings.load()` adds `alphamissense=AlphaMissenseSettings(**_filter_known_keys(
AlphaMissenseSettings, raw.get("alphamissense", {})))`; serialization dict adds
`"alphamissense": settings.alphamissense.__dict__`.

### `bioagent/integrations/alphamissense.py`

```python
class AlphaMissenseUnavailableError(RuntimeError):
    """Raised when AlphaMissense lookup is disabled or the predictions file is not present."""
    # message MUST contain the shortest-path-to-unblock: enable + where to download + config key.

class AlphaMissenseNotFoundError(RuntimeError):
    """Raised when the accession or the specific variant is absent from the dataset."""

@dataclass
class AlphaMissenseClient:
    settings: AlphaMissenseSettings

    def available(self) -> bool:
        # True iff settings.enabled and settings.predictions_path is set and the file exists.
        ...

    def lookup(self, accession: str, protein_variant: str) -> MissensePrediction:
        # 1. if not available(): raise AlphaMissenseUnavailableError(<unblock message>)
        # 2. validate protein_variant against ^[A-Za-z]\d+[A-Za-z]$ (upper-normalize); else ValueError
        # 3. ensure offset index exists (build_index() if index file absent), keyed by uniprot_id
        # 4. seek to the accession's byte block, scan rows for protein_variant (verified columns)
        # 5. return MissensePrediction(...) or raise AlphaMissenseNotFoundError
        ...

    def build_index(self) -> str:
        # One pass over the sorted TSV: record first byte offset + total byte length per uniprot_id
        # into settings.index_path as JSON {uniprot_id: [offset, length]}. Parse the header row to
        # resolve column indices by NAME. Return the index path. Fail closed if required columns
        # (uniprot_id, protein_variant, am_pathogenicity, am_class — or the verified equivalents)
        # are absent from the header.
        ...
```

### `bioagent/controller.py` — new method

```python
def predict_variant_effect(self, accession: str, protein_variant: str) -> dict[str, Any]:
    """Look up AlphaMissense, wrap in the Model Evidence Contract, return record dict.
    - prediction = self.alphamissense.lookup(accession, protein_variant)  # may raise
    - policy = TierPolicy(high_classes={"likely_pathogenic","likely_benign"},
                          low_classes={"ambiguous"})   # class labels per verified schema
    - record = build_model_evidence(
          model="AlphaMissense",
          model_version=self.settings.alphamissense.dataset_version or prediction.dataset_version,
          tool="predict_variant_effect",
          input_ref={"uniprot_accession": accession, "protein_variant": prediction.protein_variant},
          prediction=to_jsonable(prediction),
          confidence_name="am_pathogenicity",
          confidence_value=prediction.am_pathogenicity,
          calibration_class=prediction.am_class,
          provenance={"source":"AlphaMissense",
                      "source_url": prediction.source_url or self.settings.alphamissense.source_url,
                      "license": self.settings.alphamissense.license,
                      "access_date": <UTC date YYYY-MM-DD>,
                      "dataset_version": self.settings.alphamissense.dataset_version},
          policy=policy)
    - return record.to_dict()"""
```

### `bioagent/tools/registry.py` — new tool

Name: `predict_variant_effect`. Description: "Predict human missense variant pathogenicity from
AlphaMissense precomputed predictions (local, no GPU). Output is a labeled prediction, non-clinical."
`parameters={"uniprot_accession":"str","protein_variant":"str"}`; input_schema requires both
strings; output_schema is an object with required `["model","claim_tier","prediction","provenance"]`;
`errors` list the three exceptions below; `handler=lambda uniprot_accession, protein_variant:
pipeline.predict_variant_effect(uniprot_accession, protein_variant)`. Add module-level
`def predict_variant_effect(uniprot_accession, protein_variant): return
get_default_pipeline().predict_variant_effect(uniprot_accession, protein_variant)`.

### `bioagent/research/execution.py` — capability status entry

Add to the `statuses` dict (next to `"alphafold_db"`):
```python
"variant_effect_missense": {
    "configured": settings.alphamissense.enabled,
    "ready": bool(settings.alphamissense.enabled
                  and AlphaMissenseClient(settings.alphamissense).available()),
    "tool": "AlphaMissense (precomputed)",
    "blocker": None if (settings.alphamissense.enabled
                        and AlphaMissenseClient(settings.alphamissense).available())
               else "alphamissense_predictions_missing",
},
```
Import `AlphaMissenseClient` at module top. This makes `_local_rows` (in
`galaxy_capabilities/matrix.py`) emit a `variant_effect_missense` row with `runnable="no"` and
`blocker="alphamissense_predictions_missing"` when the file is absent, and `runnable="yes"` when
present — with no change to `matrix.py` required.

### `configs/system.example.toml`

Add (commented, since the file is user-supplied):
```toml
[alphamissense]
enabled = true
# Download the AlphaMissense amino-acid substitutions predictions (CC-BY 4.0) from
# gs://dm_alphamissense/ (see docs/external-tool-sources.md), decompress to a sorted TSV, and
# point predictions_path at it. Left empty => variant-effect lookup is BLOCKED (never fabricated).
predictions_path = ""
# index_path = ""            # defaults to predictions_path + ".uindex.json", built on first use
dataset_version = ""
```

## Implementation Plan

Ordered; steps 1–2 are independent and can run in parallel, then 3–8 depend on them.

1. **Contract module** (`research/model_evidence.py`): `ClaimTier`, `TierPolicy`,
   `ModelEvidenceRecord` (+ `to_dict`/`from_dict`/`to_source_record`), `gate_model_claim`,
   `build_model_evidence`, `write_model_evidence_artifact`. Pure; no external I/O.
2. **Models** (`models.py`): add `MissensePrediction`.
3. **Config** (`config.py`): `AlphaMissenseSettings` + `Settings` field + `load()` + serialize.
4. **Verification protocol**: perform the Executor Verification Protocol; write the
   `docs/external-tool-sources.md` snapshot; adjust column names/thresholds/labels in code to
   match what was verified.
5. **Client** (`integrations/alphamissense.py`): `available`, `build_index`, `lookup`, errors.
6. **Controller + registry + capability status**: `predict_variant_effect` method, tool
   registration + module fn, `build_capability_status` entry, `configs/system.example.toml`.
7. **Tests**: `test_model_evidence.py`, `test_integration_alphamissense.py`, and
   `test_capability_matrix.py` additions.
8. **Full suite**: `python3 -m pytest tests` green.

## Error Handling

| Failure mode | Behavior |
|---|---|
| `alphamissense.enabled=false` or `predictions_path=""` | `AlphaMissenseClient.available()==False`; tool raises `AlphaMissenseUnavailableError` with unblock text; capability row `runnable="no"`, `blocker="alphamissense_predictions_missing"`. Nothing fabricated. |
| `predictions_path` set but file missing on disk | Same as above (`available()==False`). |
| TSV header missing a required column | `build_index()` raises `AlphaMissenseUnavailableError` naming the missing column (fail closed). No silent positional parsing. |
| Accession not in dataset | `AlphaMissenseNotFoundError` (`"no AlphaMissense predictions for accession <X>"`). |
| Variant not found for a present accession | `AlphaMissenseNotFoundError` (`"variant <V> not found for <X>"`). |
| `protein_variant` malformed (fails `^[A-Za-z]\d+[A-Za-z]$`) | `ValueError` from `lookup`. |
| Model output with no confidence + no class | `gate_model_claim` returns `HYPOTHESIS` + blocker `model_confidence_missing`; record still emitted, clearly hypothesis-tier. |
| Any model output | `claim_tier` is never `observed`; `to_source_record().evidence_level == "predicted"`; note states "predicted, not observed" + non-clinical caveat. |

## Test Plan

All tests are `unittest`, run via `python3 -m pytest tests`. No network; no real data file.

**`tests/test_model_evidence.py`** (pure unit):
- `gate_model_claim` maps `likely_pathogenic`/`likely_benign` (in `high_classes`) → `PREDICTED_HIGH`;
  `ambiguous` (in `low_classes`) → `PREDICTED_LOW`; unknown non-empty class → `PREDICTED_LOW` with
  a warning; `confidence_value=None, calibration_class=""` → `HYPOTHESIS` + `model_confidence_missing`.
- Assert **no input path yields `ClaimTier.OBSERVED`** (explicit negative test).
- `build_model_evidence(...)` fills `claim_tier`/`warnings`/`blockers` from the gate; round-trips
  `to_dict`/`from_dict`.
- `to_source_record()` sets `source_type="model_prediction"`, `evidence_level="predicted"`,
  `provider="AlphaMissense"`, and stashes the full record under `metadata["model_evidence"]`.
- `write_model_evidence_artifact([...], tmpdir)` writes valid JSON; empty list writes `[]`.

**`tests/test_integration_alphamissense.py`** (fixture file, no network):
- Build a tiny fixture TSV in a `tmp` dir with the verified header and ~3 uniprot_ids, a few
  variants each (sorted by uniprot_id). Point `AlphaMissenseSettings(predictions_path=<fixture>)`.
- `available()` True with fixture, False when `predictions_path=""` and when file removed.
- `build_index()` produces the sidecar JSON; `lookup("P00000","V2L")` returns the right
  `MissensePrediction`; a missing variant and a missing accession each raise
  `AlphaMissenseNotFoundError`; malformed variant raises `ValueError`.
- `AlphaMissenseClient(AlphaMissenseSettings()).lookup(...)` (no path) raises
  `AlphaMissenseUnavailableError` whose message contains the download/config guidance.
- A header missing `am_pathogenicity` raises `AlphaMissenseUnavailableError` from `build_index()`.
- One `@unittest.skipUnless(os.environ.get("GODSGATE_RUN_NETWORK_TESTS"), ...)` placeholder test
  documenting a real-file smoke check (kept skipped by default).

**`tests/test_capability_matrix.py`** additions:
- With default settings (no `predictions_path`), `build_capability_matrix(settings)["rows"]`
  contains a row with `task=="variant_effect_missense"`, `runnable=="no"`,
  `blocker=="alphamissense_predictions_missing"`.
- With `settings.alphamissense.predictions_path` pointed at a fixture TSV, the same row is
  `runnable=="yes"`, `blocker is None`.

## Acceptance Criteria

- [ ] `bioagent/research/model_evidence.py` exists and does **not** import or reuse
      `bioagent/research/evidence_contract.py`; `ClaimTier.OBSERVED` is never assigned by
      `gate_model_claim`/`build_model_evidence` for any input (proven by test).
- [ ] `AlphaMissenseClient` performs a **local keyed lookup** with an on-disk offset index; there
      is **no** invented REST API call; disabled/missing-file states raise
      `AlphaMissenseUnavailableError` with an actionable unblock message.
- [ ] Header parsing is **by column name** with fail-closed behavior when a required column is
      absent (test-proven); thresholds/labels/columns match what was verified in the protocol.
- [ ] `docs/external-tool-sources.md` has an `## AlphaMissense` snapshot with URL(s), access date,
      license (CC-BY 4.0), verified column header, and verified `am_class` thresholds.
- [ ] `predict_variant_effect` is registered as a tool, appears in the agent manifest, and returns
      a `ModelEvidenceRecord.to_dict()` with `claim_tier`, `prediction`, `confidence_*`, and
      `provenance` including `license` and `access_date`.
- [ ] `build_capability_status` includes `variant_effect_missense`; the capability matrix shows it
      `runnable="no"`/`blocker="alphamissense_predictions_missing"` with no file and
      `runnable="yes"` with a fixture file (both test-proven).
- [ ] Emitted model evidence, when turned into a source, carries `evidence_level="predicted"` and a
      non-clinical, "predicted not observed" note; nothing presents a prediction as an observation.
- [ ] `configs/system.example.toml` has a commented `[alphamissense]` section defaulting to a
      blocked (empty-path) state; no secrets or machine-specific paths are committed.
- [ ] `python3 -m pytest tests` is green; no test requires network or the multi-GB data file by
      default (network/real-data tests gated by `GODSGATE_RUN_NETWORK_TESTS`).

## Out of Scope (explicit — do NOT implement here; later specs)

- Any REST-API/hosted-inference model tool (DeepTMHMM/SignalP/DeepLoc, ESM Forge, BioNeMo NIM) —
  those reuse this contract in follow-up specs.
- An opt-in AlphaMissense **downloader** (`gsutil`/HTTP fetch of the multi-GB file). This slice
  requires the user to place the file; only the BLOCKED-with-guidance path is implemented.
- `tabix`/bgzip fast random access; HGVS (`p.Arg175His`) variant parsing; genomic-coordinate
  (`hg38`) lookup — only UniProt-accession + short-form protein-variant lookup is in scope.
- Deep manuscript-narrative integration (auto-writing variant sentences, evidence-graph edges,
  novelty scoring from predictions). This slice emits records + `model_evidence.json` +
  `SourceRecord`s; wiring them into drafting is a later spec.
- The genomic-coordinate/isoform files and non-human predictions.
```
