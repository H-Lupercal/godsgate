# AI Model Phase 0: Shared Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make readiness, credentials, hosted failures, local process execution, provenance, and evidence validation truthful and reusable before completing any provider backend.

**Architecture:** Extend the existing `model_service.py` and `local_models.py` contracts, add one bounded hosted retry helper and one shell-free local process runner, then migrate capability reporting to a typed readiness payload. Keep backend-specific request and parsing logic out of the shared layer.

**Tech Stack:** Python 3.11+, dataclasses, `urllib`, `subprocess`, `unittest`, pytest.

---

## File map

- Modify `bioagent/integrations/model_service.py`: stable blocker/error/readiness/credential/redaction contract.
- Create `bioagent/integrations/model_transport.py`: retry and bounded JSON-call orchestration around injected callables.
- Modify `bioagent/integrations/local_models.py`: precise local prerequisite helpers.
- Create `bioagent/integrations/process_runner.py`: isolated, bounded, shell-free command execution.
- Create `bioagent/integrations/model_cache.py`: canonical cache identity and artifact checks.
- Modify `bioagent/research/model_evidence.py`: model-evidence validation and backend-specific tier enforcement.
- Modify `bioagent/research/execution.py`: serialize typed readiness without claiming live verification.
- Modify `tests/test_model_service.py`, `tests/test_local_models.py`, `tests/test_model_evidence.py`.
- Create `tests/test_model_transport.py`, `tests/test_process_runner.py`.

### Task 1: Stable readiness and credential contract

**Files:**
- Modify: `bioagent/integrations/model_service.py`
- Modify: `tests/test_model_service.py`

- [ ] **Step 1: Add failing contract tests**

Add these tests to `tests/test_model_service.py`:

```python
import os
import unittest
from unittest.mock import patch

from bioagent.integrations.model_service import (
    CapabilityReadiness,
    ModelBlocker,
    ModelLifecycleState,
    redact_text,
    resolve_credential,
)


class ModelServiceContractTests(unittest.TestCase):
    def test_readiness_distinguishes_local_and_live_verification(self) -> None:
        value = CapabilityReadiness.configured_ready(provider="biohub")
        self.assertEqual(value.state, ModelLifecycleState.READY)
        self.assertTrue(value.ready_local)
        self.assertFalse(value.live_verified)
        self.assertEqual(value.to_dict()["provider"], "biohub")

    def test_credential_precedence_is_godsgate_then_native_then_setting(self) -> None:
        with patch.dict(os.environ, {"GODSGATE_X": "preferred", "X_TOKEN": "native"}, clear=False):
            self.assertEqual(resolve_credential("setting", ("GODSGATE_X", "X_TOKEN")), "preferred")
        with patch.dict(os.environ, {"X_TOKEN": "native"}, clear=True):
            self.assertEqual(resolve_credential("setting", ("GODSGATE_X", "X_TOKEN")), "native")
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(resolve_credential("setting", ("GODSGATE_X", "X_TOKEN")), "setting")

    def test_redaction_removes_each_registered_secret(self) -> None:
        self.assertEqual(redact_text("Bearer secret-a and secret-b", ("secret-a", "secret-b")), "Bearer [REDACTED] and [REDACTED]")

    def test_blocked_payload_uses_stable_blocker(self) -> None:
        value = CapabilityReadiness.blocked(ModelBlocker.SDK_MISSING, detail="Install esm.", provider="biohub")
        self.assertEqual(value.to_dict()["blocker"], "sdk_missing")
```

- [ ] **Step 2: Run the tests and verify red**

Run: `python3 -m pytest tests/test_model_service.py -q`

Expected: collection fails because the new readiness types and helpers do not exist.

- [ ] **Step 3: Implement the contract**

In `bioagent/integrations/model_service.py`, retain the public exception names and add:

```python
from dataclasses import asdict, dataclass
from enum import Enum
import os
from typing import Mapping, Sequence


class ModelLifecycleState(str, Enum):
    DISABLED = "disabled"
    CONFIGURED = "configured"
    READY = "ready"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    BLOCKED = "blocked"
    FAILED = "failed"


class ModelBlocker(str, Enum):
    DISABLED = "disabled"
    CREDENTIAL_MISSING = "credential_missing"
    CREDENTIAL_REJECTED = "credential_rejected"
    LICENSE_NOT_ACCEPTED = "license_not_accepted"
    SDK_MISSING = "sdk_missing"
    BINARY_MISSING = "binary_missing"
    REPOSITORY_MISSING = "repository_missing"
    WEIGHTS_MISSING = "weights_missing"
    DATABASE_MISSING = "database_missing"
    GPU_UNAVAILABLE = "gpu_unavailable"
    INSUFFICIENT_GPU_MEMORY = "insufficient_gpu_memory"
    PROVIDER_RATE_LIMITED = "provider_rate_limited"
    PROVIDER_QUOTA_EXHAUSTED = "provider_quota_exhausted"
    PROVIDER_UNAVAILABLE = "provider_unavailable"
    UNSUPPORTED_MODEL_VERSION = "unsupported_model_version"
    RESPONSE_SCHEMA_CHANGED = "response_schema_changed"
    OUTPUT_MISSING = "output_missing"
    OUTPUT_INVALID = "output_invalid"
    UNSAFE_DESIGN_MODE_DISABLED = "unsafe_design_mode_disabled"


@dataclass(frozen=True)
class CapabilityReadiness:
    state: ModelLifecycleState
    ready_local: bool
    live_verified: bool = False
    blocker: str | None = None
    detail: str = ""
    provider: str = ""
    backend: str = ""

    @classmethod
    def configured_ready(cls, *, provider: str = "", backend: str = "") -> "CapabilityReadiness":
        return cls(ModelLifecycleState.READY, True, False, provider=provider, backend=backend)

    @classmethod
    def blocked(
        cls,
        blocker: ModelBlocker,
        *,
        detail: str,
        provider: str = "",
        backend: str = "",
    ) -> "CapabilityReadiness":
        return cls(ModelLifecycleState.BLOCKED, False, False, blocker.value, detail, provider, backend)

    def to_dict(self) -> dict[str, object]:
        payload = asdict(self)
        payload["state"] = self.state.value
        payload["ready"] = self.ready_local
        return payload


def resolve_credential(
    setting_value: str,
    env_names: Sequence[str],
    *,
    environ: Mapping[str, str] | None = None,
) -> str:
    source = os.environ if environ is None else environ
    for name in env_names:
        value = str(source.get(name, "") or "").strip()
        if value:
            return value
    return str(setting_value or "").strip()


def redact_text(text: str, secrets: Sequence[str]) -> str:
    redacted = str(text or "")
    for secret in sorted({str(item) for item in secrets if str(item)}, key=len, reverse=True):
        redacted = redacted.replace(secret, "[REDACTED]")
    return redacted
```

Update `auth_blocker()` so 401/403 map to `credential_rejected`, 429 maps to `provider_rate_limited`, and other 5xx/transport failures map to `provider_unavailable`. Keep a compatibility helper that reads historical blocker strings but emit only the stable values for new records.

- [ ] **Step 4: Run focused tests**

Run: `python3 -m pytest tests/test_model_service.py -q`

Expected: all model-service tests pass.

- [ ] **Step 5: Commit**

```bash
git add bioagent/integrations/model_service.py tests/test_model_service.py
git commit -m "feat: standardize model readiness and credentials"
```

### Task 2: Bounded hosted retry helper

**Files:**
- Create: `bioagent/integrations/model_transport.py`
- Create: `tests/test_model_transport.py`

- [ ] **Step 1: Write retry-policy tests**

Create `tests/test_model_transport.py` with fake callables proving: success returns immediately; 401 never retries; 429 honors bounded retry; 500 retries; malformed non-dict responses fail as schema changes; secrets are redacted from errors.

Use this concrete test shape:

```python
def test_unauthorized_does_not_retry() -> None:
    calls = 0
    def operation() -> dict:
        nonlocal calls
        calls += 1
        raise HttpStatusError(401, "Bearer hidden-token")
    with pytest.raises(ModelServiceAuthError) as caught:
        call_json(operation, policy=RetryPolicy(max_attempts=3), secrets=("hidden-token",), sleep=lambda _: None)
    assert calls == 1
    assert "hidden-token" not in str(caught.value)


def test_rate_limit_retries_then_returns_object() -> None:
    responses: list[object] = [HttpStatusError(429, "slow"), {"ok": True}]
    result = call_json(lambda: _pop_or_raise(responses), policy=RetryPolicy(max_attempts=2), sleep=lambda _: None)
    assert result == {"ok": True}
```

- [ ] **Step 2: Verify tests fail**

Run: `python3 -m pytest tests/test_model_transport.py -q`

Expected: import failure for `model_transport`.

- [ ] **Step 3: Implement `model_transport.py`**

Define `HttpStatusError(status, message, retry_after=None)`, immutable `RetryPolicy(max_attempts=3, base_delay_seconds=0.25, max_delay_seconds=5.0)`, and `call_json(operation, policy, secrets=(), sleep=time.sleep, max_payload_bytes=10_000_000)`. `call_json` accepts an injected zero-argument callable, validates a dictionary response, rejects a canonical JSON serialization larger than `max_payload_bytes`, retries only 429 and 5xx/connection failures, caps `Retry-After`, and raises existing typed model-service exceptions with redacted messages.

Do not perform HTTP directly in this module; provider adapters remain responsible for constructing calls.

- [ ] **Step 4: Run tests**

Run: `python3 -m pytest tests/test_model_transport.py tests/test_model_service.py -q`

Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add bioagent/integrations/model_transport.py tests/test_model_transport.py
git commit -m "feat: add bounded hosted model retries"
```

### Task 3: Local accelerator and cache identity primitives

**Files:**
- Modify: `bioagent/integrations/local_models.py`
- Modify: `tests/test_local_models.py`
- Create: `bioagent/integrations/model_cache.py`
- Create: `tests/test_model_cache.py`

- [ ] **Step 1: Add failing accelerator and cache tests**

Test no GPU, CUDA reported through torch, `nvidia-smi` GPU name/free/total memory parsing, a backend minimum-memory failure, canonical cache equality across dictionary order, cache invalidation by model/version/parameters/assets, and rejection of unknown model or asset versions.

- [ ] **Step 2: Verify red**

Run: `python3 -m pytest tests/test_local_models.py tests/test_model_cache.py -q`

Expected: accelerator detail and model cache modules do not exist.

- [ ] **Step 3: Implement accelerator status**

Add immutable `AcceleratorStatus(available: bool, kind: str, devices: tuple[str, ...], free_memory_mb: int | None, total_memory_mb: int | None)` and `accelerator_status()`. Prefer an importable torch CUDA probe, otherwise run `nvidia-smi --query-gpu=name,memory.free,memory.total --format=csv,noheader,nounits` with a five-second timeout. Parsing failure returns an unavailable status without raising. Add `require_gpu_memory(status, minimum_mb) -> tuple[bool, ModelBlocker | None]` returning `GPU_UNAVAILABLE` or `INSUFFICIENT_GPU_MEMORY` precisely.

- [ ] **Step 4: Implement canonical cache identity**

Create:

```python
@dataclass(frozen=True)
class ModelCacheKey:
    backend: str
    model: str
    model_version: str
    input_hash: str
    parameters: Mapping[str, object]
    asset_versions: Mapping[str, str]

    def digest(self) -> str:
        payload = {
            "backend": self.backend,
            "model": self.model,
            "model_version": self.model_version,
            "input_hash": self.input_hash,
            "parameters": dict(self.parameters),
            "asset_versions": dict(self.asset_versions),
        }
        if not self.model_version or any(not value for value in self.asset_versions.values()):
            raise ValueError("model and asset versions are required for cache reuse")
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()
```

Add `validate_cached_artifacts(paths, expected_hashes)` that resolves every path under an allowed cache root and verifies SHA-256 before reuse.

- [ ] **Step 5: Run and commit**

```bash
python3 -m pytest tests/test_local_models.py tests/test_model_cache.py -q
git add bioagent/integrations/local_models.py bioagent/integrations/model_cache.py tests/test_local_models.py tests/test_model_cache.py
git commit -m "feat: validate model hardware and cache identity"
```

### Task 4: Isolated local process runner

**Files:**
- Create: `bioagent/integrations/process_runner.py`
- Create: `tests/test_process_runner.py`

- [ ] **Step 1: Write failing process tests**

Cover argument-array execution, `shell=False`, timeout translation, nonzero exit, stdout/stderr truncation, secret redaction, and required-output validation. Use a temporary executable fixture rather than any biological model.

- [ ] **Step 2: Verify red**

Run: `python3 -m pytest tests/test_process_runner.py -q`

Expected: import failure for `process_runner`.

- [ ] **Step 3: Implement the runner**

Create immutable `ProcessResult(argv: tuple[str, ...], returncode: int, stdout: str, stderr: str, elapsed_seconds: float)` and:

```python
def run_model_process(
    argv: Sequence[str],
    *,
    cwd: str | Path,
    timeout_seconds: int,
    env: Mapping[str, str] | None = None,
    secrets: Sequence[str] = (),
    required_outputs: Sequence[str | Path] = (),
    output_limit: int = 100_000,
) -> ProcessResult:
```

Reject an empty argv; call `subprocess.run(list(argv), shell=False, start_new_session=True, check=False, capture_output=True, text=True, cwd=str(cwd), env=dict(env) if env is not None else None, timeout=timeout_seconds)`; redact/truncate output; translate timeout and nonzero exit to `ModelServiceRequestError`; translate absent required files to `ModelServiceNotFoundError`; never include environment values in the result.

- [ ] **Step 4: Run tests**

Run: `python3 -m pytest tests/test_process_runner.py -q`

Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add bioagent/integrations/process_runner.py tests/test_process_runner.py
git commit -m "feat: isolate local model processes"
```

### Task 5: Evidence validation and backend-specific tiers

**Files:**
- Modify: `bioagent/research/model_evidence.py`
- Modify: `tests/test_model_evidence.py`

- [ ] **Step 1: Add failing policy tests**

Add tests proving `observed` is rejected for model evidence, embeddings with no confidence remain hypothesis-tier without pretending to be a function claim, design/docking tools are always hypothesis-tier, and non-finite confidence is rejected.

- [ ] **Step 2: Run red tests**

Run: `python3 -m pytest tests/test_model_evidence.py -q`

Expected: failures because the current builder permits non-finite values and has no forced hypothesis tool set.

- [ ] **Step 3: Implement validation**

Add `HYPOTHESIS_ONLY_TOOLS = frozenset({"embed_protein_sequence", "design_protein_backbone", "design_protein_sequence", "dock_ligand"})`, validate confidence with `math.isfinite`, force those tools to `ClaimTier.HYPOTHESIS`, and add `validate_model_evidence(record)` that rejects `observed`, empty model/tool/input hashes, and missing provenance keys `backend`, `input_hash`, and `executed_at` for newly executed model records.

Call validation from `build_model_evidence` after constructing the record. Update controller helpers in the later Phase 5 plan to provide the new provenance fields; during Phase 0, add compatibility defaults in the controller's `_model_record` so existing tests stay green.

- [ ] **Step 4: Run focused regression tests**

Run: `python3 -m pytest tests/test_model_evidence.py tests/test_ai_model_tools.py -q`

Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add bioagent/research/model_evidence.py bioagent/controller.py tests/test_model_evidence.py tests/test_ai_model_tools.py
git commit -m "feat: validate model evidence contracts"
```

### Task 6: Typed capability serialization

**Files:**
- Modify: `bioagent/research/execution.py`
- Modify: `tests/test_ai_model_tools.py`
- Modify: `tests/test_capability_matrix.py`

- [ ] **Step 1: Add failing capability tests**

Assert that disabled/stubbed adapters are `ready=False`, locally configured hosted adapters are `ready_local=True` and `live_verified=False`, and blocker values use the stable vocabulary.

- [ ] **Step 2: Run red tests**

Run: `python3 -m pytest tests/test_ai_model_tools.py tests/test_capability_matrix.py -q`

Expected: failures against legacy blocker strings and boolean-only readiness.

- [ ] **Step 3: Migrate `_client_readiness` and AI status rows**

Accept either a new `CapabilityReadiness` or a legacy `(bool, blocker)` tuple during migration. Serialize `ready`, `ready_local`, `live_verified`, `state`, `blocker`, `detail`, `provider`, and `backend`. Explicitly force known unconditional stubs to `response_schema_changed` or `output_invalid` until their provider phase replaces them; they must not report ready solely because credentials, SDK, or weights exist.

- [ ] **Step 4: Run Phase 0 verification**

```bash
python3 -m pytest tests/test_model_service.py tests/test_model_transport.py tests/test_process_runner.py tests/test_local_models.py tests/test_model_evidence.py tests/test_ai_model_tools.py tests/test_capability_matrix.py -q
python3 -m pytest -q
```

Expected: focused and full suites pass.

- [ ] **Step 5: Commit**

```bash
git add bioagent/research/execution.py tests/test_ai_model_tools.py tests/test_capability_matrix.py
git commit -m "feat: report truthful model capability states"
```
