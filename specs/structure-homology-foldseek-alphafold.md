# Structure-Homology Runner Pack (Foldseek + AlphaFold DB)

## Summary

Add a new **structural-homology** analytical axis to godsgate: the ability to
find protein relatives by 3D structure (which catches remote homologs that
sequence BLAST/DIAMOND and profile HMMs miss), and to obtain a query protein's
predicted structure with no GPU. Two new integrations, wired into the existing
honesty gate so the project may make structural-similarity claims **only when the
tool actually ran**:

1. **AlphaFold DB client** (`bioagent/integrations/alphafold.py`) — a read-only
   REST client. Given a UniProt accession it fetches the precomputed AlphaFold
   model metadata and downloads the structure file (mmCIF or PDB). No GPU, no API
   key. This is the bridge that turns a *sequence/accession* into a *structure*.
   Follows the existing API-client pattern (`bioagent/integrations/uniprot.py` +
   `bioagent/utils.py` HTTP helpers).

2. **Foldseek runner** (`bioagent/integrations/foldseek.py`) — a structural
   similarity search runner that mirrors `bioagent/integrations/blast.py`'s
   **local/remote split**:
   - **local:** `foldseek easy-search <query> <target_db> <out> <tmp>` against a
     configured local Foldseek database (provisioned externally, like BLAST DBs —
     never auto-downloaded).
   - **remote:** the Foldseek Search Server web API
     (submit-ticket → poll → fetch results) when no usable local database — the
     structural analogue of remote NCBI BLAST. Default `remote_mode = "fallback"`.

A new capability check `structure_similarity_search` is added to the post-run
verification honesty gate exactly like the phylogeny / profile-HMM pack did:
capability-conditioned feasibility (feasible only when Foldseek resolves and a
structure input is obtainable) and artifact-conditioned completion (completed iff
the run wrote `analysis/structure_search_summary.json`). A new claim category
`structural_homology` requires this check, so structural claims are gated rather
than asserted for free.

**Scope boundary (decided, do not exceed):** structure *prediction* from sequence
(ESMFold / ColabFold / local AlphaFold) is **explicitly out of scope** — it is
GPU-gated / flaky and is classified BLOCKED-risk in `docs/external-tool-sources.md`.
This pack only *looks up* precomputed AlphaFold-DB structures and *searches* with
Foldseek.

## Constraints & Assumptions

1. **Planner role only / Codex executes.** This file is the complete instruction
   set. The executor has no other context. Follow it exactly; do not invent extra
   behavior.

2. **Honesty is mandatory and is the point of the feature.** The
   `structure_similarity_search` check may be classified `feasible` **only** when
   `build_capability_status()` reports `structure_search.ready == True` **and** a
   structure input is obtainable; it may be classified `completed` **only** when
   the run produced `analysis/structure_search_summary.json` (or the in-memory
   `analysis_summary` carries a `structure_search` key). When Foldseek is not
   resolvable and remote is disabled, the check must be `blocked` with a specific,
   tool-named `blocked_by` reason — never silently feasible, never the generic
   `no_local_tool_integration`. Do not relax any readiness gate. Do not auto-run
   any tool. A remote search that fails at execution time must raise (see Error
   Handling) and must **not** be reported as completed.

3. **Portability.** No absolute paths, no device-specific paths. The Foldseek
   binary is referenced by a configurable name defaulting to the bare command
   (`shutil.which`), exactly like `BlastSettings.blastp_bin`. The local Foldseek
   database is a configurable path defaulting to empty string (= no local DB).

4. **Network boundary.** AlphaFold-DB lookup and remote Foldseek search make
   outbound HTTP requests. There are no API keys. All other behavior is local.
   No test in the always-run suite may hit the network (see Test Plan).

5. **No reference-database download.** This spec never downloads a Foldseek
   database or any AlphaFold bulk data. Local Foldseek search requires the user to
   have provisioned a database path; if it is absent and remote is disabled, the
   capability is honestly `not ready`.

6. **Tools are agent-callable, not auto-run.** This spec adds the runners, the
   registry tools, the capability reporting, and the gate wiring. It does **not**
   change the "plan-only in v1; requires user confirmation" policy in
   `post_run_verification.py`, and it does **not** modify `decide_execution_mode`
   in `bioagent/research/execution.py`. Whether the agent invokes these tools
   during a manuscript run, and the writing of
   `analysis/structure_search_summary.json` during that run, is governed by the
   existing agent/workflow layer and is **out of scope**. The **guaranteed** v1
   behavior change is: `structure_similarity_search` moves `blocked → feasible`
   whenever Foldseek is ready and a structure input exists; the `completed`
   transition is fully wired and tested via the artifact, and fires the moment
   that artifact is written to the run directory.

7. **Perishable external interfaces (executor must verify at implementation
   time).** Two external interfaces below are documented from a 2026-06-28 snapshot
   in `docs/external-tool-sources.md` and may have changed:
   - The **AlphaFold DB** prediction JSON field names (`cifUrl`, `pdbUrl`,
     `entryId`, `uniprotAccession`, `latestVersion`, `globalMetricValue`).
   - The **Foldseek Search Server** API (endpoint paths `/api/ticket`,
     `/api/ticket/{id}`, `/api/result/{id}/0`; the `mode` value `3diaa`; the
     result JSON shape).
   During implementation, verify each against the live service. If a field name or
   endpoint differs, adjust the parsing/requests **inside `AlphafoldClient` /
   `FoldseekController` only** — do **not** change any public method signature, the
   result dataclass shapes, or any other module. If the live services are
   unreachable in the build environment, implement exactly as written here and rely
   on the network-gated integration tests to validate later. The local Foldseek
   path (binary + `easy-search`) is the fully-tested path and must work regardless.

8. **Python / style.** Match existing code: `from __future__ import annotations`,
   `@dataclass` controllers, `subprocess.run(..., check=True,
   capture_output=True, text=True, timeout=...)`,
   `tempfile.TemporaryDirectory(prefix="bioagent-...")`, raise a tool-specific
   `RuntimeError` subclass when unavailable. Target Python 3.11+.

9. **Foldseek `--format-output` columns (executor must confirm).** The local
   parser below expects the exact column order
   `query,target,fident,evalue,bits,qcov,tcov,prob,alntmscore,theader`. These are
   valid Foldseek output columns, but availability of `prob`, `alntmscore`, and
   `theader` can vary by Foldseek release. During implementation run
   `foldseek easy-search -h` (or a tiny smoke search) against the installed
   version; if any of those three columns is unsupported, **remove it from the
   format string and set the corresponding `StructureHit` field to `None`** — do
   this **inside `FoldseekController` only**, keeping the column→field mapping in
   one place (`_LOCAL_FORMAT_COLUMNS`). Do not change the `StructureHit` shape.

**Open questions:** none. All decisions are fixed above.

## Affected Files

Create:
- `bioagent/integrations/alphafold.py` — AlphaFold DB REST client.
- `bioagent/integrations/foldseek.py` — Foldseek local/remote structural search runner.
- `tests/test_structure_controllers.py` — mocked-subprocess + mocked-HTTP unit tests (always run).
- `tests/test_structure_capability_gate.py` — gate behavior tests (always run).
- `tests/test_integration_foldseek.py` — install-gated integration test (skipped unless `foldseek` + a local DB present).
- `tests/test_integration_alphafold.py` — network-gated integration test (skipped unless `GODSGATE_RUN_NETWORK_TESTS` is set).

Modify:
- `bioagent/config.py` — add `AlphafoldSettings`, `FoldseekSettings`; register them
  on `Settings`, in `Settings.load`, and in `settings_to_toml`.
- `bioagent/models.py` — add `AlphaFoldStructure`, `StructureHit`,
  `StructureSearchResult`.
- `bioagent/controller.py` — import + instantiate controllers; add two pipeline methods.
- `bioagent/tools/registry.py` — register two new `ToolSpec`s.
- `bioagent/research/execution.py` — add `structure_search` + `alphafold_db`
  entries to `build_capability_status()`; add the `_foldseek_ready` helper.
- `bioagent/research/post_run_verification.py` — add `CHECK_STRUCTURE`; gate wiring
  (feasibility, completion, artifact mapping, claim category, allowed wording).
- `configs/system.example.toml` — add `[alphafold]` and `[foldseek]` sections.
- `docs/external-tool-sources.md` — annotate the Foldseek + AlphaFold DB rows as
  consumed by this spec, and re-flag the perishable API facts.

Do **not** modify `decide_execution_mode` or any readiness/submission logic.

## Public Interfaces

### `bioagent/config.py` — new settings dataclasses

Add **after** `GeneraxSettings` (ends at current line ~261) and **before**
`HermesSettings` (current line ~264). `field` is already imported.

```python
@dataclass
class AlphafoldSettings:
    enabled: bool = True
    base_url: str = "https://alphafold.ebi.ac.uk"
    prediction_path: str = "/api/prediction/"  # UniProt accession appended verbatim
    structure_format: str = "cif"              # cif | pdb
    timeout_seconds: int = 30
    cache_dir: str = "data/cache/alphafold"


@dataclass
class FoldseekSettings:
    enabled: bool = True
    foldseek_bin: str = "foldseek"
    target_database: str = ""                  # path to a local Foldseek DB; "" = no local DB
    remote_mode: str = "fallback"              # never | fallback | always
    remote_url: str = "https://search.foldseek.com"
    remote_databases: list[str] = field(default_factory=lambda: ["afdb50", "afdb-swissprot", "pdb100"])
    max_target_seqs: int = 100
    evalue_threshold: float = 1e-2
    timeout_seconds: int = 900                 # local easy-search budget
    remote_timeout_seconds: int = 900          # total remote submit+poll+fetch budget
```

On the `Settings` dataclass, add two fields **after**
`generax: GeneraxSettings = field(default_factory=GeneraxSettings)` (current line
~468):

```python
    alphafold: AlphafoldSettings = field(default_factory=AlphafoldSettings)
    foldseek: FoldseekSettings = field(default_factory=FoldseekSettings)
```

In `Settings.load`, add two constructor kwargs **after** the `generax=...` line
(current line ~497), using the same `_filter_known_keys` helper:

```python
            alphafold=AlphafoldSettings(**_filter_known_keys(AlphafoldSettings, raw.get("alphafold", {}))),
            foldseek=FoldseekSettings(**_filter_known_keys(FoldseekSettings, raw.get("foldseek", {}))),
```

In `settings_to_toml`, add two entries to the `sections` dict **after**
`"generax": settings.generax.__dict__,` (current line ~522):

```python
        "alphafold": settings.alphafold.__dict__,
        "foldseek": settings.foldseek.__dict__,
```

### `bioagent/models.py` — new result dataclasses

Add **after** `ReconciliationResult` (ends at current line ~199) and **before**
`FunctionHypothesis` (current line ~202). `dataclass` and `field` are already
imported.

```python
@dataclass
class AlphaFoldStructure:
    uniprot_accession: str
    entry_id: str
    model_version: str
    structure_format: str          # "cif" | "pdb"
    structure_text: str            # the downloaded structure file content
    mean_plddt: float | None       # global pLDDT if available, else None
    source_url: str


@dataclass
class StructureHit:
    target: str                    # e.g. "AF-P12345-F1" or "1abc_A"
    target_description: str
    tm_score: float | None         # alignment TM-score (alntmscore) if available
    evalue: float | None
    probability: float | None      # Foldseek prob column if available
    seq_identity: float | None     # fident, 0-1, if available
    query_coverage: float | None   # qcov, 0-1, if available
    target_coverage: float | None  # tcov, 0-1, if available
    source: str                    # "foldseek_local" | "foldseek_remote"


@dataclass
class StructureSearchResult:
    query_id: str
    source_program: str            # "foldseek"
    backend: str                   # "local" | "remote"
    database: str                  # local DB basename, or comma-joined remote DB names
    hits: list[StructureHit] = field(default_factory=list)
```

### `bioagent/integrations/alphafold.py`

```python
from __future__ import annotations

from dataclasses import dataclass
import urllib.parse

from bioagent.config import AlphafoldSettings
from bioagent.models import AlphaFoldStructure
from bioagent.utils import http_get_json, http_get_text, safe_http_call


class AlphafoldUnavailableError(RuntimeError):
    """Raised when AlphaFold DB lookup is disabled."""


class AlphafoldNotFoundError(RuntimeError):
    """Raised when no AlphaFold model / structure exists for an accession."""


@dataclass
class AlphafoldClient:
    settings: AlphafoldSettings

    def available(self) -> bool:
        return bool(self.settings.enabled)

    def fetch_structure(self, accession: str) -> AlphaFoldStructure:
        ...
```

Behavior of `fetch_structure`:
1. If `not self.settings.enabled`, raise
   `AlphafoldUnavailableError("AlphaFold DB lookup is disabled.")`.
2. `normalized = accession.strip().upper()`. If empty, raise
   `AlphafoldNotFoundError("Empty UniProt accession.")`.
3. Build the metadata URL:
   `meta_url = f"{self.settings.base_url.rstrip('/')}{self.settings.prediction_path}{urllib.parse.quote(normalized)}"`.
4. `payload = safe_http_call(http_get_json, meta_url, timeout=self.settings.timeout_seconds)`.
   The AlphaFold DB prediction endpoint returns a **JSON array**; if `payload` is
   falsy or not a `list` or empty, raise
   `AlphafoldNotFoundError(f"No AlphaFold model for accession '{normalized}'.")`.
5. `record = dict(payload[0] or {})`.
6. Resolve the structure file URL by format:
   - `fmt = self.settings.structure_format.strip().lower()`; if not in
     `{"cif", "pdb"}`, set `fmt = "cif"`.
   - `url_key = "cifUrl" if fmt == "cif" else "pdbUrl"`;
     `structure_url = str(record.get(url_key) or "")`.
   - If empty, fall back to the other format: try the alternate key, and set `fmt`
     accordingly. If still empty, raise
     `AlphafoldNotFoundError(f"AlphaFold record for '{normalized}' has no structure URL.")`.
7. `structure_text = safe_http_call(http_get_text, structure_url, timeout=self.settings.timeout_seconds)`.
   If falsy, raise
   `AlphafoldNotFoundError(f"Could not download AlphaFold structure for '{normalized}'.")`.
8. Return:
   ```python
   AlphaFoldStructure(
       uniprot_accession=str(record.get("uniprotAccession") or normalized),
       entry_id=str(record.get("entryId") or ""),
       model_version=str(record.get("latestVersion") or record.get("modelCreatedDate") or ""),
       structure_format=fmt,
       structure_text=structure_text,
       mean_plddt=_to_float(record.get("globalMetricValue")),
       source_url=structure_url,
   )
   ```
9. Module-level helper:
   ```python
   def _to_float(value) -> float | None:
       try:
           return float(value)
       except (TypeError, ValueError):
           return None
   ```

Executor verify (per Constraint 7): confirm the field names in step 6/8 against a
live `GET https://alphafold.ebi.ac.uk/api/prediction/P00520`; adjust the `.get`
keys here only if they differ.

### `bioagent/integrations/foldseek.py`

```python
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import json
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from bioagent.config import FoldseekSettings
from bioagent.models import StructureHit, StructureSearchResult


# Local easy-search output columns, in order. If the installed Foldseek does not
# support prob / alntmscore / theader, drop them here and the parser adapts.
_LOCAL_FORMAT_COLUMNS = ["query", "target", "fident", "evalue", "bits", "qcov", "tcov", "prob", "alntmscore", "theader"]
_REMOTE_POLL_INTERVAL_SECONDS = 5
_REMOTE_STATUS_TIMEOUT_SECONDS = 30


class FoldseekUnavailableError(RuntimeError):
    """Raised when Foldseek cannot run at all (disabled, or no binary+DB and no remote)."""


class FoldseekPrerequisiteError(RuntimeError):
    """Raised when local search is selected but its prerequisites are missing."""


class FoldseekRemoteError(RuntimeError):
    """Raised when a remote Foldseek search fails to submit, complete, or parse."""


@dataclass
class FoldseekController:
    settings: FoldseekSettings

    def _local_db_present(self) -> bool:
        target = str(self.settings.target_database or "").strip()
        return bool(target) and Path(target).exists()

    def _local_binary_present(self) -> bool:
        return shutil.which(self.settings.foldseek_bin) is not None

    def _remote_mode(self) -> str:
        mode = str(self.settings.remote_mode or "fallback").strip().lower()
        return mode if mode in {"never", "fallback", "always"} else "fallback"

    def _remote_allowed(self) -> bool:
        return self._remote_mode() != "never"

    def available(self) -> bool:
        if not self.settings.enabled:
            return False
        local_ok = self._local_binary_present() and self._local_db_present()
        return local_ok or self._remote_allowed()

    def _should_use_remote(self) -> bool:
        mode = self._remote_mode()
        if mode == "never":
            return False
        if mode == "always":
            return True
        return not (self._local_binary_present() and self._local_db_present())

    def search(self, structure_text: str, structure_format: str = "cif", query_id: str = "query") -> StructureSearchResult:
        ...
```

Behavior of `search`:
1. If `not self.settings.enabled`, raise
   `FoldseekUnavailableError("Foldseek is disabled.")`.
2. If `not str(structure_text or "").strip()`, raise
   `FoldseekPrerequisiteError("No query structure provided.")`.
3. `remote = self._should_use_remote()`.
4. If `not remote`:
   - If not `self._local_binary_present()`, raise
     `FoldseekUnavailableError("Foldseek binary not found in PATH.")`.
   - If not `self._local_db_present()`, raise
     `FoldseekPrerequisiteError(f"No local Foldseek database at '{self.settings.target_database}'.")`.
   - Return `self._local_search(structure_text, structure_format, query_id)`.
5. Else (`remote`): if not `self._remote_allowed()`, raise
   `FoldseekUnavailableError("Foldseek remote search is disabled and no local database is available.")`.
   Return `self._remote_search(structure_text, structure_format, query_id)`.

`_local_search`:
1. `ext = "pdb" if str(structure_format).lower() == "pdb" else "cif"`.
2. In `tempfile.TemporaryDirectory(prefix="bioagent-foldseek-")` (call it `D`):
   - Write `structure_text` to `D/query.<ext>`.
   - `out_path = D/result.m8`, `tmp_path = D/tmp`.
   - `fmt_string = ",".join(_LOCAL_FORMAT_COLUMNS)`.
   - Command:
     ```
     [foldseek_bin, "easy-search", str(query_path), self.settings.target_database,
      str(out_path), str(tmp_path),
      "--format-output", fmt_string,
      "-e", str(self.settings.evalue_threshold),
      "--max-seqs", str(self.settings.max_target_seqs)]
     ```
   - `subprocess.run(command, check=True, capture_output=True, text=True, timeout=self.settings.timeout_seconds)`.
   - If `out_path` does not exist, return
     `StructureSearchResult(query_id=query_id, source_program="foldseek", backend="local", database=Path(self.settings.target_database).name, hits=[])`.
   - Parse `out_path` with `self._parse_local_results(text)` (below).
   - Return `StructureSearchResult(query_id=query_id, source_program="foldseek",
     backend="local", database=Path(self.settings.target_database).name, hits=hits)`.

`_parse_local_results(text)` (tab-separated; skip blank lines; map by
`_LOCAL_FORMAT_COLUMNS` index; tolerate short rows by reading only as many columns
as are present and leaving missing fields `None`):
- Build `idx = {name: i for i, name in enumerate(_LOCAL_FORMAT_COLUMNS)}`.
- For each non-blank line, `cols = line.split("\t")`.
- Define a local helper `get(name)`: return `cols[idx[name]]` if `name in idx and
  idx[name] < len(cols)`, else `None`.
- Build a `StructureHit`:
  - `target = get("target") or ""`,
  - `target_description = get("theader") or ""`,
  - `tm_score = _to_float(get("alntmscore"))`,
  - `evalue = _to_float(get("evalue"))`,
  - `probability = _to_float(get("prob"))`,
  - `seq_identity = _to_float(get("fident"))`,
  - `query_coverage = _to_float(get("qcov"))`,
  - `target_coverage = _to_float(get("tcov"))`,
  - `source = "foldseek_local"`.
  - Skip the row entirely if `target` is empty.
- Use the module-level `_to_float` helper (same as in `alphafold.py`; define a copy
  in this module).

`_remote_search` (best-effort; perishable — see Constraint 7):
1. `base = self.settings.remote_url.rstrip("/")`,
   `ext = "pdb" if str(structure_format).lower() == "pdb" else "cif"`.
2. Build a `multipart/form-data` body with a random boundary
   (`boundary = uuid.uuid4().hex`) containing, in order, using `\r\n` line endings:
   - a file part `name="q"; filename="{query_id}.{ext}"` with `Content-Type:
     chemical/x-cif` (or `chemical/x-pdb`) and body `structure_text`;
   - a field part `name="mode"` with value `3diaa`;
   - one field part `name="database[]"` per entry in
     `self.settings.remote_databases`;
   - the closing `--{boundary}--`.
   Encode the joined string as UTF-8.
3. Submit: `urllib.request.Request(f"{base}/api/ticket", data=body,
   headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
   method="POST")`; open with `timeout=self.settings.remote_timeout_seconds`.
   Wrap in `try/except (urllib.error.URLError, TimeoutError, ValueError,
   json.JSONDecodeError)` → raise
   `FoldseekRemoteError(f"Foldseek remote submission failed: {exc}")`.
   Parse JSON → `ticket`. `ticket_id = str(ticket.get("id") or "")`; if empty raise
   `FoldseekRemoteError("Foldseek remote submission returned no ticket id.")`.
4. Poll: `deadline = time.monotonic() + self.settings.remote_timeout_seconds`;
   `status = str(ticket.get("status") or "")`. While `status not in {"COMPLETE",
   "ERROR"}` and `time.monotonic() < deadline`: `time.sleep(_REMOTE_POLL_INTERVAL_SECONDS)`;
   GET `f"{base}/api/ticket/{urllib.parse.quote(ticket_id)}"` with
   `timeout=_REMOTE_STATUS_TIMEOUT_SECONDS`; on success set `status` from the JSON
   `status` field; on the listed exceptions `continue`.
5. If `status != "COMPLETE"`, raise
   `FoldseekRemoteError(f"Foldseek remote search did not complete (status={status}).")`.
6. Fetch results: GET `f"{base}/api/result/{urllib.parse.quote(ticket_id)}/0"` with
   `timeout=self.settings.remote_timeout_seconds`; same exception → raise
   `FoldseekRemoteError`. Parse JSON → `payload`.
7. `hits = self._parse_remote_results(payload)`.
8. Return `StructureSearchResult(query_id=query_id, source_program="foldseek",
   backend="remote", database=",".join(self.settings.remote_databases), hits=hits)`.

`_parse_remote_results(payload)` — defensive (the result shape is perishable):
- `results = payload.get("results", []) if isinstance(payload, dict) else []`.
- For each `block` in `results` (a dict): iterate `block.get("alignments", [])`;
  each element may itself be a list of alignment dicts or a single alignment dict —
  normalize to a flat list of dicts.
- For each alignment dict `a`, build a `StructureHit` reading with key fallbacks
  (use the first present, else `None`):
  - `target`: `a.get("target")` or `a.get("targetId")` or `a.get("targetname")` or `""`,
  - `target_description`: `a.get("targetHeader")` or `a.get("theader")` or `a.get("description")` or `""`,
  - `tm_score`: `_to_float(a.get("alntmscore"))` or `_to_float(a.get("tmscore"))`,
  - `evalue`: `_to_float(a.get("eval"))` or `_to_float(a.get("evalue"))`,
  - `probability`: `_to_float(a.get("prob"))`,
  - `seq_identity`: `_to_float(a.get("fident"))` or `_to_float(a.get("seqId"))`,
  - `query_coverage`: `_to_float(a.get("qcov"))`,
  - `target_coverage`: `_to_float(a.get("tcov"))`,
  - `source`: `"foldseek_remote"`.
  - Skip if `target` is empty.
- Truncate to `self.settings.max_target_seqs` hits.
- Executor verify (Constraint 7): confirm the result JSON shape against the live
  service and adjust the key fallbacks **inside this method only**.

### `bioagent/controller.py` — wiring

Add imports near the other integration imports (current lines ~22–28):

```python
from bioagent.integrations.alphafold import AlphafoldClient
from bioagent.integrations.foldseek import FoldseekController
```

Add to the `bioagent.models` import (current line 28) the new result types:
`AlphaFoldStructure, StructureSearchResult` (the per-hit `StructureHit` is internal
to the controller and need not be imported here).

In `__post_init__`, **after** `self.generax = GeneraxController(self.settings.generax)`
(current line 65):

```python
        self.alphafold = AlphafoldClient(self.settings.alphafold)
        self.foldseek = FoldseekController(self.settings.foldseek)
```

Add methods **after** `reconcile_gene_tree` (ends current line 148):

```python
    def fetch_alphafold_structure(self, accession: str) -> AlphaFoldStructure:
        return self.alphafold.fetch_structure(accession)

    def run_structure_search(
        self,
        structure: str | None = None,
        accession: str | None = None,
        structure_format: str = "cif",
        query_id: str = "query",
    ) -> StructureSearchResult:
        resolved_structure = structure
        resolved_format = structure_format
        resolved_query = query_id
        if not resolved_structure:
            if not accession:
                raise ValueError("run_structure_search requires either a structure or a UniProt accession.")
            fetched = self.alphafold.fetch_structure(accession)
            resolved_structure = fetched.structure_text
            resolved_format = fetched.structure_format
            resolved_query = accession
        return self.foldseek.search(resolved_structure, structure_format=resolved_format, query_id=resolved_query)
```

### `bioagent/tools/registry.py` — two new ToolSpecs

Register these inside `build_tool_registry`, **immediately after** the
`reconcile_gene_tree` registration block (ends current line ~567) and **before**
the `annotate_domains` block. Handlers return dataclasses (consistent with the
existing phylogeny/profile-HMM handlers).

```python
    registry.register(
        ToolSpec(
            name="fetch_alphafold_structure",
            description="Fetch a precomputed AlphaFold DB structure (mmCIF/PDB) for a UniProt accession. No GPU.",
            parameters={"accession": "str"},
            input_schema={
                "type": "object",
                "required": ["accession"],
                "properties": {"accession": {"type": "string", "description": "UniProt accession, e.g. P00520."}},
                "additionalProperties": False,
            },
            output_schema={
                "type": "object",
                "required": ["uniprot_accession", "structure_format", "structure_text"],
                "properties": {
                    "uniprot_accession": {"type": "string"},
                    "entry_id": {"type": "string"},
                    "model_version": {"type": "string"},
                    "structure_format": {"type": "string"},
                    "structure_text": {"type": "string"},
                    "mean_plddt": {"type": ["number", "null"]},
                    "source_url": {"type": "string"},
                },
            },
            errors=[
                {"type": "AlphafoldUnavailableError", "when": "AlphaFold DB lookup is disabled."},
                {"type": "AlphafoldNotFoundError", "when": "No AlphaFold model or structure exists for the accession."},
            ],
            handler=lambda accession: pipeline.fetch_alphafold_structure(accession),
        )
    )
    registry.register(
        ToolSpec(
            name="run_structure_search",
            description="Search for structural homologs with Foldseek, from a provided structure or a UniProt accession (auto-fetched from AlphaFold DB). Finds remote homologs sequence search misses.",
            parameters={"structure": "str|None", "accession": "str|None", "structure_format": "str|None", "query_id": "str|None"},
            input_schema={
                "type": "object",
                "properties": {
                    "structure": {"type": ["string", "null"], "description": "Query structure text (mmCIF or PDB). If null, accession is required."},
                    "accession": {"type": ["string", "null"], "description": "UniProt accession to fetch the query structure from AlphaFold DB when structure is null."},
                    "structure_format": {"type": ["string", "null"], "description": "cif | pdb; describes the provided structure. Defaults to cif."},
                    "query_id": {"type": ["string", "null"]},
                },
                "additionalProperties": False,
            },
            output_schema={
                "type": "object",
                "required": ["query_id", "source_program", "backend", "hits"],
                "properties": {
                    "query_id": {"type": "string"},
                    "source_program": {"type": "string"},
                    "backend": {"type": "string"},
                    "database": {"type": "string"},
                    "hits": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "target": {"type": "string"},
                                "target_description": {"type": "string"},
                                "tm_score": {"type": ["number", "null"]},
                                "evalue": {"type": ["number", "null"]},
                                "probability": {"type": ["number", "null"]},
                                "seq_identity": {"type": ["number", "null"]},
                                "query_coverage": {"type": ["number", "null"]},
                                "target_coverage": {"type": ["number", "null"]},
                                "source": {"type": "string"},
                            },
                        },
                    },
                },
            },
            errors=[
                {"type": "FoldseekUnavailableError", "when": "Foldseek is disabled, or no local binary+database and remote is disabled."},
                {"type": "FoldseekPrerequisiteError", "when": "Local search selected but the query structure or local database is missing."},
                {"type": "FoldseekRemoteError", "when": "The remote Foldseek search failed to submit, complete, or parse."},
                {"type": "AlphafoldNotFoundError", "when": "accession was given but AlphaFold DB has no structure for it."},
                {"type": "ValueError", "when": "Neither structure nor accession was provided."},
            ],
            handler=lambda structure=None, accession=None, structure_format="cif", query_id="query": pipeline.run_structure_search(
                structure=structure,
                accession=accession,
                structure_format=structure_format or "cif",
                query_id=query_id or "query",
            ),
        )
    )
```

Do **not** add module-level convenience wrappers for these tools (the phylogeny /
profile-HMM / reconciliation tools added none; stay consistent).

### `bioagent/research/execution.py` — capability reporting

1. Add a module-level helper near `_iqtree_binary_ready` (current line ~458):

```python
def _foldseek_ready(settings: Settings) -> bool:
    foldseek = settings.foldseek
    if not foldseek.enabled:
        return False
    target = str(getattr(foldseek, "target_database", "") or "").strip()
    local_ok = shutil.which(foldseek.foldseek_bin) is not None and bool(target) and Path(target).exists()
    remote_ok = str(getattr(foldseek, "remote_mode", "fallback") or "fallback").strip().lower() != "never"
    return bool(local_ok or remote_ok)


def _foldseek_backend(settings: Settings) -> str:
    foldseek = settings.foldseek
    target = str(getattr(foldseek, "target_database", "") or "").strip()
    local_ok = shutil.which(foldseek.foldseek_bin) is not None and bool(target) and Path(target).exists()
    mode = str(getattr(foldseek, "remote_mode", "fallback") or "fallback").strip().lower()
    if mode == "always":
        return "remote"
    if local_ok:
        return "local"
    return "remote" if mode != "never" else "unavailable"
```

(`Path` and `shutil` are already imported at the top of this file.)

2. In `build_capability_status`, add two entries to the `statuses` dict **after**
   the `"reconciliation"` entry (ends current line ~440) and **before**
   `"hermes_inference"`:

```python
        "structure_search": {
            "configured": settings.foldseek.enabled,
            "ready": _foldseek_ready(settings),
            "tool": "Foldseek",
            "backend": _foldseek_backend(settings),
            "remote_mode": str(getattr(settings.foldseek, "remote_mode", "fallback") or "fallback"),
        },
        "alphafold_db": {
            "configured": settings.alphafold.enabled,
            "ready": bool(settings.alphafold.enabled),
            "tool": "AlphaFold DB API",
        },
```

### `bioagent/research/post_run_verification.py` — honesty-gate wiring

1. Add a new check constant after `CHECK_PHYLOGENY` (current line 36):

```python
CHECK_STRUCTURE = "structure_similarity_search"
```

2. Add it to `CONDITIONAL_TOOL_CHECKS` (current line 43):

```python
CONDITIONAL_TOOL_CHECKS = {CHECK_PROFILEHMM, CHECK_PHYLOGENY, CHECK_STRUCTURE}
```

3. Add a `CANDIDATE_TOOLS` entry (inside the dict, current lines ~45–57):

```python
    CHECK_STRUCTURE: ["Foldseek (run_structure_search)", "AlphaFold DB lookup (fetch_alphafold_structure)"],
```

4. Add a `READINESS_CONTRIBUTION` entry (current lines ~59–71):

```python
    CHECK_STRUCTURE: "structural_homology",
```

5. Add a `CLAIM_CATEGORY_PATTERNS` entry (current lines ~73–79):

```python
    "structural_homology": r"\b(structural homolog|structurally similar|structural similarity|structure-based|fold similarity|fold conservation|same fold|tertiary structure|tm[- ]?score|structural superposition)\b",
```

6. Add a `CATEGORY_REQUIRED_CHECKS` entry (current lines ~81–87):

```python
    "structural_homology": [CHECK_STRUCTURE],
```

7. Add an `ALLOWED_WORDING` entry (current lines ~89–96):

```python
    "structural_homology": "describe as a structural-similarity candidate from Foldseek/AlphaFold-DB; do not assert a shared fold or homology without structure-search support",
```

8. In `_classify_check` (current line ~478), add a branch **after** the
   `CHECK_PROFILEHMM` branch (ends current line 500) and **before** the
   `CHECK_SIMILARITY` branch (current line 501). `capability` is already in scope:

```python
    if check == CHECK_STRUCTURE:
        if not bool(_dict(capability.get("structure_search")).get("ready")):
            return {"state": "blocked", "blocked_by": "structure_search_tool_unavailable"}
        if not _structure_input_available(inputs):
            return {"state": "blocked", "blocked_by": "structure_input_unavailable", "inputs_available": False}
        return {"state": "feasible", "expected_artifacts": ["analysis/structure_search_summary.json"], "inputs_available": True}
```

9. In `_check_completed` (current line ~520), add a branch **after** the
   `CHECK_PROFILEHMM` branch (ends current line 545) and **before** the
   `CHECK_CLAIMVAL` branch (current line 546). `analysis = _dict(inputs.analysis_summary)`
   is already in scope:

```python
    if check == CHECK_STRUCTURE:
        if analysis.get("structure_search"):
            return True
        if inputs.run_dir and (Path(inputs.run_dir) / "analysis" / "structure_search_summary.json").exists():
            return True
        return False
```

10. In `_artifact_for_check` (current line ~645), add a branch **before** the final
    `return "analysis/post_run_verification_plan.json"`:

```python
    if check == CHECK_STRUCTURE:
        return "analysis/structure_search_summary.json"
```

11. Add a module-level helper near `_alignment_evidence_available` (current line
    ~704):

```python
def _structure_input_available(inputs: PostRunVerificationInputs) -> bool:
    analysis = _dict(inputs.analysis_summary)
    if analysis.get("structure_query") or analysis.get("record") or analysis.get("structure"):
        return True
    return _homolog_count(inputs.analysis_summary) >= 1
```

12. Update `_allowed_wording` (current line ~638): add `"structural_homology"` to
    the category preference tuple so structural claims get the structural wording:

```python
    for category in ("homology_family", "membrane_effector", "coiled_coil", "novelty", "structural_homology"):
```

No change is needed in `_all_relevant_checks` (it already iterates
`REAL_TOOL_CHECKS | CONDITIONAL_TOOL_CHECKS`) or in the `completed_checks` filter in
`build_post_run_verification_plan` (it already allows `check in CONDITIONAL_TOOL_CHECKS`).
Do **not** add `CHECK_STRUCTURE` to the `NO_TOOL_CHECKS` set or to the existing
`homology_family` / `novelty` required-check lists (keep existing gate outputs for
non-structural runs unchanged).

### `configs/system.example.toml` — new sections

Append **after** the existing `[generax]` section (ends current line 136) and
**before** `[hermes]` (current line 138), mirroring the dataclass defaults:

```toml
[alphafold]
enabled = true
base_url = "https://alphafold.ebi.ac.uk"
prediction_path = "/api/prediction/"
structure_format = "cif"
timeout_seconds = 30
cache_dir = "data/cache/alphafold"

[foldseek]
enabled = true
foldseek_bin = "foldseek"
target_database = ""              # path to a local Foldseek DB; empty uses remote
remote_mode = "fallback"          # never | fallback | always
remote_url = "https://search.foldseek.com"
remote_databases = ["afdb50", "afdb-swissprot", "pdb100"]
max_target_seqs = 100
evalue_threshold = 0.01
timeout_seconds = 900
remote_timeout_seconds = 900
```

### `docs/external-tool-sources.md` — provenance update

In section 3a, append to the **Foldseek** row's "Verify" cell and the
**AlphaFold DB API** row's "Verify" cell a note:
`consumed by specs/structure-homology-foldseek-alphafold.md (re-verify remote API + AFDB JSON shape before executing)`.
Add one sentence under "Caveats & Review Notes" item 1 listing
`Foldseek Search Server API shape` and `AlphaFold DB prediction JSON field names`
as perishable facts to re-verify. Do not restructure the file.

## Implementation Plan

Steps 1–4 are independent and may run in parallel; 5–7 depend on them.

1. **config.py** — add `AlphafoldSettings`, `FoldseekSettings`; wire into
   `Settings`, `Settings.load`, `settings_to_toml`. Add the
   `configs/system.example.toml` sections.
2. **models.py** — add `AlphaFoldStructure`, `StructureHit`, `StructureSearchResult`.
3. **Controllers** — create `alphafold.py` and `foldseek.py`.
4. **controller.py** — imports, `__post_init__` instantiation, two pipeline methods.
5. **registry.py** — register the two `ToolSpec`s (depends on 4).
6. **execution.py** — `_foldseek_ready`/`_foldseek_backend` helpers, two `statuses`
   entries (depends on 1).
7. **post_run_verification.py** — the gate wiring (depends on 6). This converts
   `blocked → feasible/completed`. Do it last and test it hardest.
8. **docs/external-tool-sources.md** — provenance annotation.
9. **Tests** — unit, gate, and (skipped-by-default) integration tests.

## Error Handling

| Failure mode | Behavior |
|---|---|
| AlphaFold lookup disabled (`alphafold.enabled = false`) | `AlphafoldClient.fetch_structure` raises `AlphafoldUnavailableError`. Capability `alphafold_db.ready = false`. |
| AlphaFold has no model / empty array / missing structure URL / download fails | `AlphafoldNotFoundError`. |
| `run_structure_search` called with neither `structure` nor `accession` | `ValueError` from the pipeline method (binary never invoked). |
| Foldseek disabled (`foldseek.enabled = false`) | `FoldseekController.search` raises `FoldseekUnavailableError`. Capability `structure_search.ready = false`. Gate: `CHECK_STRUCTURE → blocked / "structure_search_tool_unavailable"`. |
| Empty query structure text | `FoldseekPrerequisiteError("No query structure provided.")`. |
| Local selected but binary absent | `FoldseekUnavailableError("Foldseek binary not found in PATH.")`. |
| Local selected but no local DB | `FoldseekPrerequisiteError("No local Foldseek database at '<path>'.")`. |
| Local Foldseek runs but writes no `result.m8` | Return an empty-`hits` `StructureSearchResult` (not an error). |
| Local Foldseek non-zero exit | `subprocess.CalledProcessError` (from `check=True`) propagates — do not swallow (consistent with `AlignmentController`/`IqtreeController`). |
| Local Foldseek exceeds timeout | `subprocess.TimeoutExpired` propagates (consistent with existing controllers). |
| Remote submit/poll/result HTTP failure, no ticket id, non-COMPLETE status, or unparseable result | `FoldseekRemoteError` with a specific message. Never returns fake hits; the run is therefore never marked `completed`. |
| Foldseek not resolvable and `remote_mode = never` | `available()` is false; capability `structure_search.ready = false`; gate stays `blocked / "structure_search_tool_unavailable"`. |
| Foldseek ready but no structure input (no record/accession/homolog) | Gate: `CHECK_STRUCTURE → blocked / "structure_input_unavailable"`, `inputs_available = false`. |

## Test Plan

All tests use `unittest` (match `tests/test_integration_alignment.py` and
`tests/test_post_run_verification_planner.py`). No always-run test hits the network
or requires Foldseek installed.

**`tests/test_structure_controllers.py` (unit; always run):**

- `AlphafoldClient.fetch_structure`:
  - Patch `bioagent.integrations.alphafold.http_get_json` to return
    `[{"cifUrl": "https://x/AF-P1-F1.cif", "entryId": "AF-P1-F1-model_v4",
    "uniprotAccession": "P1", "latestVersion": 4, "globalMetricValue": 91.2}]` and
    `http_get_text` to return `"data_AF\n#"`. Assert the returned
    `AlphaFoldStructure` has `structure_format == "cif"`, `structure_text` non-empty,
    `mean_plddt == 91.2`, `source_url` set.
  - With `http_get_json` returning `[]` (or `None`), assert `AlphafoldNotFoundError`.
  - With `settings.enabled = False`, assert `AlphafoldUnavailableError`.
  - With a record having only `pdbUrl` and `structure_format="cif"`, assert it falls
    back to `fmt == "pdb"` and downloads from `pdbUrl`.
- `FoldseekController` (local path), patching
  `bioagent.integrations.foldseek.shutil.which` to return a path and
  `subprocess.run` so it writes a fixture `result.m8` into the controller's temp
  dir (use a `side_effect` that locates the `--format-output` argument's sibling
  output path from the command list and writes a 2-line TSV matching
  `_LOCAL_FORMAT_COLUMNS`). Use a `target_database` pointing at an existing temp
  file so `_local_db_present()` is true and `remote_mode="never"`. Assert the
  parsed `StructureHit` fields: `target`, `target_description` (from `theader`),
  `tm_score` (from `alntmscore`), `evalue`, `probability`, `seq_identity`,
  `query_coverage`, `target_coverage`, `source == "foldseek_local"`. Assert a row
  whose `target` column is empty is skipped, and a short row (fewer columns) yields
  `None` for the missing fields without raising.
- `FoldseekController.search` raises `FoldseekUnavailableError` when
  `enabled=False`; `FoldseekPrerequisiteError` for empty structure text; and, with
  `remote_mode="never"` + no local DB, `FoldseekUnavailableError` /
  `FoldseekPrerequisiteError` per the branch in `search` step 4 (binary present, DB
  missing → prerequisite; binary missing → unavailable).
- `_should_use_remote`: assert `never → False`, `always → True`, and `fallback →
  True` only when binary or DB is missing (patch `shutil.which` / DB path
  accordingly).
- `_parse_remote_results`: feed a fixture
  `{"results": [{"db": "afdb50", "alignments": [[{"target": "AF-P2-F1",
  "eval": 1e-9, "prob": 0.99, "alntmscore": 0.8, "fident": 0.4,
  "targetHeader": "kinase"}]]}]}` and assert one `StructureHit` with
  `source == "foldseek_remote"`, `tm_score == 0.8`, `target_description == "kinase"`.
  Feed `{}` and assert `[]`.

**`tests/test_structure_capability_gate.py` (gate; always run):**

- Build a `Settings()`; monkeypatch `bioagent.research.execution.shutil.which` so
  `foldseek` resolves, set `settings.foldseek.target_database` to an existing temp
  file and `remote_mode="never"`; call `build_capability_status(settings)` and
  assert `structure_search.ready is True`, `structure_search.backend == "local"`,
  `alphafold_db.ready is True`.
- With `shutil.which` returning `None` and `remote_mode="never"`, assert
  `structure_search.ready is False`, `backend == "unavailable"`.
- With `shutil.which` returning `None` and `remote_mode="fallback"`, assert
  `structure_search.ready is True`, `backend == "remote"`.
- Construct `PostRunVerificationInputs` (import from
  `bioagent.research.post_run_verification`) supplying all required fields with
  minimal values (`request_text=""`, `intent_contract=None`, `readiness_tiers={}`,
  `submission_readiness={}`, `evidence_check={}`, `novelty_check={}`,
  `execution_decision={}`, `analysis_summary={...}`, `execution_summary={}`,
  `capability_status={...}`, `claims=[]`, `novelty_claims=[]`, `manuscript_text=""`).
  - With `capability_status={"structure_search": {"ready": True}}` and
    `analysis_summary={"record": {"identifier": "P1"}}`, assert
    `_classify_check(CHECK_STRUCTURE, inputs, set())["state"] == "feasible"`.
  - With `structure_search.ready=False`, assert `state == "blocked"` and
    `blocked_by == "structure_search_tool_unavailable"` (**not**
    `no_local_tool_integration`).
  - With `structure_search.ready=True` but `analysis_summary={}` (no record, no
    homologs), assert `state == "blocked"`, `blocked_by == "structure_input_unavailable"`,
    `inputs_available is False`.
  - Completion: set `run_dir` to a tempdir containing
    `analysis/structure_search_summary.json`; assert
    `_classify_check(CHECK_STRUCTURE, inputs, set())["state"] == "completed"`.
  - Claim category: assert `_detect_categories("X is structurally similar to a
    known kinase fold")` contains `"structural_homology"`, and that
    `_required_checks_for_categories({"structural_homology"})` equals
    `{CHECK_STRUCTURE}`.
- Regression: assert `CHECK_TOPOLOGY` and `CHECK_COILEDCOIL` are still
  `blocked / "no_local_tool_integration"`, and that `CHECK_PHYLOGENY` /
  `CHECK_PROFILEHMM` behavior is unchanged.

**`tests/test_integration_foldseek.py` (install-gated):**
- `@unittest.skipUnless(shutil.which("foldseek") and os.environ.get("GODSGATE_FOLDSEEK_DB"), "Foldseek or test DB not available")`.
- Provide a tiny PDB/CIF query, set `target_database` to `GODSGATE_FOLDSEEK_DB`,
  `remote_mode="never"`, run `FoldseekController.search`, assert a
  `StructureSearchResult` with `backend == "local"` (hits may be empty).

**`tests/test_integration_alphafold.py` (network-gated):**
- `@unittest.skipUnless(os.environ.get("GODSGATE_RUN_NETWORK_TESTS"), "network tests disabled")`.
- Call `AlphafoldClient(AlphafoldSettings()).fetch_structure("P00520")`; assert a
  non-empty `structure_text` and `structure_format in {"cif", "pdb"}`.

**Full suite:** run `python -m pytest -q` and confirm no existing test regresses —
in particular `tests/test_research_execution.py` and any post-run-verification test,
since `build_capability_status` and `post_run_verification` are modified. Also
confirm `Settings.load` still round-trips `configs/system.example.toml` (the example
config must parse with the two new sections).

## Acceptance Criteria

- [ ] `bioagent/integrations/alphafold.py` and `bioagent/integrations/foldseek.py`
      exist with the controllers/clients and error classes named above; Foldseek
      gates on `shutil.which` + local DB presence + `remote_mode`.
- [ ] `AlphafoldSettings`, `FoldseekSettings` exist in `config.py`, are fields on
      `Settings`, are constructed in `Settings.load` via `_filter_known_keys`, and
      appear in `settings_to_toml`'s `sections` dict.
- [ ] `configs/system.example.toml` has `[alphafold]` and `[foldseek]` sections
      matching the dataclass defaults; the example config still loads via
      `Settings.load` and round-trips through `settings_to_toml`.
- [ ] `AlphaFoldStructure`, `StructureHit`, `StructureSearchResult` exist in
      `models.py`.
- [ ] `AutonomousBioPipeline` instantiates `self.alphafold`, `self.foldseek`, and
      exposes `fetch_alphafold_structure` and `run_structure_search`.
- [ ] The tool registry exposes `fetch_alphafold_structure` and
      `run_structure_search` with the input/output schemas and `errors` above;
      `registry.manifest()` lists both.
- [ ] `build_capability_status()` returns `structure_search` (with `configured`,
      `ready`, `backend`, `remote_mode`) and `alphafold_db` (with `configured`,
      `ready`) entries; `structure_search.ready` reflects actual binary + local-DB
      + remote-mode resolution.
- [ ] `CONDITIONAL_TOOL_CHECKS` contains `CHECK_STRUCTURE`; `NO_TOOL_CHECKS` is
      unchanged (still `{CHECK_TOPOLOGY, CHECK_COILEDCOIL, CHECK_SYNTENY,
      CHECK_PARTNER}`).
- [ ] With Foldseek ready and a structure input present, `_classify_check(CHECK_STRUCTURE, …)`
      returns `feasible`; with Foldseek not ready it returns `blocked` with
      `structure_search_tool_unavailable`; with Foldseek ready but no input it
      returns `blocked` with `structure_input_unavailable` (never
      `no_local_tool_integration`).
- [ ] When `analysis/structure_search_summary.json` exists in `run_dir`,
      `CHECK_STRUCTURE` classifies as `completed`.
- [ ] A claim containing structural-homology wording triggers the
      `structural_homology` category, which requires `CHECK_STRUCTURE` and yields
      the structural allowed-wording; non-structural runs' gate output is unchanged.
- [ ] A remote Foldseek failure raises `FoldseekRemoteError` and never yields a
      `completed` classification or fabricated hits.
- [ ] All new tests pass; the full existing suite passes with no regressions.
- [ ] No absolute or device-specific paths are introduced; the Foldseek binary and
      DB are configurable; structure prediction (ESMFold/ColabFold) is **not**
      added.
- [ ] `decide_execution_mode` and all readiness/submission logic are unchanged.
