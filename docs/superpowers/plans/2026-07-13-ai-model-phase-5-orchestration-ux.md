# AI Model Phase 5: Orchestration and UX Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make configuration, capability reporting, onboarding, routing, run artifacts, post-run verification, and documentation agree for every completed AI backend.

**Architecture:** Treat provider/backend readiness as structured data consumed by CLI, frontend, and orchestration. Keep ordinary research routing conservative, expose optional live probes explicitly, and ensure blocked/failed model calls cannot create evidence or improve readiness.

**Tech Stack:** Python CLI/controller/research workflow, TOML/environment configuration, JSON artifacts, pytest.

---

## File map

- Modify `.env.example`, `configs/system.example.toml`, `bioagent/config.py`.
- Modify `bioagent/onboarding.py`, `bioagent/cli.py`, `bioagent/research/execution.py`.
- Modify `bioagent/controller.py`, `bioagent/tools/registry.py`, and research routing.
- Modify `bioagent/research/post_run_verification.py`, run index/artifact code, and focused tests.
- Modify README, CLAUDE, tool inventory, workflow, and external-source documentation.

### Task 1: Complete secret-safe configuration and environment loading contract

**Files:**
- Modify: `.env.example`
- Modify: `bioagent/config.py`
- Modify: `configs/system.example.toml`
- Modify: `tests/test_config.py`
- Modify: `tests/test_onboarding.py`

- [ ] **Step 1: Add failing configuration tests**

Assert all provider variables are recognized, preferred/native/legacy precedence is correct, blank values do not override settings, generated TOML strips every secret, deprecated aliases emit a warning, and default hosted/heavy/design services remain disabled.

- [ ] **Step 2: Decide and test `.env` behavior**

Use the approved local-first rule: Godsgate does not silently parse arbitrary `.env` files inside library imports. Add an explicit CLI option `--env-file PATH` available to `doctor`, `onboarding`, `serve`, and execution commands. The loader accepts simple dotenv key/value syntax, refuses files with group/world permissions unless `--allow-insecure-env-file` is explicitly supplied, loads only allowlisted Godsgate/provider variables, and never prints values.

- [ ] **Step 3: Implement allowlisted loading**

Create `load_environment_file(path, allow_insecure=False) -> list[str]` in `bioagent/config.py` or a focused `bioagent/environment.py`. Return names loaded, not values. Reject malformed lines, command substitution, `export` shell syntax, and unknown keys; this is a parser, never `source` or shell execution.

- [ ] **Step 4: Update examples and commit**

```bash
python3 -m pytest tests/test_config.py tests/test_onboarding.py -q
git add .env.example bioagent/config.py bioagent/environment.py configs/system.example.toml tests/test_config.py tests/test_onboarding.py
git commit -m "feat: load model credentials explicitly and safely"
```

### Task 2: Unified doctor and capability output

**Files:**
- Modify: `bioagent/research/execution.py`
- Modify: `bioagent/onboarding.py`
- Modify: `bioagent/cli.py`
- Modify: `tests/test_capability_matrix.py`
- Modify: `tests/test_onboarding.py`

- [ ] **Step 1: Add failing capability-row tests**

For every backend assert rows expose `state`, `configured`, `ready`, `ready_local`, `live_verified`, `provider`, `backend`, `model`, `blocker`, `detail`, `remote_data`, `license_required`, and `accelerator`. Verify stubbed/track-only tools cannot appear ready.

- [ ] **Step 2: Add live-probe CLI tests**

Test `doctor --live-models` dispatch with fake probes, no-probe default behavior, quota/auth/service classifications, timeout bounds, and secret-free JSON/text output. Live probes must not submit full biological workloads; use only a provider-documented lightweight status/model-list operation or report `live_probe_unsupported`.

- [ ] **Step 3: Implement shared serialization**

Replace ad hoc AI capability dictionaries with `CapabilityReadiness.to_dict()` plus operation metadata. Onboarding derives shortest-path instructions from stable blockers and lists exact environment names, install extras, assets, acknowledgements, and commands without embedding credentials.

- [ ] **Step 4: Run and commit**

```bash
python3 -m pytest tests/test_capability_matrix.py tests/test_onboarding.py tests/test_ai_model_tools.py -q
git add bioagent/research/execution.py bioagent/onboarding.py bioagent/cli.py tests/test_capability_matrix.py tests/test_onboarding.py
git commit -m "feat: unify AI model capability reporting"
```

### Task 3: Conservative routing and explicit fallback policy

**Files:**
- Modify: `bioagent/controller.py`
- Modify: `bioagent/tools/registry.py`
- Modify: `bioagent/research/execution.py`
- Modify: `bioagent/workflow/executor.py`
- Modify: `tests/test_research_execution.py`
- Modify: `tests/test_research_workflow_executor.py`

- [ ] **Step 1: Add failing routing tests**

Prove AlphaFold DB precedes prediction on accession requests, explicit backend selection is honored, no scientifically different backend is silently substituted, configured fallback order records every attempt/reason, design tools are never selected automatically, and failed requests generate no placeholder evidence.

- [ ] **Step 2: Verify red**

Run: `python3 -m pytest tests/test_research_execution.py tests/test_research_workflow_executor.py -q`

Expected: tests expose any implicit fallback, missing attempt provenance, or design selection.

- [ ] **Step 3: Add an explicit backend policy**

Represent a fallback request as an ordered immutable list of backend IDs supplied by config/runtime options. For each attempt write backend, start/end time, state, stable blocker/failure, and whether remote data transmission occurred. Stop on first validated success. With no explicit policy, invoke only the selected backend.

Keep `fold_then_search` behavior: AlphaFold DB lookup, then selected predictor only on not-found, then Foldseek only on validated structure. Provider failure is not equivalent to AlphaFold not-found.

- [ ] **Step 4: Run and commit**

```bash
python3 -m pytest tests/test_research_execution.py tests/test_research_workflow_executor.py tests/test_structure_controllers.py -q
git add bioagent/controller.py bioagent/tools/registry.py bioagent/research/execution.py bioagent/workflow/executor.py tests/test_research_execution.py tests/test_research_workflow_executor.py
git commit -m "feat: route AI model execution explicitly"
```

### Task 4: Run artifacts and post-run verification

**Files:**
- Modify: `bioagent/research/post_run_verification.py`
- Modify: `bioagent/export/run_index.py`
- Modify: `bioagent/research/model_evidence.py`
- Modify: `tests/test_post_run_verification_planner.py`
- Modify: `tests/test_run_index.py`
- Modify: `tests/test_model_evidence.py`

- [ ] **Step 1: Add failing artifact tests**

Assert succeeded model calls index evidence/artifacts; blocked calls index blocker and shortest fix; failed calls index sanitized diagnostics but no evidence; persistent artifact hashes resolve inside the run/cache root; temporary paths never survive; remote-data disclosure and cached/live state are present.

- [ ] **Step 2: Add readiness regression tests**

Prove embeddings alone do not support function claims, docking scores are not affinity observations, AlphaMissense remains non-clinical, low/uncalibrated results retain limitations, design remains hypothesis-only, and failed requested execution cannot improve manuscript readiness.

- [ ] **Step 3: Implement artifact consistency**

Add one model-execution summary collection with operation/backend/model/version/input hash/state/blocker/failure/artifacts/remote-data/cache metadata. Post-run verification consumes it instead of inferring execution from configuration. Run index links only validated persistent artifacts and rejects paths outside allowed roots.

- [ ] **Step 4: Run and commit**

```bash
python3 -m pytest tests/test_post_run_verification_planner.py tests/test_run_index.py tests/test_model_evidence.py -q
git add bioagent/research/post_run_verification.py bioagent/export/run_index.py bioagent/research/model_evidence.py tests/test_post_run_verification_planner.py tests/test_run_index.py tests/test_model_evidence.py
git commit -m "feat: verify AI model execution artifacts"
```

### Task 5: End-to-end tool registry matrix

**Files:**
- Modify: `tests/test_ai_model_tools.py`
- Create: `tests/test_ai_model_registry_matrix.py`

- [ ] **Step 1: Build a parameterized backend matrix**

Include every executable operation: AlphaFold DB, AlphaMissense, ESM Atlas, ESM C, Biohub structure, NIM Boltz-2/OpenFold3/Evo 2, BioLib DeepTMHMM/SignalP/DeepLoc, local ESMFold/ColabFold/Boltz/Chai/AlphaFold3, CLEAN/DeepFRI, RFdiffusion/ProteinMPNN/DiffDock.

For each row provide fake adapter result and assert manifest name/schema, readiness, controller dispatch, typed result, evidence tier, provenance, failure behavior, and post-run state. Include track-only rows and assert they are absent from executable readiness.

- [ ] **Step 2: Run the matrix**

Run: `python3 -m pytest tests/test_ai_model_registry_matrix.py tests/test_ai_model_tools.py -q`

Expected: all matrix rows pass offline.

- [ ] **Step 3: Commit**

```bash
git add tests/test_ai_model_registry_matrix.py tests/test_ai_model_tools.py
git commit -m "test: cover every AI model registry route"
```

### Task 6: User documentation and final verification

**Files:**
- Modify: `README.md`
- Modify: `CLAUDE.md`
- Modify: `docs/tool-inventory.md`
- Modify: `docs/workflow.md`
- Modify: `docs/external-tool-sources.md`

- [ ] **Step 1: Add one authoritative setup matrix**

Document per operation: default state, remote/local/lookup mode, key, SDK/binary, assets/databases, GPU, license/use context, data transmission, likely cost/quota, model version, capability command, and smoke-test command. Link other docs to this matrix instead of duplicating contradictory instructions.

- [ ] **Step 2: Document failure meanings**

List stable blockers and shortest paths, clarify `ready_local` versus `live_verified`, explain skipped live/heavy tests, and state that prediction/design evidence cannot become observation.

- [ ] **Step 3: Run final verification**

```bash
python3 -m pytest tests/test_model_service.py tests/test_local_models.py tests/test_ai_model_tools.py tests/test_ai_model_registry_matrix.py tests/test_capability_matrix.py tests/test_post_run_verification_planner.py -q
python3 -m bioagent.cli show-tools --config configs/system.toml
python3 -m bioagent.cli doctor --config configs/system.toml --workflow configs/hermes_research_paper_workflow.yaml
python3 -m pytest -q
```

Expected: all offline tests pass; doctor is secret-free; disabled optional backends report precise blockers; network/heavy/design tests remain skipped unless explicitly enabled.

- [ ] **Step 4: Commit**

```bash
git add README.md CLAUDE.md docs/tool-inventory.md docs/workflow.md docs/external-tool-sources.md
git commit -m "docs: complete AI model setup and operations"
```
