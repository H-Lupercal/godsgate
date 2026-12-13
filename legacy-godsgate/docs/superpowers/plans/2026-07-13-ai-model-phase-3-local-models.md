# AI Model Phase 3: Local Prediction and Function Models Implementation Plan

> **Superseded 2026-07-21:** Do not execute this local-model plan. The project now requires remote-only model and scientific-tool execution. Use [`2026-07-21-hosted-tools-full-connectivity.md`](2026-07-21-hosted-tools-full-connectivity.md), which moves these backends to authenticated hosted APIs.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace guessed and stubbed local invocations with verified ESMFold, ColabFold, Boltz-2, Chai-1, AlphaFold3, CLEAN, and DeepFRI adapters.

**Architecture:** Keep selection in the existing high-level clients while moving exact upstream input, invocation, version probing, and output parsing into one module per backend. All modules use the Phase 0 process runner and return existing typed result models.

**Tech Stack:** Python, upstream model CLIs/SDKs, local files, GPU readiness, pytest fixtures; no bundled weights.

---

## File map

- Create `bioagent/integrations/esmfold_local.py`, `colabfold_local.py`, `boltz_local.py`, `chai_local.py`, `clean_local.py`, `deepfri_local.py`.
- Modify `structure_prediction.py`, `local_complex.py`, `alphafold3.py`, `function_prediction.py`.
- Modify `config.py` and `configs/system.example.toml` with backend-specific settings.
- Create focused tests and sanitized fixtures under `tests/fixtures/local_models/`.
- Modify `docs/external-tool-sources.md` before each backend group.

### Task 1: Verify pinned upstream contracts and licenses

**Files:**
- Modify: `docs/external-tool-sources.md`
- Modify: `configs/system.example.toml`

- [ ] **Step 1: Verify primary sources**

For each backend, record one supported release/commit, install method, version probe, exact Python/CLI entry point, input schema, required assets, output directory/schema, accelerator support, code license, weight license, and commercial restrictions. Use only the official ESM, ColabFold, Boltz, Chai, AlphaFold3, CLEAN, and DeepFRI repositories/docs listed in the approved design.

- [ ] **Step 2: Make configuration backend-specific**

Replace ambiguous shared fields with explicit settings: ESMFold model/weights/device; ColabFold binary/database/model/device; Boltz binary/cache/device; Chai weights/device; AlphaFold3 binary/model/database/output settings; CLEAN repository/checkpoint/device; DeepFRI model/config/device. Preserve old fields for one release as deprecated aliases with warnings.

- [ ] **Step 3: Add round-trip tests and commit**

```bash
python3 -m pytest tests/test_config.py tests/test_ai_model_tools.py::AiModelToolsExecutionTests::test_settings_round_trip_includes_ai_model_sections -q
git add docs/external-tool-sources.md bioagent/config.py configs/system.example.toml tests/test_config.py tests/test_ai_model_tools.py
git commit -m "docs: pin local AI model contracts"
```

### Task 2: ESMFold and ColabFold runners

**Files:**
- Create: `bioagent/integrations/esmfold_local.py`
- Create: `bioagent/integrations/colabfold_local.py`
- Modify: `bioagent/integrations/structure_prediction.py`
- Create: `tests/test_local_structure_backends.py`

- [ ] **Step 1: Write failing runner tests**

For each backend, test exact pinned argument/API construction, version capture, device selection, success fixture, ranked output selection, confidence extraction, missing binary/weights/database, timeout, nonzero exit, missing output, malformed structure, and unsupported version.

- [ ] **Step 2: Verify red**

Run: `python3 -m pytest tests/test_local_structure_backends.py -q`

Expected: new runner modules do not exist.

- [ ] **Step 3: Implement ESMFold adapter**

Define `EsmFoldLocalRunner.readiness() -> CapabilityReadiness` and `fold(sequence, query_id) -> PredictedStructure`. Use the verified pinned SDK/CLI only, Phase 0 process execution when external, explicit artifact paths, structure validation, confidence parsing, model/SDK version capture, and persistent artifact copying. Remove the assumed `python3 -m esmfold` call from `StructurePredictionClient`.

- [ ] **Step 4: Implement ColabFold adapter**

Define `ColabFoldLocalRunner` with the same public methods. Invoke the verified `colabfold_batch` contract, distinguish binary/database/model blockers, select the top result using upstream rank metadata, preserve pLDDT/PAE/ranking files, and never select the first directory entry.

- [ ] **Step 5: Wire selection and commit**

```bash
python3 -m pytest tests/test_local_structure_backends.py tests/test_structure_controllers.py -q
git add bioagent/integrations/esmfold_local.py bioagent/integrations/colabfold_local.py bioagent/integrations/structure_prediction.py tests/test_local_structure_backends.py tests/fixtures/local_models
git commit -m "feat: add verified local structure runners"
```

### Task 3: Boltz-2 and Chai-1 local complex runners

**Files:**
- Create: `bioagent/integrations/boltz_local.py`
- Create: `bioagent/integrations/chai_local.py`
- Modify: `bioagent/integrations/local_complex.py`
- Create: `tests/test_local_complex_backends.py`

- [ ] **Step 1: Add failing backend tests**

Test component validation for protein, nucleic acid, and ligand types supported by the pinned contract; exact upstream input generation; version/device; ranked result selection; affinity units/native fields; confidence; missing assets; unsupported component types; malformed outputs; and Chai import/invocation.

- [ ] **Step 2: Verify red**

Run: `python3 -m pytest tests/test_local_complex_backends.py -q`

Expected: Chai success fails unconditionally and Boltz contract tests fail against generic JSON.

- [ ] **Step 3: Implement Boltz runner**

`BoltzLocalRunner.predict(components, predict_affinity, query_id)` writes the pinned upstream schema, invokes the verified command, identifies ranked outputs from documented metadata, validates structure, and returns `ComplexPrediction` with native confidence and affinity fields. It records the exact model/weights/software versions and rejects unsupported component fields.

- [ ] **Step 4: Implement Chai runner**

`ChaiLocalRunner.predict(components: list[dict], *, predict_affinity: bool, query_id: str) -> ComplexPrediction` calls the pinned `chai_lab` API behind a lazily imported facade. Convert supported components explicitly, pass seeds/device/output directory, preserve ranking/confidence/PAE artifacts, and return `ComplexPrediction`. Remove the unconditional stub.

- [ ] **Step 5: Wire and commit**

```bash
python3 -m pytest tests/test_local_complex_backends.py tests/test_ai_model_tools.py -q
git add bioagent/integrations/boltz_local.py bioagent/integrations/chai_local.py bioagent/integrations/local_complex.py tests/test_local_complex_backends.py tests/fixtures/local_models
git commit -m "feat: complete local complex prediction"
```

### Task 4: AlphaFold3 schema and ranked output

**Files:**
- Modify: `bioagent/integrations/alphafold3.py`
- Create: `tests/test_alphafold3_local.py`

- [ ] **Step 1: Add failing translation tests**

Test exact pinned official input JSON for each supported component type; deterministic/random seed recording; unsupported modifications/ligands/covalent bonds; terms gates; binary/model/database readiness; ranked output selection; confidence artifacts; timeout; and no-output behavior.

- [ ] **Step 2: Verify red**

Run: `python3 -m pytest tests/test_alphafold3_local.py -q`

Expected: official-schema tests fail because the current code writes `{name, components}`.

- [ ] **Step 3: Implement explicit translation**

Add `build_alphafold3_input(components, query_id, seeds)` that maps only verified protein/RNA/DNA/ligand/ion fields and raises `ValueError` for unsupported features. Invoke the pinned runner with official flags, capture version, validate output ranking/structure/confidence, and persist artifacts. Keep both weights-terms and non-commercial acknowledgements mandatory.

- [ ] **Step 4: Run and commit**

```bash
python3 -m pytest tests/test_alphafold3_local.py tests/test_ai_model_tools.py -q
git add bioagent/integrations/alphafold3.py tests/test_alphafold3_local.py tests/fixtures/local_models
git commit -m "fix: use verified AlphaFold3 local contract"
```

### Task 5: CLEAN and DeepFRI adapters

**Files:**
- Create: `bioagent/integrations/clean_local.py`
- Create: `bioagent/integrations/deepfri_local.py`
- Modify: `bioagent/integrations/function_prediction.py`
- Create: `tests/test_function_backends.py`

- [ ] **Step 1: Write failing independent-backend tests**

For CLEAN and DeepFRI separately, test version/repository/model readiness, exact pinned invocation, FASTA input, EC/GO controlled identifiers, finite scores, threshold metadata, output rank, malformed IDs/scores, timeout, and license acknowledgement. Prove scores from one backend are not interpreted with the other's threshold.

- [ ] **Step 2: Verify red**

Run: `python3 -m pytest tests/test_function_backends.py -q`

Expected: guessed generic commands and shared parser fail the pinned contracts.

- [ ] **Step 3: Implement CLEAN**

`CleanLocalRunner.predict(sequence, sequence_id)` uses the pinned repository entry point and checkpoint, validates EC identifiers with `^\d+(-|\.\d+){0,3}$` according to the verified output, stores the documented score semantics, and returns `EnzymeFunctionPrediction` with model/version/source metadata.

- [ ] **Step 4: Implement DeepFRI**

`DeepFriLocalRunner.predict(sequence, sequence_id)` uses the pinned entry point/model configuration, validates GO identifiers with `^GO:\d{7}$` and EC values independently, preserves ontology/model metadata, and returns `EnzymeFunctionPrediction`. Do not normalize its scores to CLEAN scores.

- [ ] **Step 5: Wire and commit**

```bash
python3 -m pytest tests/test_function_backends.py tests/test_ai_model_tools.py -q
git add bioagent/integrations/clean_local.py bioagent/integrations/deepfri_local.py bioagent/integrations/function_prediction.py tests/test_function_backends.py tests/fixtures/local_models
git commit -m "feat: complete local function predictors"
```

### Task 6: Local registry, artifact, and opt-in smoke tests

**Files:**
- Modify: `bioagent/controller.py`
- Modify: `tests/test_ai_model_tools.py`
- Create: `tests/test_integration_local_models.py`
- Modify: `README.md`
- Modify: `docs/tool-inventory.md`

- [ ] **Step 1: Add registry-level fixture tests**

Exercise each backend through the public registry. Assert selected backend identity, model/version, input hash, parameters, native confidence, persistent artifact paths/hashes, prediction tier, and backend-specific blockers.

- [ ] **Step 2: Add opt-in real smoke tests**

Guard with `GODSGATE_RUN_LOCAL_MODEL_TESTS`. Read only documented backend-specific asset paths, use tiny inputs, and skip with exact missing prerequisites. Do not download weights or databases.

- [ ] **Step 3: Update local setup docs**

For each backend document pinned supported version, install command/reference, required assets, storage estimate, GPU/CPU posture, license acknowledgement, config fields, status command, smoke command, and uninstall/reset path.

- [ ] **Step 4: Verify Phase 3**

```bash
python3 -m pytest tests/test_local_structure_backends.py tests/test_local_complex_backends.py tests/test_alphafold3_local.py tests/test_function_backends.py tests/test_ai_model_tools.py -q
python3 -m pytest -q
```

Expected: all offline tests pass; heavy tests skip unless explicitly enabled.

- [ ] **Step 5: Commit**

```bash
git add bioagent/controller.py tests/test_ai_model_tools.py tests/test_integration_local_models.py README.md docs/tool-inventory.md
git commit -m "docs: complete local AI model workflow"
```
