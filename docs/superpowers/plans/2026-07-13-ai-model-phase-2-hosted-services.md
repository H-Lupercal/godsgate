# AI Model Phase 2: Hosted Services Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Complete Biohub ESM C/structure inference, verify all NVIDIA NIM operations, and make BioLib protein-feature tools authenticate and execute through real provider contracts.

**Architecture:** Put unstable SDK details behind narrow provider facades, keep each scientific operation's request/parser independent, and inject facades into existing clients. Use isolated BioLib worker execution if the SDK only supports environment-based authentication.

**Tech Stack:** Python, optional `esm` and `pybiolib` SDKs, official NVIDIA REST contracts, typed Godsgate results, pytest fixtures.

---

## File map

- Create `bioagent/integrations/biohub.py` and `tests/test_biohub.py`.
- Modify `bioagent/integrations/esm_embeddings.py` and `bioagent/integrations/structure_prediction.py`.
- Modify `bioagent/integrations/bionemo_nim.py`; create `tests/test_bionemo_nim.py`.
- Create `bioagent/integrations/biolib_worker.py`; modify `protein_features.py`; create `tests/test_biolib_worker.py`.
- Modify `bioagent/config.py`, `pyproject.toml`, `environment.yml`, and dependency locks only after verifying compatible SDK versions.
- Create sanitized fixtures under `tests/fixtures/hosted_models/`.
- Modify `docs/external-tool-sources.md` before each provider implementation.

### Task 1: Verify provider contracts and pin optional dependencies

**Files:**
- Modify: `docs/external-tool-sources.md`
- Modify: `pyproject.toml`
- Modify: `environment.yml`

- [ ] **Step 1: Verify Biohub**

From `https://github.com/Biohub/esm` and `https://biohub.ai/api-reference/`, record the current package/version, ESM C client constructor, encode/logits embedding calls, sequence-structure client call, model identifiers, returned object fields, token handling, API terms, and quota behavior.

- [ ] **Step 2: Verify NVIDIA operations independently**

From official NIM documentation, record separate base/path, payload, synchronous/asynchronous envelope, result fields, auth, and model/version metadata for Boltz-2, OpenFold3, and Evo 2. Do not infer one operation from another.

- [ ] **Step 3: Verify BioLib tools independently**

From BioLib and DTU primary sources, record the current `pybiolib` package/version, authentication method, app IDs, CLI flags, result object methods, output files, and license/use-context terms for DeepTMHMM, SignalP 6, and DeepLoc 2.1.

- [ ] **Step 4: Update dependency extras**

Add a `hosted-models` optional dependency group containing only the verified compatible `esm` and `pybiolib` distributions. Do not add either to the default install. Regenerate lock files with the repository's documented lock command and confirm the core environment remains unchanged without the extra.

- [ ] **Step 5: Commit**

```bash
git add docs/external-tool-sources.md pyproject.toml environment.yml requirements.lock requirements-dev.lock
git commit -m "docs: verify hosted model provider contracts"
```

### Task 2: Biohub facade and ESM C embeddings

**Files:**
- Create: `bioagent/integrations/biohub.py`
- Create: `tests/test_biohub.py`
- Modify: `bioagent/integrations/esm_embeddings.py`
- Modify: `tests/test_ai_model_tools.py`

- [ ] **Step 1: Write failing facade tests**

Inject a fake SDK factory and assert token/model/base URL are passed explicitly, the facade calls the verified encode/logits sequence, residue embeddings are converted to a finite numeric array, mean pooling is deterministic, and missing/NaN/wrong-rank data raises output-invalid. Assert no token appears in exceptions.

- [ ] **Step 2: Verify red**

Run: `python3 -m pytest tests/test_biohub.py -q`

Expected: import failure for `biohub`.

- [ ] **Step 3: Implement the narrow facade**

Define immutable `BiohubEmbeddingResult` and `BiohubStructureResult` dataclasses with these fields:

```python
@dataclass(frozen=True)
class BiohubEmbeddingResult:
    residue_embeddings: object
    sequence_embedding: list[float]
    model: str
    model_version: str
    dimensions: int


@dataclass(frozen=True)
class BiohubStructureResult:
    structure_text: str
    structure_format: str
    mean_plddt: float | None
    model: str
    model_version: str


```

Implement `BiohubFacade.__init__(*, token: str, base_url: str, sdk_factory: object | None = None)`, `BiohubFacade.embed(sequence: str, *, model: str) -> BiohubEmbeddingResult`, and `BiohubFacade.fold(sequence: str, *, model: str) -> BiohubStructureResult`. The constructor rejects blank credentials, stores no printable token representation, and chooses the injected factory or a lazy production factory. The production factory imports the verified SDK lazily. The two methods invoke only the verified SDK operations from Task 1, validate tensors/results, and translate SDK auth, quota, transport, and schema exceptions to stable model-service errors. Keep SDK object access inside this module.

- [ ] **Step 4: Persist embeddings safely**

Replace `_run_embedding` with the facade call. Persist residue embeddings in the verified compact format supported by the installed stack (NumPy `.npy` if NumPy is already a transitive dependency; otherwise a bounded binary float file) and JSON metadata containing input hash, pooling method, dimensions, dtype, model/version, SDK version, and artifact SHA-256. Do not persist a large JSON vector.

- [ ] **Step 5: Run and commit**

```bash
python3 -m pytest tests/test_biohub.py tests/test_ai_model_tools.py -q
git add bioagent/integrations/biohub.py bioagent/integrations/esm_embeddings.py tests/test_biohub.py tests/test_ai_model_tools.py tests/fixtures/hosted_models
git commit -m "feat: execute Biohub ESM C embeddings"
```

### Task 3: Biohub structure prediction

**Files:**
- Modify: `bioagent/integrations/biohub.py`
- Modify: `bioagent/integrations/structure_prediction.py`
- Modify: `tests/test_biohub.py`
- Modify: `tests/test_structure_controllers.py`

- [ ] **Step 1: Add failing fold tests**

Use a fake verified SDK result to assert PDB/mmCIF, model/version, confidence, and input identity are preserved. Test missing structure, malformed coordinates, rejected token, quota error, and provider schema change.

- [ ] **Step 2: Verify red**

Run: `python3 -m pytest tests/test_biohub.py tests/test_structure_controllers.py -q`

Expected: the current `_predict_esmfold_forge` unconditional error fails the success test.

- [ ] **Step 3: Replace the stub**

Rename the configured backend from legacy `esmfold_forge` to `biohub_structure`, retaining the old value as a one-release alias with a warning. Call `BiohubFacade.fold`; translate the typed facade result to `PredictedStructure`; validate structure text with the Phase 1 structure validator; record remote provider and data-transmission provenance.

- [ ] **Step 4: Run and commit**

```bash
python3 -m pytest tests/test_biohub.py tests/test_structure_controllers.py tests/test_ai_model_tools.py -q
git add bioagent/integrations/biohub.py bioagent/integrations/structure_prediction.py tests/test_biohub.py tests/test_structure_controllers.py
git commit -m "feat: execute Biohub structure prediction"
```

### Task 4: Split and verify NVIDIA NIM operation contracts

**Files:**
- Modify: `bioagent/integrations/bionemo_nim.py`
- Create: `tests/test_bionemo_nim.py`
- Create: `tests/fixtures/hosted_models/nim_boltz2.json`
- Create: `tests/fixtures/hosted_models/nim_openfold3.json`
- Create: `tests/fixtures/hosted_models/nim_evo2.json`

- [ ] **Step 1: Write operation-specific tests**

For each model, assert exact verified request construction and response parsing. Add async polling tests for only the operations documented as async, trusted-origin checks for status/result URLs, terminal success/failure/timeout, 401/403, 429, quota exhaustion, malformed envelopes, and cross-model fixture rejection.

- [ ] **Step 2: Verify red**

Run: `python3 -m pytest tests/test_bionemo_nim.py -q`

Expected: request-shape and cross-model validation tests fail against the generic `_post` implementation.

- [ ] **Step 3: Introduce operation contracts**

Define immutable `NimOperation(name, path, request_builder, response_parser, async_mode)` instances for Boltz-2, OpenFold3, and Evo 2. `_execute(operation, input)` owns auth, URL construction, transport, optional polling, and trusted-origin enforcement. Each parser returns `ComplexPrediction`, `PredictedStructure`, or `GenomicScore` directly and requires its own documented fields.

Reject absolute poll/result URLs whose normalized scheme/host/port differ from the configured trusted provider origins. Preserve safe request IDs in provenance.

- [ ] **Step 4: Run and commit**

```bash
python3 -m pytest tests/test_bionemo_nim.py tests/test_ai_model_tools.py -q
git add bioagent/integrations/bionemo_nim.py tests/test_bionemo_nim.py tests/fixtures/hosted_models
git commit -m "fix: verify NVIDIA NIM model contracts"
```

### Task 5: Isolated BioLib authentication and per-tool adapters

**Files:**
- Create: `bioagent/integrations/biolib_worker.py`
- Modify: `bioagent/integrations/protein_features.py`
- Create: `tests/test_biolib_worker.py`
- Modify: `tests/test_ai_model_tools.py`

- [ ] **Step 1: Write failing credential and worker tests**

Assert `GODSGATE_BIOLIB_TOKEN` takes precedence over `BIOLIB_TOKEN`, the worker subprocess receives only provider-native `BIOLIB_TOKEN`, the token is absent from argv/stdout/errors, each app receives its verified flags, and each output schema is parsed independently.

- [ ] **Step 2: Verify red**

Run: `python3 -m pytest tests/test_biolib_worker.py -q`

Expected: no worker exists and the current configured token is unused.

- [ ] **Step 3: Implement the worker protocol**

`biolib_worker.py` accepts `--operation`, `--input-fasta`, and `--output-json`; maps the three fixed operation names to verified app IDs/arguments; imports/authenticates BioLib; waits for completion; writes a small JSON envelope containing operation, app/version, result status, and controlled output text/files. It never accepts an arbitrary app ID or command from the CLI.

In `ProteinFeatureClient`, resolve both credential names, create a temporary FASTA/output path, build `worker_env = {**os.environ, "BIOLIB_TOKEN": token}`, and call `run_model_process([sys.executable, "-m", "bioagent.integrations.biolib_worker", "--operation", operation, "--input-fasta", str(fasta), "--output-json", str(output_json)], cwd=root, timeout_seconds=self.settings.timeout_seconds, env=worker_env, secrets=(token,), required_outputs=(output_json,))`. Parse the output through the existing dedicated parsers. Readiness requires enabled, per-tool license acceptance, SDK importability, and a credential when current provider terms require it.

- [ ] **Step 4: Run and commit**

```bash
python3 -m pytest tests/test_biolib_worker.py tests/test_ai_model_tools.py -q
git add bioagent/integrations/biolib_worker.py bioagent/integrations/protein_features.py tests/test_biolib_worker.py tests/test_ai_model_tools.py
git commit -m "feat: authenticate BioLib protein feature tools"
```

### Task 6: Hosted integration, opt-in live tests, and docs

**Files:**
- Modify: `bioagent/config.py`
- Modify: `configs/system.example.toml`
- Modify: `.env.example`
- Modify: `bioagent/controller.py`
- Modify: `tests/test_ai_model_tools.py`
- Create: `tests/test_integration_hosted_models.py`
- Modify: `README.md`
- Modify: `CLAUDE.md`

- [ ] **Step 1: Add registry-level fixture tests**

Call every hosted tool through `build_tool_registry`, inject its fake provider facade/transport, and assert typed output, evidence provenance, prediction tier, blocker behavior, and no secret serialization.

- [ ] **Step 2: Add opt-in live smoke tests**

Guard the module with `GODSGATE_RUN_NETWORK_TESTS`; additionally skip each provider unless its credential exists. Use one tiny documented input per operation, strict timeouts, and no printed raw response. A skip message must name the missing variable. Live tests are contract checks, not default CI.

- [ ] **Step 3: Complete config and environment examples**

Document `GODSGATE_BIOHUB_API_TOKEN`, deprecated Forge alias, `GODSGATE_NGC_API_KEY`, `GODSGATE_BIOLIB_TOKEN`, and `BIOLIB_TOKEN`. Keep all hosted services disabled by default and state that `.env` must be loaded into the process unless Phase 5 deliberately adds dotenv loading.

- [ ] **Step 4: Verify Phase 2**

```bash
python3 -m pytest tests/test_biohub.py tests/test_bionemo_nim.py tests/test_biolib_worker.py tests/test_ai_model_tools.py tests/test_structure_controllers.py -q
python3 -m pytest -q
```

Expected: focused and full offline suites pass. Live tests remain skipped unless explicitly enabled.

- [ ] **Step 5: Commit**

```bash
git add bioagent/config.py configs/system.example.toml .env.example bioagent/controller.py tests/test_ai_model_tools.py tests/test_integration_hosted_models.py README.md CLAUDE.md
git commit -m "feat: complete hosted AI model services"
```
