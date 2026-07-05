# AI-Model Tools — Master Implementation Plan (Tiers 2–4)

## Summary

`docs/ai-model-tools-value-plan.md` explains *why* each AI/ML-model tool earns a
place in Godsgate and *which* of three integration modes (A precomputed-lookup,
B hosted-API, C local-execution) it uses, all behind one cross-cutting **Shared
Evidence Contract**. This document is the *implementation* counterpart: the exact,
self-contained, file-level plan to build every remaining tool in that value plan,
in one dependency-ordered sequence of mergeable slices.

**Prerequisites already shipped on this branch** (do not re-implement): the
**Model Evidence Contract** (`bioagent/research/model_evidence.py`:
`ClaimTier`, `TierPolicy`, `ModelEvidenceRecord`, `gate_model_claim`,
`build_model_evidence`, `write_model_evidence_artifact`) and **AlphaMissense**
(`bioagent/integrations/alphamissense.py` + `predict_variant_effect` tool +
`variant_effect_missense` capability row). These correspond to value-plan §8
items #1 and #2. See `specs/model-evidence-contract-and-alphamissense.md` for the
canonical pattern every slice below imitates.

**What this plan delivers**, in order:

| Slice | Value-plan item | Mode | Gap closed |
|---|---|---|---|
| **0** | prerequisite for all B/C tools | — | Shared Mode-B auth-gate base + Mode-C capability gate (GPU/weights/license) |
| **1** | §4 protein-feature pack | B | topology / signal-peptide / localization (DeepTMHMM, SignalP 6.0, DeepLoc 2.1) |
| **2** | §5/§8 function-without-homology | C (CPU) | EC/GO function prediction (CLEAN + pluggable best-in-class; DeepFRI) |
| **3** | §4 BioNeMo NIM | B | hosted complex+affinity (Boltz-2), folding (OpenFold3), genomic FM (Evo 2) |
| **4** | §5 fold-when-not-in-AFDB | B/C | single-sequence / MSA structure prediction (ESMFold2, ColabFold, OpenFold3) → Foldseek |
| **5** | §3/§4 embeddings + metagenomic structure | B / A | ESM C/ESM3 embeddings (biohub.ai / legacy Forge naming) + ESM Atlas lookup |
| **6** | §5 local complex predictors | C | Boltz-2 (open weights) + Chai-1/Chai-1r local |
| **7** | §6 design mode (gated) | C | RFdiffusion / ProteinMPNN / DiffDock — **hypothesis-only, biosecurity-gated** |
| **8** | §6 gated-last + track-only | C | AlphaFold 3 weights (request-only) + track-only rows (GigaTIME, Parabricks/DeepVariant, Evo 2-beyond-lookup) |

Each slice is a **standalone mergeable unit** with its own tests. Slice 0 must land
first; Slices 1–8 depend on Slice 0 and otherwise on nothing but each other where
noted. Every slice reuses the already-shipped evidence contract — **no model tool
emits a claim that is not a typed, scored, source-traced `ModelEvidenceRecord`, and
no model output is ever `ClaimTier.OBSERVED`.**

---

## Constraints & Assumptions (global — apply to every slice)

1. **Honesty gate is non-negotiable.** A missing API key/401/403, an unaccepted
   license, or a missing GPU/weights is a **`BLOCKED`** capability with a
   shortest-path-to-unblock message — never a crash, never a silent empty result,
   never a fabricated value. This mirrors the literature-connector and Galaxy
   `auth_required_{401,403}` convention already in the tree
   (`bioagent/integrations/galaxy.py`, `bioagent/galaxy_capabilities/matrix.py:180`).
2. **Every model output flows through the shipped contract.** Controllers call
   `build_model_evidence(...)` → `ModelEvidenceRecord`; the record's
   `to_source_record()` yields `evidence_level="predicted"`; artifacts land in
   `<analysis_dir>/model_evidence.json` via `write_model_evidence_artifact`.
   `ClaimTier.OBSERVED` is **never** assigned to a model output.
3. **Local-first / often GPU-free.** Modes A and B require no local GPU. Mode C
   (local execution) is **off by default** and capability-gated. Installing
   Godsgate never pulls GPU/weights automatically.
4. **No auto-download of weights or multi-GB data.** Every Mode-C tool blocks with
   download/install guidance until the user places weights and sets the config
   path, exactly like AlphaMissense.
5. **Stdlib-first networking.** Reuse `bioagent/utils.py`
   (`http_get_json`, `http_get_text`, `safe_http_call`) and
   `bioagent/integrations/http_client.py` (rate limiter + retry). Add one new
   POST helper (Slice 0). Do **not** add `requests`/`httpx`. Third-party model
   SDKs (`pybiolib`, `esm`, `boltz`, `chai_lab`) are **optional imports** guarded
   by `try/except ImportError` that degrade to a `BLOCKED` capability — they are
   never hard dependencies of the core package and never imported at module top of
   any always-loaded module.
6. **Config pattern is fixed.** Each slice adds a `@dataclass ...Settings` in
   `bioagent/config.py`, a field on `Settings`, a `_filter_known_keys(...)` line in
   `Settings.load()`, an entry in the `settings_to_toml` `sections` dict, an env
   override in `_apply_environment_overrides` when it carries a secret, and a
   commented block in `configs/system.example.toml`. All mirror the existing
   `alphafold`/`alphamissense`/`foldseek` blocks exactly.
7. **Capability surfacing is fixed.** Each capability adds one key to the `statuses`
   dict returned by `build_capability_status(settings)` in
   `bioagent/research/execution.py` (shape `{"configured","ready","tool","blocker"}`).
   `bioagent/galaxy_capabilities/matrix.py:_local_rows` then emits a row with
   `runnable="yes"/"no"` and the blocker automatically — **no change to `matrix.py`
   is required for any slice.**
8. **Tool surfacing is fixed.** Each tool adds a `ToolSpec` inside
   `build_tool_registry(pipeline)` (`bioagent/tools/registry.py`, before the final
   `return registry` at ~L867) plus a module-level convenience wrapper after it,
   and a controller method on `AutonomousBioPipeline`
   (`bioagent/controller.py`, next to `predict_variant_effect` at L174 and the
   client instantiations at L84–86).
9. **Tests: `python3 -m pytest tests`** (Makefile `test`). Unit tests are hermetic
   (no network, no weights). Any test hitting a live service or real weights is
   `@unittest.skipUnless(os.environ.get("GODSGATE_RUN_NETWORK_TESTS"), ...)`
   (see `tests/test_integration_alphafold.py`). Boundary tests mock the SDK/HTTP
   call and assert parsing + gating + BLOCKED behavior.
10. **Non-clinical / non-therapeutic caveats** propagate into every emitted record's
    `notes` (the contract already appends "predicted, not observed"; each tool adds
    its own domain caveat — e.g. affinity is "not a therapeutic claim").

**Open questions (each has a stated default — implement the default unless the user
overrides):**

- **OQ-1 (BioNeMo host).** The hosted BioNeMo NIM base host is assumed
  `https://health.api.nvidia.com` with per-model paths `/v1/biology/mit/boltz2/predict`,
  `/v1/biology/openfold/openfold3/predict`, `/v1/biology/arc/evo2/...`. **Verify the
  exact host + paths in the Verification Protocol; the local self-hosted Boltz-2 NIM path
  documented on 2026-07-05 was `POST /biology/mit/boltz2/predict` without `/v1`. Make host
  and paths config fields (`base_url`, `*_path`) so a change is a config edit, not a code
  change.**
- **OQ-2 (NIM sync vs async).** Some NIMs return a `202` + polling URL, others return
  the result inline. Implement **both**: if the response is `202` with a status URL,
  poll like `FoldseekController._remote_search` does; else parse inline. Default poll
  interval 5s, deadline `timeout_seconds`.
- **OQ-3 (function-prediction backend).** Default backend is `clean`; `deepfri` is the
  alternate. The interface is backend-agnostic so a 2025/2026 best-in-class model
  (EC-LMGraph, ESMC-SAE, CLEAN 2.0, CLEAN-Contact — see Verification Protocol) can be
  added as a third backend later without changing the tool/record shape.
- **OQ-4 (Chai-1 license).** The current Chai-1 README says code **and model weights**
  are Apache-2.0, but earlier planner notes flagged conflicting reports about local
  weights vs commercial web use. Default posture remains conservative: treat Chai-1
  local weights as **license-gated** (`chai1_license_accepted=false` blocks) and record
  the verified `LICENSE`, README license text, and any relevant issue/discussion in the
  snapshot before enabling commercial use.

---

## Executor Verification Protocol (MANDATORY before writing each slice's parsing/auth code)

Every external fact below is perishable. Before implementing a slice, open the cited
source, confirm the fact, and **append a snapshot subsection to
`docs/external-tool-sources.md`** (this doc is executor-owned provenance, matching the
existing `## AlphaMissense` subsection style: access date `YYYY-MM-DD`, URL, auth model,
license, request/response shape or CLI invocation). If a fact has changed, **implement
against the verified reality and keep the config field, not a hardcoded constant.**
Fail closed: an unverified auth model, endpoint, or license is `BLOCKED`, never a guess.

**Planner-verified on 2026-07-05** (re-verify; do not assume still current):

| Tool | Fact verified 2026-07-05 | Source |
|---|---|---|
| DeepTMHMM | DTU page links BioLib; web service is free to use, while commercial users running the software on their own servers need a commercial license via `licensing@biolib.com`. Verify exact `pybiolib` app id and CLI flags before implementation. | https://services.healthtech.dtu.dk/services/DeepTMHMM-1.0/ , https://dtu.biolib.com/DeepTMHMM , https://pypi.org/project/pybiolib/ |
| SignalP 6.0 | Web service is available; portable package has an academic download page and asks other users to contact the DTU software package manager. Treat packaged/local/commercial use as license-gated unless a current snapshot says otherwise; also verify the BioLib app id. | https://services.healthtech.dtu.dk/services/SignalP-6.0/ |
| DeepLoc 2.1 | **Web server free for all incl. commercial**; downloadable version commercial-licensed; academic download free. | https://services.healthtech.dtu.dk/services/DeepLoc-2.1/ |
| NVIDIA BioNeMo NIM | Hosted at `build.nvidia.com` (Boltz-2, OpenFold3, Evo 2), **NVIDIA/NGC API key** required (`Authorization: Bearer nvapi-...`); same NIM self-hostable via `nvcr.io/nim/mit/boltz2`. Local NIM path `POST /biology/mit/boltz2/predict`, body `{"polymers":[{"id","molecule_type","sequence"}], "recycling_steps","sampling_steps","diffusion_samples","step_scale","output_format"}`, response `{"structures":[{"format","structure"}], "confidence_scores":[...]}`. | https://docs.nvidia.com/nim/bionemo/boltz2/latest/ , https://docs.nvidia.com/nim/bionemo/openfold3/latest/overview.html , https://build.nvidia.com/explore/biology |
| Boltz-2 (local) | **MIT license, code + weights, academic + commercial**; `pip install boltz`, CLI `boltz predict`; GPU strongly recommended (CPU possible, ~unusable slow); affinity outputs `affinity_pred_value` + `affinity_probability_binary`. | https://github.com/jwohlwend/boltz , https://pypi.org/project/boltz/ |
| Chai-1 / Chai-1r | `chai_lab` Python package; README currently says **Apache-2.0 for code + weights**, but keep the implementation license-gated until the executor snapshots README + `LICENSE` + any conflicting issue/discussion. | https://github.com/chaidiscovery/chai-lab |
| ESM (ESM C / ESM3 / ESMFold2) | `pip install esm`; API surface moved from Forge branding toward **biohub.ai** (token via `token=` arg); `esmc_client(...)`, `ESM3ForgeInferenceClient`, `SequenceStructureForgeInferenceClient` (ESMFold2). **ESM C/ESMC 300M under Cambrian Open License**; ESM3/ESMC-600M weights non-commercial; API credits/terms must be re-verified. | https://github.com/Biohub/esm , https://www.evolutionaryscale.ai/policies/cambrian-open-license-agreement |
| CLEAN / DeepFRI | CLEAN = contrastive EC prediction (`tttianhao/CLEAN`) with a bundled **non-exclusive research-use license** and large pretrained files; CLEAN 2.0/newer best-in-class methods exist — re-verify before committing default. DeepFRI = BSD-3, GCN GO/EC, seq or structure, CPU-tolerable. | https://github.com/tttianhao/CLEAN , https://github.com/flatironinstitute/DeepFRI |
| ESM Atlas | Metagenomic predicted structures; **public API flagged flaky/SSL** — best-effort lookup behind fail-closed check only. | https://esmatlas.com |
| AlphaFold 3 | Weights **request-only, non-commercial-only**, must be received directly from Google, may not be shared; output terms separate. Most restrictive folding model. | https://github.com/google-deepmind/alphafold3/blob/main/WEIGHTS_TERMS_OF_USE.md |
| RFdiffusion / ProteinMPNN | RFdiffusion is BSD-style/free for nonprofit and for-profit use; ProteinMPNN is MIT. Design outputs require biosecurity review + explicit non-validation language. | https://github.com/RosettaCommons/RFdiffusion , https://github.com/dauparas/ProteinMPNN |

---

## SLICE 0 — Shared model-service infrastructure (prerequisite; land first)

**Goal.** Provide the two reusable primitives every later slice depends on so no slice
re-invents auth-gating or GPU/weights/license checks: (0A) a Mode-B credentialed
remote-inference base, and (0B) a Mode-C local-capability gate. Plus one shared POST
helper and the env-override wiring.

### 0A + 0B + shared helpers — Affected Files

Create:
- `bioagent/integrations/model_service.py` — Mode-B base: exceptions + auth helpers.
- `bioagent/integrations/local_models.py` — Mode-C base: GPU/weights/license gate.
- `tests/test_model_service.py` — unit tests for auth-gating helpers (no network).
- `tests/test_local_models.py` — unit tests for the local-capability gate (no weights).

Modify:
- `bioagent/utils.py` — add `http_post_json(...)`.
- `bioagent/config.py` — env overrides in `_apply_environment_overrides` for the three
  secret-bearing settings introduced by later slices (add the reads now; the settings
  fields are added by their own slices — guard with `getattr` so this slice merges
  independently). See Public Interfaces.

Delete: none.

### 0A — `bioagent/integrations/model_service.py` (Public Interfaces)

```python
from __future__ import annotations
from typing import Any

class ModelServiceDisabledError(RuntimeError):
    """Raised when a Mode-B model service is disabled in config."""

class ModelServiceAuthError(RuntimeError):
    """Missing/invalid credentials. Carries a capability blocker string."""
    def __init__(self, message: str, *, blocker: str = "auth_required") -> None:
        super().__init__(message)
        self.blocker = blocker

class ModelServiceRequestError(RuntimeError):
    """Request failed after retries (non-auth). Carries the last HTTP status if any."""
    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status

class ModelServiceNotFoundError(RuntimeError):
    """The service ran but returned no result for the input (clean empty, not a fabrication)."""

def auth_blocker(status: int | None) -> str:
    """401 -> 'auth_required_401'; 403 -> 'auth_required_403'; None -> 'service_unreachable';
    otherwise 'http_error_<status>'."""

def bearer_headers(token: str, *, accept: str = "application/json") -> dict[str, str]:
    """{'Authorization': f'Bearer {token}', 'Accept': accept, 'Content-Type': 'application/json'}."""

def require_credential(token: str, *, service: str, env_var: str, console_url: str) -> str:
    """Return the stripped token, or raise ModelServiceAuthError(blocker='auth_required') whose
    message is the shortest path to unblock, e.g.:
    '<service> requires an API key. Create one at <console_url> and set <env_var> (or the
     corresponding config key).' Never returns empty string."""

def remote_readiness(*, enabled: bool, has_credential: bool, extra_ready: bool = True
) -> tuple[bool, str | None]:
    """(ready, blocker). Precedence: not enabled -> (False, 'disabled');
    not has_credential -> (False, 'auth_required'); not extra_ready -> (False, 'service_unconfigured');
    else (True, None)."""
```

### 0B — `bioagent/integrations/local_models.py` (Public Interfaces)

```python
from __future__ import annotations
import shutil
from pathlib import Path

class LocalModelUnavailableError(RuntimeError):
    """Raised when a Mode-C tool is disabled, missing weights, unlicensed, or GPU-blocked.
    Message MUST contain the shortest path to unblock."""
    def __init__(self, message: str, *, blocker: str) -> None:
        super().__init__(message)
        self.blocker = blocker

def gpu_available() -> bool:
    """Honest, dependency-free GPU probe: True iff `shutil.which('nvidia-smi')` is not None
    AND `nvidia-smi -L` exits 0 listing >=1 GPU (subprocess, 5s timeout, capture, never raises).
    Do NOT import torch at module top; if torch is importable, ALSO accept torch.cuda.is_available()."""

def paths_present(*paths: str) -> bool:
    """True iff every non-empty path in `paths` exists on disk. Empty string => treated as absent."""

def local_model_readiness(*, enabled: bool, weights_present: bool, license_accepted: bool,
    needs_gpu: bool, gpu_ok: bool | None = None
) -> tuple[bool, str | None]:
    """(ready, blocker). Precedence (first failing wins):
    not enabled -> 'disabled'; not weights_present -> 'weights_missing';
    not license_accepted -> 'license_not_accepted';
    needs_gpu and not (gpu_ok if gpu_ok is not None else gpu_available()) -> 'gpu_unavailable';
    else (True, None)."""
```

### 0 — `bioagent/utils.py` (add)

```python
def http_post_json(url: str, payload: dict, timeout: int = 60,
                   headers: dict[str, str] | None = None) -> Any:
    """POST json.dumps(payload) with headers (default Content-Type application/json),
    urllib only, return parsed JSON. Raises urllib.error.HTTPError on non-2xx (callers
    classify via auth_blocker). Mirrors http_get_json's urllib usage."""
```

### 0 — `bioagent/config.py` (env overrides — add to `_apply_environment_overrides`)

```python
    ngc_key = os.environ.get("GODSGATE_NGC_API_KEY", "").strip()
    if ngc_key and hasattr(settings, "bionemo"):
        settings.bionemo.api_key = ngc_key
    biolib_token = os.environ.get("GODSGATE_BIOLIB_TOKEN", "").strip()
    if biolib_token and hasattr(settings, "protein_features"):
        settings.protein_features.biolib_token = biolib_token
    esm_token = (
        os.environ.get("GODSGATE_BIOHUB_API_TOKEN", "").strip()
        or os.environ.get("GODSGATE_ESM_FORGE_TOKEN", "").strip()
    )
    if esm_token and hasattr(settings, "esm"):
        settings.esm.token = esm_token
```
(The `hasattr` guards let Slice 0 merge before Slices 1/3/5 add the fields.
`GODSGATE_ESM_FORGE_TOKEN` is a legacy alias; prefer `GODSGATE_BIOHUB_API_TOKEN`
for new installs.)

### 0 — Error Handling

| Failure | Behavior |
|---|---|
| Empty token passed to `require_credential` | `ModelServiceAuthError(blocker='auth_required')` with unblock text. |
| HTTP 401/403 from a service | caller catches `HTTPError`, maps via `auth_blocker` → `auth_required_401/403`, raises `ModelServiceAuthError`. |
| HTTP 5xx/timeout | `http_client` retries; exhausted → `ModelServiceRequestError(status=...)`. |
| `nvidia-smi` absent or errors | `gpu_available()` returns `False` (never raises). |

### 0 — Test Plan (`tests/test_model_service.py`, `tests/test_local_models.py`; no network/weights)

- `auth_blocker(401)=='auth_required_401'`, `auth_blocker(403)=='auth_required_403'`,
  `auth_blocker(None)=='service_unreachable'`, `auth_blocker(500)=='http_error_500'`.
- `require_credential('', service='X', env_var='GODSGATE_X', console_url='u')` raises
  `ModelServiceAuthError` with `blocker=='auth_required'` and a message containing
  `GODSGATE_X` and `u`; `require_credential('  k  ', ...)=='k'`.
- `remote_readiness` truth table (all four branches).
- `bearer_headers('t')` has `Authorization: Bearer t`.
- `local_model_readiness` truth table incl. precedence (weights before license before gpu).
- `gpu_available()` monkeypatched: `shutil.which` → None ⇒ False; → path but `nvidia-smi -L`
  nonzero ⇒ False (subprocess mocked). Never raises.
- `paths_present` with a real tmp file (present) and a missing path (absent) and `""` (absent).

### 0 — Acceptance Criteria

- [ ] `model_service.py` and `local_models.py` exist with the exact signatures above; no
      third-party imports at module top (`nvidia-smi` via subprocess only, torch optional).
- [ ] `http_post_json` added to `utils.py`, urllib-only.
- [ ] Env overrides added with `hasattr` guards; Slice 0 merges and tests pass with no other
      slice present.
- [ ] `python3 -m pytest tests` green.

---

## SLICE 1 — Protein-feature pack: DeepTMHMM + SignalP 6.0 + DeepLoc 2.1 (Mode B)

**Gap closed (value-plan §4).** Turns "here's a domain hit" into "membrane protein,
N-out topology, secreted, localizes to X" — the mechanistic sentences a preprint needs.
All three are protein-language-model predictors reachable via BioLib (`pybiolib`) or DTU
web/portable-package surfaces. **License gate:** this slice runs through a BioLib/portable
runner path, so it requires an explicit runner-license acknowledgment before execution and
snapshots each tool's current public-web vs packaged/self-hosted terms; missing acceptance is
surfaced as a capability blocker, never bypassed.

### 1 — Affected Files

Create:
- `bioagent/integrations/protein_features.py` — `ProteinFeatureClient`.
- `tests/test_integration_protein_features.py` — mocked-SDK parsing + BLOCKED tests.

Modify:
- `bioagent/models.py` — add `TopologyPrediction`, `SignalPeptidePrediction`,
  `LocalizationPrediction` (after `MissensePrediction`, ~L246).
- `bioagent/config.py` — add `ProteinFeatureSettings`; `Settings.protein_features` field;
  `Settings.load()` line; `settings_to_toml` section.
- `bioagent/controller.py` — `self.protein_features = ProteinFeatureClient(self.settings.protein_features)`
  in `__init__`; methods `predict_membrane_topology`, `predict_signal_peptide`,
  `predict_subcellular_localization`.
- `bioagent/tools/registry.py` — three `ToolSpec`s + three module-level wrappers.
- `bioagent/research/execution.py` — three capability keys in `build_capability_status`.
- `configs/system.example.toml` — `[protein_features]` block.
- `docs/external-tool-sources.md` — `## Protein Feature Pack (BioLib)` snapshot.
- `tests/test_capability_matrix.py` — assert rows blocked without license, runnable with fixture.

### 1 — Public Interfaces

`bioagent/config.py`:
```python
@dataclass
class ProteinFeatureSettings:
    enabled: bool = True
    backend: str = "biolib"                 # only "biolib" supported this slice
    biolib_token: str = ""                  # optional; env GODSGATE_BIOLIB_TOKEN
    deeptmhmm_app: str = "DTU/DeepTMHMM"
    signalp_app: str = "DTU/SignalP-6"      # VERIFY exact BioLib app id before use
    deeploc_app: str = "DTU/DeepLoc-2.1"    # VERIFY exact BioLib app id before use
    use_context: str = "academic"           # "academic" | "commercial"
    license_accepted: bool = False          # runner-license ack; must be true to run
    timeout_seconds: int = 600
```
`bioagent/models.py`:
```python
@dataclass
class TopologyPrediction:
    sequence_id: str
    predicted_type: str                     # e.g. "TM" | "SP+TM" | "Beta" | "Globular"/"SP"
    topology: str                           # per-region string, e.g. "i23-45o..."
    n_transmembrane_regions: int
    probability: float | None               # native reliability score if provided, else None
    model: str = "DeepTMHMM"
    model_version: str = ""
    source_url: str = ""
    def to_dict(self) -> dict[str, Any]: ...

@dataclass
class SignalPeptidePrediction:
    sequence_id: str
    predicted_type: str                     # "SP" | "LIPO" | "TAT" | "TATLIPO" | "PILIN" | "OTHER"
    has_signal_peptide: bool
    cleavage_site: int | None
    probability: float | None
    model: str = "SignalP-6.0"
    model_version: str = ""
    source_url: str = ""
    def to_dict(self) -> dict[str, Any]: ...

@dataclass
class LocalizationPrediction:
    sequence_id: str
    top_localization: str                   # e.g. "Cytoplasm", "Cell membrane", "Extracellular"
    likelihoods: dict[str, float]           # compartment -> likelihood
    signals: list[str]                      # sorting signals if reported
    probability: float | None               # likelihood of top_localization
    model: str = "DeepLoc-2.1"
    model_version: str = ""
    source_url: str = ""
    def to_dict(self) -> dict[str, Any]: ...
```
`bioagent/integrations/protein_features.py`:
```python
@dataclass
class ProteinFeatureClient:
    settings: ProteinFeatureSettings
    def available(self) -> bool:
        # True iff enabled, license_accepted, backend=="biolib", and pybiolib importable.
        ...
    def _ensure(self) -> None:
        # raises LocalModelUnavailableError with the precise blocker:
        #   not enabled            -> blocker "disabled"
        #   not license_accepted   -> blocker "biolib_license_not_accepted"
        #   pybiolib import fails   -> blocker "pybiolib_not_installed"
        ...
    def predict_topology(self, sequence: str, sequence_id: str = "query") -> TopologyPrediction: ...
    def predict_signal_peptide(self, sequence: str, sequence_id: str = "query") -> SignalPeptidePrediction: ...
    def predict_localization(self, sequence: str, sequence_id: str = "query") -> LocalizationPrediction: ...
```
Implementation notes: import `biolib` lazily inside each method; write the sequence to a
temp FASTA; `app = biolib.load(self.settings.<app>)`; `job = app.cli(args=f"--fasta {path}")`
(VERIFY each app's exact CLI flags in the protocol); parse the returned output files
(`.gff3`/`.csv`/`.json` — verify) by column/field name (fail closed on missing field, like
`AlphaMissenseClient._header_columns`). On BioLib auth error map to
`ModelServiceAuthError(blocker="auth_required")`.

`bioagent/controller.py` — each method wraps the prediction in the contract:
```python
def predict_subcellular_localization(self, sequence: str, sequence_id: str = "query") -> dict[str, object]:
    pred = self.protein_features.predict_localization(sequence, sequence_id)
    policy = TierPolicy(high_score_min=0.70, low_score_max=0.70)   # >=0.70 HIGH else LOW
    record = build_model_evidence(
        model=pred.model, model_version=pred.model_version, tool="predict_subcellular_localization",
        input_ref={"sequence_id": sequence_id, "length": len(sequence)},
        prediction=to_jsonable(pred), confidence_name="likelihood",
        confidence_value=pred.probability, calibration_class="",
        provenance={"source": pred.model, "source_url": pred.source_url,
                    "license": "BioLib/DTU runner license acknowledged; see external-tool-sources snapshot",
                    "access_date": _utc_date(), "dataset_version": pred.model_version},
        policy=policy)
    return record.to_dict()
```
(`predict_membrane_topology`/`predict_signal_peptide` follow identically with their
model/tool names; topology/signal use `calibration_class=pred.predicted_type` and a
`TierPolicy(high_classes=<all defined types>)` so a recognized type is `PREDICTED_HIGH`
when `probability>=0.70` — if `probability` is None, HIGH from a recognized class only when
the model reports the class as its top call, else LOW.)

Registry tools: `predict_membrane_topology`, `predict_signal_peptide`,
`predict_subcellular_localization`; `parameters={"sequence":"str","sequence_id":"str|None"}`;
`output_schema` object with required `["model","claim_tier","prediction","provenance"]`;
`errors` list `LocalModelUnavailableError`, `ModelServiceAuthError`, `ModelServiceNotFoundError`.

Capability keys (in `build_capability_status`, next to `variant_effect_missense`):
```python
"protein_topology":          {"configured": s.protein_features.enabled,
                              "ready": _pf_ready, "tool": "DeepTMHMM (BioLib)",
                              "blocker": None if _pf_ready else _pf_blocker},
"signal_peptide":            {... "tool": "SignalP 6.0 (BioLib)" ...},
"subcellular_localization":  {... "tool": "DeepLoc 2.1 (BioLib)" ...},
```
where `_pf_ready, _pf_blocker` come from `ProteinFeatureClient(s.protein_features)` — ready
iff `available()`, else blocker is the `_ensure` blocker string.

### 1 — Error Handling

| Failure | Behavior |
|---|---|
| `enabled=false` | rows `configured=false`, `runnable="no"`, blocker `disabled`. |
| `license_accepted=false` | `runnable="no"`, blocker `biolib_license_not_accepted`; tool raises `LocalModelUnavailableError`. |
| `pybiolib` not installed | blocker `pybiolib_not_installed` with `pip install pybiolib` guidance. |
| BioLib 401/expired token | `ModelServiceAuthError(blocker="auth_required")`. |
| Output file missing expected field | fail closed: `ModelServiceRequestError` naming the field. |
| Empty/invalid sequence | `ValueError` before any network call. |

### 1 — Test Plan (mock `biolib` via a fake module injected into `sys.modules`)

- Parsing: feed canned DeepTMHMM `.gff3`, SignalP `.txt/.json`, DeepLoc `.csv` fixtures →
  assert the three dataclasses populate correctly (types, cleavage site, top localization,
  likelihoods).
- Gating: `license_accepted=false` ⇒ `available()==False` and each tool raises
  `LocalModelUnavailableError(blocker="biolib_license_not_accepted")`.
- Contract: controller method returns a record with `claim_tier` never `observed`;
  `to_source_record().evidence_level=="predicted"`.
- Capability matrix: default (license not accepted) ⇒ three rows `runnable="no"` with the
  right blockers; with a fixture client that reports ready ⇒ `runnable="yes"`.
- Skipped live test gated by `GODSGATE_RUN_NETWORK_TESTS`.

### 1 — Acceptance Criteria

- [ ] Three tools registered + in the agent manifest; each returns a `ModelEvidenceRecord`
      dict with `claim_tier ∈ {predicted_high, predicted_low, hypothesis}` (never `observed`).
- [ ] License gate proven: no license ⇒ BLOCKED with `biolib_license_not_accepted`; nothing runs.
- [ ] `pybiolib` is an **optional** import (core imports succeed without it; capability blocks).
- [ ] Snapshot in `docs/external-tool-sources.md` records verified BioLib app ids, CLI flags,
      output schema, and license terms with access date.
- [ ] `python3 -m pytest tests` green; no network by default.

---

## SLICE 2 — Function prediction: CLEAN (+ pluggable best-in-class) & DeepFRI (Mode C, CPU)

**Gap closed (value-plan §5/§8, the #1 preprint dead-end).** Assigns EC numbers / GO
terms when homology is silent, using learned representations / graph nets. CPU-tolerable
(DeepFRI ~seconds/protein). Backend-pluggable so a current best-in-class model can replace
the default without changing the tool contract.

### 2 — Affected Files

Create:
- `bioagent/integrations/function_prediction.py` — `FunctionPredictionClient` (backend dispatch).
- `tests/test_integration_function_prediction.py`.

Modify:
- `bioagent/models.py` — add `EnzymeFunctionPrediction` (reuse existing `FunctionHypothesis`
  for the narrative summary; do **not** duplicate it).
- `bioagent/config.py` — `FunctionPredictionSettings`; field; load; toml.
- `bioagent/controller.py` — `self.function_prediction = FunctionPredictionClient(...)`;
  method `predict_enzyme_function`.
- `bioagent/tools/registry.py` — `predict_enzyme_function` tool + wrapper.
- `bioagent/research/execution.py` — `function_prediction_ec` capability key.
- `configs/system.example.toml` — `[function_prediction]` block.
- `docs/external-tool-sources.md` — `## Function Prediction (CLEAN/DeepFRI)` snapshot.
- `tests/test_capability_matrix.py` — blocked/ready rows.

### 2 — Public Interfaces

```python
@dataclass
class FunctionPredictionSettings:
    enabled: bool = True
    backend: str = "clean"                  # "clean" | "deepfri" (pluggable; see OQ-3)
    clean_repo_path: str = ""               # local checkout of tttianhao/CLEAN
    clean_weights_path: str = ""            # pretrained model dir
    deepfri_model_dir: str = ""             # DeepFRI trained model files
    license_accepted: bool = False          # CLEAN research-use / DeepFRI BSD; verify chosen backend
    max_ec_predictions: int = 5
    confidence_threshold: float = 0.5       # backend-native score cutoff for HIGH tier
    needs_gpu: bool = False                  # CPU-tolerable defaults; True only if a GPU backend added
    timeout_seconds: int = 600

@dataclass
class EnzymeFunctionPrediction:
    sequence_id: str
    ec_numbers: list[str]                   # e.g. ["3.4.21.-"]
    go_terms: list[str]                     # optional (DeepFRI), else []
    scores: dict[str, float]                # ec/go -> native confidence
    top_score: float | None
    model: str = "CLEAN"
    model_version: str = ""
    source_url: str = ""
    def to_dict(self) -> dict[str, Any]: ...
```
`FunctionPredictionClient.available()` → enabled AND license accepted AND backend deps present
(repo/weights on disk, backend module importable). `predict_function(sequence, sequence_id)` dispatches to
`_run_clean` / `_run_deepfri` (each runs the backend as a subprocess or lazy import over a
temp FASTA and parses the emitted CSV by field name, fail-closed). Missing weights →
`LocalModelUnavailableError(blocker="function_model_weights_missing")`; missing repo/module →
`blocker="function_backend_not_installed"`; unaccepted backend license →
`blocker="function_model_license_not_accepted"`.

Controller `predict_enzyme_function` wraps in the contract with
`TierPolicy(high_score_min=confidence_threshold, low_score_max=confidence_threshold)`,
`confidence_name="model_score"`, and additionally emits a `FunctionHypothesis` into the run
context (source=`"clean"`/`"deepfri"`) so downstream narrative reuse works. Non-homology
caveat added to notes: "predicted from learned representation, not from a homolog."

Capability key `function_prediction_ec` → `{"configured","ready","tool":"CLEAN/DeepFRI","blocker"}`.
Registry tool `predict_enzyme_function`, params `{"sequence":"str","sequence_id":"str|None"}`.

### 2 — Error Handling / Test Plan / Acceptance

| Failure | Behavior |
|---|---|
| `enabled=false` | Capability blocker `disabled`; tool raises `LocalModelUnavailableError(blocker="disabled")`. |
| `license_accepted=false` | Capability blocker `function_model_license_not_accepted`; nothing executes. |
| Backend repo/weights absent | `function_backend_not_installed` for missing repo/module; `function_model_weights_missing` for missing pretrained files. |
| Backend subprocess/import failure | `LocalModelUnavailableError(blocker="function_backend_not_installed")` with stderr/import detail. |
| No prediction above threshold | `ModelServiceNotFoundError` clean empty; if a caller forces a record, it is `hypothesis` with `model_confidence_missing`. |
| Malformed/empty protein sequence | `ValueError` before any backend invocation. |
- Tests (no network, no real weights): mock the backend runner to return a canned CSV;
  assert EC parsing + tier assignment; assert BLOCKED when `license_accepted=false` and when
  `clean_weights_path` is empty; capability row blocked/ready; live smoke skipped behind
  `GODSGATE_RUN_NETWORK_TESTS`.
- Acceptance: `predict_enzyme_function` registered; EC predictions carry native scores and a
  tier that is never `observed`; backend is swappable via `backend`/paths with no tool-shape
  change; snapshot records the chosen backend's exact invocation + license.

---

## SLICE 3 — BioNeMo NIM connector: Boltz-2, OpenFold3, Evo 2 (Mode B, hosted)

**Gap closed (value-plan §4, "same model layer Claude Science uses").** Frontier folding,
complex+affinity, and genomic-foundation evidence over HTTP with an NGC key — no local GPU.
The same NIMs are self-hostable later (feeds Slice 6). This is the highest-leverage
capability-parity move; Godsgate differentiates on the honesty gate applied on top.

### 3 — Affected Files

Create:
- `bioagent/integrations/bionemo_nim.py` — `BioNeMoClient` (Boltz-2, OpenFold3, Evo 2 calls).
- `tests/test_integration_bionemo_nim.py`.

Modify:
- `bioagent/models.py` — add `ComplexPrediction`, `PredictedStructure`, `GenomicScore`.
- `bioagent/config.py` — `BioNeMoSettings` (`api_key` env `GODSGATE_NGC_API_KEY`); field;
  load; toml; the env override was pre-wired in Slice 0.
- `bioagent/controller.py` — `self.bionemo = BioNeMoClient(...)`; methods
  `predict_complex_affinity`, `predict_structure_nim`, `score_genomic_variant`.
- `bioagent/tools/registry.py` — three tools + wrappers.
- `bioagent/research/execution.py` — keys `complex_affinity_boltz2_nim`,
  `structure_prediction_openfold3_nim`, `genomic_scoring_evo2_nim`.
- `configs/system.example.toml` — `[bionemo]` block.
- `docs/external-tool-sources.md` — `## NVIDIA BioNeMo NIM` snapshot.
- `tests/test_capability_matrix.py`.

### 3 — Public Interfaces

```python
@dataclass
class BioNeMoSettings:
    enabled: bool = False                   # off by default (external paid/credentialed)
    api_key: str = ""                       # env GODSGATE_NGC_API_KEY; "" => BLOCKED auth_required
    base_url: str = "https://health.api.nvidia.com"   # VERIFY (OQ-1)
    boltz2_path: str = "/v1/biology/mit/boltz2/predict"       # VERIFY
    openfold3_path: str = "/v1/biology/openfold/openfold3/predict"  # VERIFY
    evo2_path: str = "/v1/biology/arc/evo2/generate"          # VERIFY
    poll_interval_seconds: int = 5          # for 202+status-url async NIMs (OQ-2)
    timeout_seconds: int = 900

@dataclass
class ComplexPrediction:
    query_id: str
    structure_format: str                   # "mmcif" | "pdb"
    structure_text: str
    mean_confidence: float | None           # aggregate confidence (pLDDT-like, 0..1)
    affinity_pred_value: float | None       # Boltz-2 field (verbatim name)
    affinity_probability_binary: float | None
    components: list[dict[str, Any]]        # [{"id","molecule_type","sequence"|"smiles"}]
    model: str = "Boltz-2"
    model_version: str = ""
    source_url: str = ""
    def to_dict(self) -> dict[str, Any]: ...

@dataclass
class PredictedStructure:                    # OpenFold3 / ESMFold / ColabFold / AF3 shared shape
    query_id: str
    structure_format: str
    structure_text: str
    mean_plddt: float | None
    model: str = "OpenFold3"
    model_version: str = ""
    source_url: str = ""
    def to_dict(self) -> dict[str, Any]: ...

@dataclass
class GenomicScore:
    query_id: str
    score_name: str                          # e.g. "delta_likelihood"
    score_value: float | None
    detail: dict[str, Any]
    model: str = "Evo 2"
    model_version: str = ""
    source_url: str = ""
    def to_dict(self) -> dict[str, Any]: ...
```
`BioNeMoClient`:
```python
@dataclass
class BioNeMoClient:
    settings: BioNeMoSettings
    def available(self) -> bool: ...  # remote_readiness(enabled, has_credential=bool(api_key))
    def _post(self, path: str, payload: dict) -> dict:
        # require_credential(api_key); headers=bearer_headers(api_key);
        # http_post_json(base_url+path, payload, timeout, headers) via safe_http_call;
        # on HTTPError -> auth_blocker mapping -> ModelServiceAuthError/RequestError;
        # if response is a 202 status envelope, poll base_url+status_url until COMPLETE
        # (like FoldseekController._remote_search) then fetch the result.
        ...
    def predict_complex(self, components: list[dict], *, predict_affinity: bool = True,
                        query_id: str = "complex") -> ComplexPrediction: ...
    def fold(self, sequence: str, *, query_id: str = "query") -> PredictedStructure: ...
    def score_genomic(self, sequence: str, *, query_id: str = "variant") -> GenomicScore: ...
```
Request bodies follow the verified NIM schema (Boltz-2: `{"polymers":[...], "ligands":[...],
"predict_affinity":true, ...}`; response `{"structures":[{"format","structure"}],
"confidence_scores":[...], "affinity_pred_value":..., "affinity_probability_binary":...}`).
Parse **by field name**; fail closed on absence.

Controller methods wrap results in the contract:
- `predict_complex_affinity` — `TierPolicy(high_score_min=0.70, low_score_max=0.70)` on
  `mean_confidence` for the *structure*; the affinity number is carried in `prediction` and
  the note states "predicted affinity with model-native uncertainty; not a therapeutic claim."
  If `mean_confidence` is None ⇒ tier `hypothesis`.
- `predict_structure_nim` — tier from `mean_plddt` (`high_score_min=0.70` after scaling pLDDT
  to 0..1, i.e. pLDDT≥70).
- `score_genomic_variant` — genomic FM scores are uncalibrated for direct claims ⇒ tier
  `hypothesis` unless a calibrated class is provided; note flags "genomic foundation-model
  score, hypothesis-tier."

Capability rows blocker precedence: `disabled` → `auth_required` (no key) → (at call time)
`auth_required_401/403`.

### 3 — Error Handling / Test Plan / Acceptance

| Failure | Behavior |
|---|---|
| `enabled=false` | Capability blocker `disabled`; client raises `ModelServiceDisabledError`. |
| `api_key=""` | Capability blocker `auth_required`; `require_credential` raises `ModelServiceAuthError(blocker="auth_required")`. |
| Hosted NIM 401/403 | `ModelServiceAuthError(blocker="auth_required_401")` or `auth_required_403`. |
| Hosted NIM 5xx/timeout | Retries through shared HTTP client; exhausted path raises `ModelServiceRequestError(status=...)`. |
| Async job never reaches complete before deadline | `ModelServiceRequestError` naming timeout and last job state. |
| Empty/malformed result envelope | `ModelServiceNotFoundError` for clean empty or `ModelServiceRequestError` naming missing field. |
- Tests (mock `http_post_json`): canned Boltz-2 response → `ComplexPrediction` populated
  incl. both affinity fields; canned OpenFold3 → `PredictedStructure`; 202+poll path →
  mock two responses (202 then COMPLETE); `api_key=""` ⇒ tool raises
  `ModelServiceAuthError(blocker="auth_required")`; capability rows blocked/ready.
- Acceptance: three tools registered; **no key ⇒ BLOCKED auth_required, never a fabricated
  structure**; affinity carries its native uncertainty and a non-therapeutic caveat;
  structure tier reflects confidence; host/paths are config fields (verified + snapshotted).

---

## SLICE 4 — Single-sequence / MSA structure prediction: ESMFold2, ColabFold, OpenFold3 (Mode B/C) → Foldseek

**Gap closed (value-plan §5).** Fold a novel sequence absent from AlphaFold DB, then chain
into the **existing Foldseek executor** for structural homology. Keep **AFDB lookup the
default** (`fetch_alphafold_structure`); predict only on a miss.

### 4 — Affected Files

Create:
- `bioagent/integrations/structure_prediction.py` — `StructurePredictionClient` (backend dispatch).
- `tests/test_integration_structure_prediction.py`.

Modify:
- `bioagent/models.py` — reuse `PredictedStructure` from Slice 3 (no new model).
- `bioagent/config.py` — `StructurePredictionSettings`; field; load; toml.
- `bioagent/controller.py` — `self.structure_prediction = StructurePredictionClient(...)`;
  method `predict_protein_structure`; and `fold_then_search(sequence)` convenience that folds
  then calls `self.foldseek.search(...)` (reusing the shipped Foldseek path).
- `bioagent/tools/registry.py` — `predict_protein_structure` tool + wrapper.
- `bioagent/research/execution.py` — `structure_prediction` capability key.
- `configs/system.example.toml` — `[structure_prediction]` block.
- `docs/external-tool-sources.md` — `## Structure Prediction (ESMFold2/ColabFold/OpenFold3)`.
- `tests/test_capability_matrix.py`.

### 4 — Public Interfaces

```python
@dataclass
class StructurePredictionSettings:
    enabled: bool = False
    backend: str = "esmfold_forge"          # "esmfold_forge" | "esmfold_local" | "colabfold" | "openfold3_nim"
    # Mode-B (esmfold_forge): reuse EsmSettings.token (Slice 5) or standalone:
    forge_token: str = ""                   # env GODSGATE_BIOHUB_API_TOKEN (legacy: GODSGATE_ESM_FORGE_TOKEN)
    forge_url: str = "https://biohub.ai"    # VERIFY exact ESM inference host/API base
    # Mode-C local:
    esmfold_weights_dir: str = ""
    colabfold_bin: str = "colabfold_batch"
    colabfold_msa: str = ""                 # required MSA / db for colabfold
    license_accepted: bool = False
    needs_gpu: bool = True                  # local backends need GPU; forge/nim do not
    predict_only_on_afdb_miss: bool = True
    timeout_seconds: int = 1800
```
`StructurePredictionClient.available()`:
- `esmfold_forge` → `remote_readiness(enabled, has_credential=bool(forge_token))`;
- `openfold3_nim` → defer to `BioNeMoClient.available()` (Slice 3);
- local backends → `local_model_readiness(enabled, weights/bin present, license_accepted,
  needs_gpu=True)`.

`predict_structure(sequence, query_id)` → `PredictedStructure` (dispatch by backend;
`esmfold_forge` uses `SequenceStructureForgeInferenceClient`; local uses subprocess).
Controller `predict_protein_structure` wraps in the contract (tier from `mean_plddt`).
`fold_then_search`: if `predict_only_on_afdb_miss` and an accession is supplied, try
`self.alphafold.fetch_structure` first; on `AlphafoldNotFoundError`, fold, then Foldseek.

Capability key `structure_prediction` → `{"configured","ready","tool":"<backend>","blocker"}`.

### 4 — Error Handling / Test Plan / Acceptance

| Failure | Behavior |
|---|---|
| `enabled=false` | Capability blocker `disabled`; client raises `LocalModelUnavailableError` or `ModelServiceDisabledError` depending backend. |
| Local backend weights/bin missing | Capability blocker `weights_missing`; no subprocess runs. |
| Local backend GPU required and absent | Capability blocker `gpu_unavailable`; no subprocess runs. |
| Biohub/legacy Forge token missing | Capability blocker `auth_required`; no remote call. |
| Biohub/legacy Forge 401/403 | `ModelServiceAuthError(blocker="auth_required_401")` or `auth_required_403`. |
| AFDB hit exists and `predict_only_on_afdb_miss=true` | Return/use AFDB structure; do not call prediction backend. |
| Predicted structure lacks parseable pLDDT/confidence | Record is `hypothesis` with `model_confidence_missing`; never promoted. |
- Tests: mock forge client → `PredictedStructure` parsed + tiered by pLDDT; local backend
  mocked (subprocess) → parsed; `fold_then_search` prefers AFDB (mock `fetch_structure`
  success ⇒ no fold call; `AlphafoldNotFoundError` ⇒ fold called then Foldseek called);
  BLOCKED states per backend; capability row blocked/ready.
- Acceptance: `predict_protein_structure` registered; AFDB stays default (proven: no
  prediction when AFDB hit); predicted structures are `predicted`-tier and can be handed to
  the existing Foldseek executor; GPU/weights/token gates enforced.

---

## SLICE 5 — ESM C / ESM3 embeddings (Mode B) + ESM Atlas lookup (Mode A)

**Gap closed (value-plan §3/§4).** Embeddings power remote-homology detection / function
transfer where BLAST/DIAMOND find nothing; ESM Atlas extends structure evidence into
metagenomic dark matter. ESM3 joint generation is **hypothesis-tier only**.

### 5 — Affected Files

Create:
- `bioagent/integrations/esm_embeddings.py` — `EsmClient` (Forge/biohub embeddings).
- `bioagent/integrations/esm_atlas.py` — `EsmAtlasClient` (best-effort metagenomic lookup).
- `tests/test_integration_esm_embeddings.py`, `tests/test_integration_esm_atlas.py`.

Modify:
- `bioagent/models.py` — add `SequenceEmbedding` (dims, vector_path or inline, model).
- `bioagent/config.py` — `EsmSettings` (`token` env `GODSGATE_BIOHUB_API_TOKEN`;
  legacy alias `GODSGATE_ESM_FORGE_TOKEN`) and
  `EsmAtlasSettings`; fields; load; toml.
- `bioagent/controller.py` — `self.esm = EsmClient(...)`, `self.esm_atlas = EsmAtlasClient(...)`;
  methods `embed_protein_sequence`, `fetch_metagenomic_structure`.
- `bioagent/tools/registry.py` — two tools + wrappers.
- `bioagent/research/execution.py` — keys `protein_embeddings_esm`,
  `metagenomic_structure_esmatlas`.
- `configs/system.example.toml` — `[esm]`, `[esm_atlas]`.
- `docs/external-tool-sources.md` — `## ESM (embeddings)` and `## ESM Atlas`.
- `tests/test_capability_matrix.py`.

### 5 — Public Interfaces

```python
@dataclass
class EsmSettings:
    enabled: bool = False
    token: str = ""                         # env GODSGATE_BIOHUB_API_TOKEN; legacy GODSGATE_ESM_FORGE_TOKEN
    base_url: str = "https://biohub.ai"     # VERIFY exact ESM inference host/API base
    model: str = "esmc-300m"                # Cambrian Open License model default
    use_context: str = "academic"          # "academic" | "commercial" (license posture)
    embedding_store_dir: str = "data/cache/esm_embeddings"
    timeout_seconds: int = 120

@dataclass
class EsmAtlasSettings:
    enabled: bool = False                   # off by default: public API flagged flaky
    base_url: str = "https://api.esmatlas.com"   # VERIFY
    timeout_seconds: int = 30

@dataclass
class SequenceEmbedding:
    sequence_id: str
    model: str                              # "esmc-300m"
    dimensions: int
    vector_path: str                        # npy/json artifact path (do not inline large vectors)
    pooled: list[float]                     # short mean-pooled vector for quick similarity
    model_version: str = ""
    source_url: str = ""
    def to_dict(self) -> dict[str, Any]: ...
```
`EsmClient.embed(sequence, sequence_id)` → `SequenceEmbedding`; lazy-import `esm`, use the
verified client (`esmc_client(model, url=base_url, token=token)` → `encode` → `logits(...,
LogitsConfig(return_embeddings=True))`). Persist the full vector under `embedding_store_dir`;
keep only the pooled vector inline.

Controller `embed_protein_sequence` wraps the embedding as a `ModelEvidenceRecord` with
`claim_tier` computed by the contract — but **embeddings assert no biological claim by
themselves**, so `calibration_class=""`, `confidence_value=None` ⇒ tier `hypothesis`
(representation), and the note states "sequence representation; any function/homology
transfer built on this is hypothesis-tier until confirmed by a scored search." This is the
honest default; downstream homology hits carry their own evidence.

`EsmAtlasClient.fetch_structure(identifier)` → `PredictedStructure` (Mode A). **Fail-closed:**
`available()` returns False if disabled; a request timeout/SSL error is a clean
`ModelServiceNotFoundError`/blocker `esmatlas_unavailable`, never load-bearing. Prefer AFDB.

Capability rows: `protein_embeddings_esm` (blocker `disabled`/`auth_required`),
`metagenomic_structure_esmatlas` (blocker `disabled`/`esmatlas_unavailable`).

### 5 — Error Handling / Test Plan / Acceptance

| Failure | Behavior |
|---|---|
| `esm.enabled=false` | Capability blocker `disabled`; `EsmClient` raises `ModelServiceDisabledError`. |
| ESM token missing | Capability blocker `auth_required`; embeddings tool blocks before remote call. |
| ESM 401/403 | `ModelServiceAuthError(blocker="auth_required_401")` or `auth_required_403`. |
| ESM SDK missing | Capability blocker `esm_not_installed`; core imports still succeed. |
| Embedding store directory unwritable | `ModelServiceRequestError` naming the artifact path; do not inline full vectors. |
| `esm_atlas.enabled=false` | Capability blocker `disabled`; Atlas lookup never runs. |
| ESM Atlas timeout/SSL/API failure | `ModelServiceNotFoundError` or blocker `esmatlas_unavailable`; AFDB remains preferred. |
| ESM3/generative output requested | Force `claim_tier="hypothesis"` and non-validation language. |
- Tests: mock `esm` client → `SequenceEmbedding` with vector persisted to tmp dir; no token
  ⇒ `auth_required`; ESM Atlas mock returns a structure (parsed) and a timeout (⇒ clean
  BLOCKED, not a crash); capability rows blocked/ready.
- Acceptance: `embed_protein_sequence` + `fetch_metagenomic_structure` registered; embeddings
  are hypothesis-tier representations (never presented as function facts); ESM Atlas is
  best-effort behind a fail-closed check; both licenses/urls snapshotted.

---

## SLICE 6 — Local complex predictors: Boltz-2 (open weights) + Chai-1 / Chai-1r (Mode C)

**Gap closed (value-plan §5).** The air-gapped / no-quota path to complex structure + binding
affinity. Boltz-2 (MIT, academic+commercial) is the cleanest first local complex predictor;
Chai-1/Chai-1r is an AF3-level alternative. Both are **off by default, GPU/weights/license
gated**, and reuse `ComplexPrediction`/`PredictedStructure` from Slice 3.

### 6 — Affected Files

Create:
- `bioagent/integrations/local_complex.py` — `LocalComplexClient` (backend dispatch: `boltz2`, `chai1`).
- `tests/test_integration_local_complex.py`.

Modify:
- `bioagent/config.py` — `LocalComplexSettings`; field; load; toml.
- `bioagent/controller.py` — `self.local_complex = LocalComplexClient(...)`; method
  `predict_complex_local`.
- `bioagent/tools/registry.py` — `predict_complex_local` tool + wrapper.
- `bioagent/research/execution.py` — keys `complex_prediction_boltz2_local`,
  `complex_prediction_chai1`.
- `configs/system.example.toml` — `[local_complex]`.
- `docs/external-tool-sources.md` — `## Boltz-2 (local)` and `## Chai-1`.
- `tests/test_capability_matrix.py`.

### 6 — Public Interfaces

```python
@dataclass
class LocalComplexSettings:
    enabled: bool = False
    backend: str = "boltz2"                 # "boltz2" | "chai1"
    boltz2_bin: str = "boltz"               # `boltz predict`
    boltz2_weights_dir: str = ""            # cache dir for auto-downloaded weights (user-provided)
    boltz2_license_accepted: bool = True    # MIT; gate kept for parity/verification
    chai1_weights_dir: str = ""
    chai1_license_accepted: bool = False    # README says Apache-2.0; still gated until snapshotted (OQ-4)
    accelerator: str = "gpu"                # "gpu" | "cpu" (cpu allowed but flagged slow)
    needs_gpu: bool = True
    timeout_seconds: int = 3600
```
`LocalComplexClient.available()` → `local_model_readiness` for the selected backend
(weights present, license accepted, gpu if `needs_gpu` and `accelerator=="gpu"`).
`predict_complex(components, predict_affinity, query_id)` → `ComplexPrediction`:
- `boltz2`: write a YAML/FASTA spec, run `boltz predict ... --out_dir tmp`, parse the output
  `.cif` + `confidence*.json` + affinity json (`affinity_pred_value`,
  `affinity_probability_binary`) by field name.
- `chai1`: lazy-import `chai_lab`, run inference, parse outputs.

Controller `predict_complex_local` wraps like `predict_complex_affinity` (Slice 3): structure
tier from `mean_confidence`, affinity carried with non-therapeutic caveat, `hypothesis` if
confidence missing.

### 6 — Error Handling / Test Plan / Acceptance

| Failure | Behavior |
|---|---|
| `enabled=false` | Capability blocker `disabled`; no backend runner invoked. |
| Selected backend binary/module missing | `backend_not_installed` with `pip install`/repo guidance. |
| Selected backend weights missing | `weights_missing`; no auto-download. |
| Selected backend license not accepted | `license_not_accepted`; for Chai-1 this is default until snapshot resolves OQ-4. |
| `accelerator="gpu"` and GPU absent | `gpu_unavailable`; if user explicitly selects CPU, warn that it is slow but do not GPU-block. |
| Boltz/Chai output lacks structure text or confidence fields | `ModelServiceRequestError` naming the missing field; do not fabricate confidence. |
| Affinity fields absent | Structure may still emit; affinity fields remain `None`, notes state affinity unavailable. |
- Tests: mock the backend runner (subprocess/import) → parse canned outputs into
  `ComplexPrediction`; assert both affinity fields; BLOCKED per backend/gate; capability rows.
- Acceptance: `predict_complex_local` registered; local Boltz-2 runnable only when weights +
  (GPU or explicit CPU) present; Chai-1 gated on verified license; outputs never `observed`,
  never therapeutic; snapshot records install + license per backend.

---

## SLICE 7 — Design mode: RFdiffusion / ProteinMPNN / DiffDock (Mode C, GATED, hypothesis-only)

**Value-plan §6.** De-novo design and docking **hypotheses**. This slice is off by default
behind a **hard biosecurity gate**; every output is `ClaimTier.HYPOTHESIS` with explicit
non-validation language. Add only if a deliberate "design mode" is chosen. Real, narrow value;
mishandled it dilutes the honesty brand — so the gate *is* the primary deliverable.

### 7 — Affected Files

Create:
- `bioagent/integrations/design_mode.py` — `DesignModeClient` (rfdiffusion, proteinmpnn, diffdock).
- `tests/test_integration_design_mode.py`.

Modify:
- `bioagent/models.py` — add `DesignCandidate`, `DockingPose`.
- `bioagent/config.py` — `DesignModeSettings`; field; load; toml.
- `bioagent/controller.py` — `self.design = DesignModeClient(...)`; methods
  `design_protein_backbone`, `design_protein_sequence`, `dock_ligand`.
- `bioagent/tools/registry.py` — three tools + wrappers, each description prefixed
  "HYPOTHESIS-ONLY, not validated,".
- `bioagent/research/execution.py` — keys `protein_design_rfdiffusion`,
  `sequence_design_proteinmpnn`, `docking_diffdock`.
- `configs/system.example.toml` — `[design_mode]`.
- `docs/external-tool-sources.md` — `## Design Mode (RFdiffusion/ProteinMPNN/DiffDock)`.
- `tests/test_capability_matrix.py`.

### 7 — Public Interfaces (gate is the point)

```python
@dataclass
class DesignModeSettings:
    enabled: bool = False                   # design mode OFF by default
    biosecurity_ack: bool = False           # user must explicitly acknowledge; blocks otherwise
    rfdiffusion_repo_path: str = ""
    proteinmpnn_repo_path: str = ""
    diffdock_repo_path: str = ""
    weights_dir: str = ""
    needs_gpu: bool = True
    max_candidates: int = 8
    timeout_seconds: int = 3600
```
`DesignModeClient._ensure()` blocker precedence: `not enabled` → `design_mode_disabled`;
`not biosecurity_ack` → `biosecurity_ack_required`; repo/weights absent → `weights_missing`;
no GPU → `gpu_unavailable`. Every controller method:
- forces `TierPolicy()` such that the record's `claim_tier == "hypothesis"`
  (`confidence_value=None, calibration_class=""`), and
- appends to notes: "De-novo design/docking hypothesis. NOT experimentally validated; NOT a
  claim of function, safety, or activity. Generated under Godsgate design mode with
  biosecurity acknowledgment." — the contract also records `blockers=["model_confidence_missing"]`.

`DesignCandidate` = {`candidate_id`, `sequence`|`backbone_pdb`, `method`, `parameters`,
`model`, `source_url`}; `DockingPose` = {`ligand`, `receptor`, `pose_pdb`, `confidence`,
`model`}.

### 7 — Error Handling / Test Plan / Acceptance

| Failure | Behavior |
|---|---|
| `enabled=false` | Capability blocker `design_mode_disabled`; tools hidden/runnable no. |
| `biosecurity_ack=false` | Capability blocker `biosecurity_ack_required`; no backend runner invoked. |
| Repo/weights absent | `weights_missing` with per-backend setup guidance. |
| GPU required and absent | `gpu_unavailable`. |
| Backend produces candidates | Every record is forced to `hypothesis`; notes include non-validation and no safety/activity claim. |
| Backend produces no candidates | `ModelServiceNotFoundError`; no placeholder designs emitted. |
- Tests: `enabled=true, biosecurity_ack=false` ⇒ BLOCKED `biosecurity_ack_required` (explicit
  test); with a mocked backend + ack ⇒ candidate parsed and record is **`hypothesis` tier with
  the non-validation note** (explicit assertion); capability rows blocked/ready.
- Acceptance: three tools registered but off by default; **no output is ever above
  `hypothesis` tier**; biosecurity acknowledgment is mandatory and proven to block; backend
  licenses + safety posture snapshotted; tool descriptions carry the non-validation prefix.

---

## SLICE 8 — AlphaFold 3 weights (request-only gate) + track-only rows

**Value-plan §6 "gated last."** AF3 weights are **request-only, non-commercial-only**, may not
be shared — the most restrictive terms of any folding model. Prefer Boltz-2 / Chai-1 /
OpenFold3-NIM (Slices 3/6), which reach similar capability with usable licenses. This slice
adds AF3 only behind the strictest gate, plus **track-only** capability rows for off-mission
modalities so they are visible-but-blocked, never silently attempted.

### 8 — Affected Files

Create:
- `bioagent/integrations/alphafold3.py` — `AlphaFold3Client` (local weights, request-only gate).
- `tests/test_integration_alphafold3.py`.

Modify:
- `bioagent/config.py` — `AlphaFold3Settings` + `TrackOnlySettings`; fields; load; toml.
- `bioagent/controller.py` — `self.alphafold3 = AlphaFold3Client(...)`; method
  `predict_complex_alphafold3`.
- `bioagent/tools/registry.py` — `predict_complex_alphafold3` tool + wrapper.
- `bioagent/research/execution.py` — key `complex_prediction_alphafold3`; plus track-only
  keys `pathology_imaging_gigatime`, `variant_calling_parabricks`, `genomic_fm_evo2_beyond_lookup`
  that are **always blocked** with blocker `off_mission_track_only` and `configured=false`.
- `configs/system.example.toml` — `[alphafold3]`, `[track_only]`.
- `docs/external-tool-sources.md` — `## AlphaFold 3 (weights)` + `## Track-only`.
- `tests/test_capability_matrix.py`.

### 8 — Public Interfaces

```python
@dataclass
class AlphaFold3Settings:
    enabled: bool = False
    weights_dir: str = ""                   # received directly from Google; never auto-download
    weights_terms_accepted: bool = False    # request-only, non-commercial ack; blocks otherwise
    non_commercial_ack: bool = False
    databases_dir: str = ""                 # AF3 MSA/template DBs
    run_bin: str = "run_alphafold"          # or python entrypoint; VERIFY
    needs_gpu: bool = True
    timeout_seconds: int = 7200

@dataclass
class TrackOnlySettings:
    # No execution. These exist so the capability matrix honestly shows them as tracked-but-blocked.
    note: str = "Off-mission for a preprint automator; tracked, not implemented."
```
`AlphaFold3Client._ensure()` blocker precedence: `not enabled` → `disabled`;
`not (weights_terms_accepted and non_commercial_ack)` → `af3_terms_not_accepted`;
weights/db absent → `weights_missing`; no GPU → `gpu_unavailable`. `predict_complex(...)` →
`ComplexPrediction`/`PredictedStructure` wrapped in the contract (tier from pLDDT/PAE), with a
note "AlphaFold 3, non-commercial terms; predicted not observed."

Track-only rows: in `build_capability_status`, three static entries
`{"configured": false, "ready": false, "tool": "<name> (track-only)",
"blocker": "off_mission_track_only"}` — surfaced honestly, never runnable.

### 8 — Error Handling / Test Plan / Acceptance

| Failure | Behavior |
|---|---|
| `alphafold3.enabled=false` | Capability blocker `disabled`; AF3 tool is not runnable. |
| AF3 weights terms or non-commercial ack missing | Capability blocker `af3_terms_not_accepted`; no runner invoked. |
| Weights/databases missing | `weights_missing`; no auto-download and no shared weights assumption. |
| GPU required and absent | `gpu_unavailable`. |
| Runner output lacks confidence/PAE fields | Record is `hypothesis` with `model_confidence_missing`; never promoted. |
| Track-only capability queried | Static row `configured=false`, `ready=false`, blocker `off_mission_track_only`; no execution path exists. |
- Tests: `weights_terms_accepted=false` ⇒ BLOCKED `af3_terms_not_accepted` (explicit);
  mocked runner + all acks ⇒ parsed + contract-wrapped (never `observed`); track-only rows
  present, `runnable="no"`, `blocker="off_mission_track_only"`.
- Acceptance: AF3 gated behind terms+non-commercial+weights+GPU; prefers other predictors
  (documented); track-only modalities visible-but-blocked; AF3 terms snapshotted verbatim.

---

## Global Error Handling (contract every slice honors)

| Class of failure | Uniform behavior |
|---|---|
| Disabled in config | capability `configured=false`, `runnable="no"`, blocker `disabled`; tool raises `*UnavailableError`. |
| Missing credential (Mode B) | blocker `auth_required`; on live 401/403 → `auth_required_401/403`. Never a silent empty result. |
| Missing weights (Mode C) | blocker `weights_missing` with download/install guidance. |
| Unaccepted license/terms | blocker `*_license_not_accepted` / `af3_terms_not_accepted` / `biosecurity_ack_required`. |
| Missing GPU (Mode C, `needs_gpu`) | blocker `gpu_unavailable`. |
| Optional SDK not installed | blocker `<pkg>_not_installed` with `pip install` guidance; core imports still succeed. |
| Service ran, no result | `ModelServiceNotFoundError` (clean empty, not a fabricated value). |
| Any model output | `claim_tier` never `observed`; `to_source_record().evidence_level=="predicted"`; artifact in `model_evidence.json`; domain caveat in notes. |

## Global Test Plan

- Runner `python3 -m pytest tests`; unit tests hermetic. Boundary tests mock the SDK/HTTP
  layer (inject fake modules into `sys.modules`, or monkeypatch `http_post_json`).
- Each slice extends `tests/test_capability_matrix.py`: default config ⇒ blocked row with the
  correct blocker; a fixture/mock "ready" client ⇒ `runnable="yes"`.
- Each slice adds one `@unittest.skipUnless(GODSGATE_RUN_NETWORK_TESTS)` live-smoke placeholder.
- A cross-cutting test asserts **no tool returns a record with `claim_tier=="observed"`** for
  any input (extend the existing negative test in `tests/test_model_evidence.py`).

## Global Acceptance Criteria

- [ ] Slice 0 landed first; every Mode-B/C client uses its helpers (no duplicated auth/GPU logic).
- [ ] Every new tool appears in `bioagent capability-matrix` and `show-tools`/agent manifest.
- [ ] Every new capability appears in `capability_status.json` and as a matrix row that is
      correctly `runnable="no"` (blocked) in a clean checkout and `runnable="yes"` only when its
      credential/weights/license/GPU prerequisites are satisfied.
- [ ] No slice adds a hard third-party dependency to the core package; all model SDKs are
      optional imports that degrade to BLOCKED.
- [ ] `docs/external-tool-sources.md` has a verified, dated snapshot subsection for every tool
      before that tool's code merges.
- [ ] `configs/system.example.toml` gains a commented, safely-defaulted (blocked) block per slice;
      no secrets or machine paths committed.
- [ ] `python3 -m pytest tests` green after each slice; no network/weights needed by default.

## Sequencing & dependency graph

```
Slice 0 (shared infra)  ── prerequisite for everything below
   ├─► Slice 1  Protein-feature pack        (Mode B, BioLib)      [value-plan #3]
   ├─► Slice 2  Function prediction          (Mode C CPU)          [value-plan #4]
   ├─► Slice 3  BioNeMo NIM                   (Mode B hosted)       [value-plan #5]  ─┐
   │      └─► Slice 4  Structure prediction   (Mode B/C) → Foldseek [value-plan #6]  │ (Slice 4 openfold3_nim
   ├─► Slice 5  ESM embeddings + ESM Atlas    (Mode B / A)                            │  backend reuses Slice 3)
   ├─► Slice 6  Local complex (Boltz-2/Chai-1)(Mode C)             [value-plan #7]  ◄─┘ (reuses Slice 3 models)
   ├─► Slice 7  Design mode (gated)           (Mode C)             [value-plan #7 Tier 4]
   └─► Slice 8  AlphaFold 3 + track-only      (Mode C)             [value-plan #7 Tier 4]
```
Recommended merge order = value-plan §8 priority: **0 → 1 → 2 → 3 → 4 → 5 → 6 → 7 → 8.**
Slices 1, 2, 5 are independent of 3/4/6 and may be parallelized after 0. Slice 4's
`openfold3_nim` backend and Slice 6's `ComplexPrediction`/`PredictedStructure` models depend on
Slice 3 having landed.

## Out of Scope (do NOT implement here)

- Re-implementing the shipped evidence contract or AlphaMissense (done).
- Deep manuscript-narrative wiring (auto-writing mechanism/variant/affinity sentences,
  evidence-graph edges, novelty scoring from predictions) — each slice emits `ModelEvidenceRecord`s,
  `model_evidence.json`, and `SourceRecord`s; consuming them in drafting is a later spec.
- A `configs/external_tool_sources.toml` machine-readable successor (YAGNI until code consumes it).
- Auto-downloading any model weights or multi-GB datasets.
- Actual execution of track-only modalities (GigaTIME imaging, Parabricks/DeepVariant variant
  calling, Evo 2 beyond lookup) — Slice 8 only surfaces them as visible-but-blocked rows.
- HGVS/genomic-coordinate inputs, batch/streaming inference, and result caching beyond the
  embedding artifact store — later specs.
