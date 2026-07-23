# AI Model Phase 4: Design and Docking Implementation Plan

> **Superseded 2026-07-21:** Do not execute this local-model plan. The project now requires remote-only model and scientific-tool execution. Use [`2026-07-21-hosted-tools-full-connectivity.md`](2026-07-21-hosted-tools-full-connectivity.md), which preserves the safety gates while moving execution to authenticated hosted APIs.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace RFdiffusion, ProteinMPNN, and DiffDock stubs with explicit, local, biosecurity-gated, hypothesis-only runners.

**Architecture:** Give each design backend a dedicated validator and runner using the Phase 0 process contract. Keep orchestration in `DesignModeClient`, disallow implicit research routing, and enforce hypothesis-only evidence at both controller and evidence-policy layers.

**Tech Stack:** Python, upstream local model CLIs, PDB/mmCIF and ligand validation, GPU readiness, pytest fixtures.

---

## File map

- Create `bioagent/integrations/rfdiffusion_local.py`, `proteinmpnn_local.py`, `diffdock_local.py`.
- Modify `bioagent/integrations/design_mode.py`, `bioagent/config.py`, `controller.py`, and `research/model_evidence.py`.
- Create focused tests and fixtures under `tests/fixtures/design_models/`.
- Modify `docs/external-tool-sources.md`, `docs/tool-inventory.md`, and README safety/setup guidance.

### Task 1: Verify design contracts and split safety settings

**Files:**
- Modify: `docs/external-tool-sources.md`
- Modify: `bioagent/config.py`
- Modify: `configs/system.example.toml`
- Modify: `tests/test_config.py`

- [ ] **Step 1: Verify official releases**

Record supported commit/release, installation, version probe, model/checkpoint files, exact invocation, inputs, outputs, code/weight licenses, GPU needs, and known safety constraints for RFdiffusion, ProteinMPNN, and DiffDock from their official repositories.

- [ ] **Step 2: Replace shared paths with backend settings**

Add explicit binary/repository/checkpoint/device fields per backend plus `enabled` and license acknowledgement fields. Keep the global `design_mode.enabled` and `biosecurity_ack` as mandatory outer gates. Migrate old path fields as deprecated aliases for one release.

- [ ] **Step 3: Add round-trip and blocker tests**

Assert global disabled precedes biosecurity blocker; then backend disabled, repository/binary, weights, license, GPU, and input blockers. Ensure one configured backend does not make the other two ready.

- [ ] **Step 4: Run and commit**

```bash
python3 -m pytest tests/test_config.py tests/test_ai_model_tools.py -q
git add docs/external-tool-sources.md bioagent/config.py configs/system.example.toml tests/test_config.py tests/test_ai_model_tools.py
git commit -m "docs: verify design model contracts"
```

### Task 2: RFdiffusion backbone runner

**Files:**
- Create: `bioagent/integrations/rfdiffusion_local.py`
- Create: `tests/test_rfdiffusion_local.py`

- [ ] **Step 1: Add failing tests**

Test an allowlisted `target_spec` schema, reject unknown keys and unsafe/unbounded lengths, verify exact pinned arguments, seeds, output count cap, version/device, ranked backbone parsing, coordinate validation, missing checkpoint, timeout, and malformed output.

- [ ] **Step 2: Verify red**

Run: `python3 -m pytest tests/test_rfdiffusion_local.py -q`

Expected: runner module does not exist.

- [ ] **Step 3: Implement runner**

Define `RfDiffusionRunner.readiness() -> CapabilityReadiness` and `design(target_spec, query_id) -> list[DesignCandidate]`. Translate only documented allowlisted fields, enforce `max_candidates`, use Phase 0 process execution, collect ranked PDB/mmCIF artifacts, capture seed/parameters/version, and return candidates with empty sequence and persistent backbone paths/text as supported by the existing model.

- [ ] **Step 4: Run and commit**

```bash
python3 -m pytest tests/test_rfdiffusion_local.py -q
git add bioagent/integrations/rfdiffusion_local.py tests/test_rfdiffusion_local.py tests/fixtures/design_models
git commit -m "feat: add gated RFdiffusion runner"
```

### Task 3: ProteinMPNN sequence runner

**Files:**
- Create: `bioagent/integrations/proteinmpnn_local.py`
- Create: `tests/test_proteinmpnn_local.py`

- [ ] **Step 1: Add failing tests**

Test parseable backbone requirement, chain selection, fixed-position validation if supported, exact pinned arguments, seed/temperature/candidate cap, FASTA parsing, valid amino-acid alphabet, duplicate candidate removal, rank/score preservation, and missing/malformed output.

- [ ] **Step 2: Verify red**

Run: `python3 -m pytest tests/test_proteinmpnn_local.py -q`

Expected: runner module does not exist.

- [ ] **Step 3: Implement runner**

Define `ProteinMpnnRunner.design(backbone_pdb, query_id) -> list[DesignCandidate]`. Validate coordinates before execution, invoke the pinned contract, parse ranked FASTA/score artifacts, enforce candidate limits and sequence validity, link every sequence to the backbone hash, and record version/parameters/seed.

- [ ] **Step 4: Run and commit**

```bash
python3 -m pytest tests/test_proteinmpnn_local.py -q
git add bioagent/integrations/proteinmpnn_local.py tests/test_proteinmpnn_local.py tests/fixtures/design_models
git commit -m "feat: add gated ProteinMPNN runner"
```

### Task 4: DiffDock pose runner

**Files:**
- Create: `bioagent/integrations/diffdock_local.py`
- Create: `tests/test_diffdock_local.py`

- [ ] **Step 1: Add failing tests**

Test receptor structure validation; ligand SMILES versus file handling; reject shell/control characters as data without interpreting them; exact pinned invocation; candidate cap; ranked pose selection; native confidence; receptor/ligand hashes; timeout; and invalid pose output.

- [ ] **Step 2: Verify red**

Run: `python3 -m pytest tests/test_diffdock_local.py -q`

Expected: runner module does not exist.

- [ ] **Step 3: Implement runner**

Define `DiffDockRunner.dock(receptor_pdb, ligand, query_id) -> list[DockingPose]`. Write validated inputs to controlled files, execute with an argv array, parse documented rank/confidence artifacts, validate returned coordinates, preserve native score semantics, and never label a docking score as measured affinity.

- [ ] **Step 4: Run and commit**

```bash
python3 -m pytest tests/test_diffdock_local.py -q
git add bioagent/integrations/diffdock_local.py tests/test_diffdock_local.py tests/fixtures/design_models
git commit -m "feat: add gated DiffDock runner"
```

### Task 5: Replace the shared stub and enforce policy

**Files:**
- Modify: `bioagent/integrations/design_mode.py`
- Modify: `bioagent/controller.py`
- Modify: `bioagent/research/model_evidence.py`
- Modify: `bioagent/tools/registry.py`
- Modify: `tests/test_ai_model_tools.py`
- Create: `tests/test_design_policy.py`

- [ ] **Step 1: Add failing orchestration tests**

Assert each tool dispatches only its own runner; global and backend gates block before execution; no ordinary research classification selects design tools; all records are `hypothesis`; failures produce no evidence; and configured runner state agrees with registry availability.

- [ ] **Step 2: Verify red**

Run: `python3 -m pytest tests/test_design_policy.py tests/test_ai_model_tools.py -q`

Expected: success dispatch fails because `_run_design_backend` is an unconditional stub.

- [ ] **Step 3: Inject dedicated runners**

Construct the three runners in `DesignModeClient`; remove `_run_design_backend`; route `design_backbone`, `design_sequence`, and `dock_ligand` directly. Update readiness per operation rather than one aggregate boolean. Force `ClaimTier.HYPOTHESIS` in the evidence layer based on tool identity, not caller-supplied confidence.

- [ ] **Step 4: Run and commit**

```bash
python3 -m pytest tests/test_design_policy.py tests/test_ai_model_tools.py tests/test_model_evidence.py -q
git add bioagent/integrations/design_mode.py bioagent/controller.py bioagent/research/model_evidence.py bioagent/tools/registry.py tests/test_design_policy.py tests/test_ai_model_tools.py
git commit -m "feat: wire safe local design tools"
```

### Task 6: Setup documentation and opt-in smoke tests

**Files:**
- Create: `tests/test_integration_design_models.py`
- Modify: `README.md`
- Modify: `CLAUDE.md`
- Modify: `docs/tool-inventory.md`

- [ ] **Step 1: Add opt-in smoke tests**

Guard with both `GODSGATE_RUN_LOCAL_MODEL_TESTS` and `GODSGATE_RUN_DESIGN_TESTS`, plus enabled config and biosecurity acknowledgement. Use bounded benign fixture inputs and exact prerequisite skip messages. Never download assets.

- [ ] **Step 2: Document safety and setup**

Document the two outer gates, backend-specific licenses/assets, GPU posture, configuration, candidate caps, data/artifact handling, hypothesis-only semantics, and exact doctor/smoke commands. State clearly that the tools are not implicitly invoked and do not validate biological function, safety, affinity, or efficacy.

- [ ] **Step 3: Verify Phase 4**

```bash
python3 -m pytest tests/test_rfdiffusion_local.py tests/test_proteinmpnn_local.py tests/test_diffdock_local.py tests/test_design_policy.py tests/test_ai_model_tools.py -q
python3 -m pytest -q
```

Expected: all offline tests pass; design smoke tests skip by default.

- [ ] **Step 4: Commit**

```bash
git add tests/test_integration_design_models.py README.md CLAUDE.md docs/tool-inventory.md
git commit -m "docs: document gated design model setup"
```
