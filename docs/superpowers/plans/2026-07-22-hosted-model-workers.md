# Hosted Model Workers Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make every supported Godsgate model capability usable through a hosted API while guaranteeing that model inference, model weights, reference indexes, and scientific binaries never execute or reside on the Godsgate client host.

**Architecture:** Godsgate remains a local orchestrator: it validates requests, obtains consent, calls authenticated hosted endpoints, polls jobs, validates outputs, and stores selected result artifacts. Existing vendor APIs remain the primary route. Models without a stable vendor API run as isolated, version-pinned Modal workers behind the existing authenticated gateway. Each worker has its own image and cloud Volume, and becomes ready only after a version-matched hosted smoke test succeeds. No gateway outage or missing worker may fall back to a local model runner.

**Tech Stack:** Python 3.11/3.12, FastAPI, Modal Functions/Classes/Volumes/Secrets, vendor HTTPS APIs, typed JSON contracts, SHA-256 artifact manifests, pytest, Ruff, mypy, pinned worker lock files.

---

## Execution boundary

“Godsgate runs locally” means only the client, Hermes bridge, validation, routing, polling, and optional downloaded result artifacts run locally. Every model invocation runs in a provider cloud. Model weights, large prediction tables, GPU runtimes, and scientific binaries stay in Modal or the selected vendor service.

```text
Local machine
  Hermes -> Godsgate tool -> validate/consent -> HTTPS request
                                                |
Cloud                                           v
  vendor API, or authenticated Modal gateway -> isolated worker -> cloud Volume
                                                |
Local machine                                   v
  validate response <- poll/result/artifact manifest <- hosted job
```

The gateway currently deploys only the API shell in `services/model_gateway/modal_app.py`; its default dispatcher intentionally marks every operation unavailable. A successful gateway deployment is therefore not evidence that a model is usable.

## Exhaustive routing and completion ledger

### Operations already in the gateway registry

| Operation | Production route | Worker plan | External prerequisite | Ready criterion |
|---|---|---|---|---|
| `alphamissense` | Modal indexed lookup | Build a CPU lookup service over the official precomputed predictions; do not attempt inference because official trained weights are not released | User accepts dataset license/attribution | Remote bootstrap, exact-row smoke, and provenance pass |
| `alphafold3` | User-owned Modal GPU worker | Private image and Volume; never bundle or redistribute weights | User receives weights directly from Google and accepts current non-commercial terms | Terms digest, weight manifest, inference smoke, mmCIF validation pass |
| `boltz2` | NVIDIA hosted API primary; Modal only as fallback | Preserve the already-smoked vendor route; deploy fallback only if the vendor route is unavailable for the account | NVIDIA access or accepted fallback model terms | Vendor workload passes, or fallback worker passes |
| `chai1` | Modal GPU worker | Isolated pinned image and private weight Volume | License review and user acceptance if required | Hosted complex fixture returns valid mmCIF and confidence |
| `clean` | Modal CPU/GPU worker | Isolated image with remote 7.3 GB model assets and EC reference embeddings | License/asset review | Hosted EC fixture returns normalized, documented score semantics |
| `colabfold` | Modal worker | Cloud-only MSA/search and structure runtime; no local binary | Database/provider terms and resource budget | Hosted FASTA fixture returns valid structure and provenance |
| `deeploc` | Modal worker unless DTU publishes a stable API contract | Install/download only inside Modal; never automate the public HTML form | User acknowledges current DTU software/service terms | Hosted sequence returns all ten localization probabilities plus membrane type |
| `deepfri` | Modal worker | Isolated pinned image, models, and GO metadata in cloud Volume | License review | Sequence/structure fixtures return scored GO terms with model revision |
| `diffdock` | Modal GPU worker | Isolated pinned image and weights with bounded protein/small-molecule inputs | Explicit biosecurity acknowledgement | Hosted fixture returns bounded poses and confidence, not affinity |
| `esmfold` | Biohub ESMFold2 primary; Modal ESMFold v1 optional | Keep the ready vendor route; optional worker is an explicit version choice, never an automatic downgrade | Biohub token for primary; model license for optional route | Requested exact model version passes hosted structure smoke |
| `evo2_score` | Modal only after scientific contract approval | Implement reference/alternate log-likelihood delta, not text generation masquerading as scoring | Scientific owner approves normalization, strand, context, and calibration contract | Golden variants and invariance tests pass |
| `eggnog_lookup` | Modal connector relay | Small hosted HTTP/data adapter, no local database | Upstream API or redistributable database contract | Known ortholog lookup passes and response schema is pinned |
| `openfold3` | NVIDIA hosted API primary; Modal fallback | Keep corrected vendor request; add fallback only with a distributable runtime | NVIDIA endpoint recovery or fallback terms | Valid request returns mmCIF after two independent hosted smokes |
| `noncode_lookup` | Modal connector relay | Small hosted indexed/API adapter, no local mirror | Upstream access and redistribution review | Known record round-trip passes |
| `proteinmpnn` | Modal GPU worker | Isolated pinned image and weight Volume; bounded candidate generation | Explicit biosecurity acknowledgement | Hosted PDB fixture returns valid FASTA candidates and scores |
| `rfdiffusion` | Modal GPU worker | Isolated pinned image and weight Volume; bounded design requests | Explicit biosecurity acknowledgement | Hosted constrained fixture returns parseable PDB candidates |

### Supported capabilities outside that registry

| Capability | Plan decision |
|---|---|
| Biohub ESMC embeddings | Keep the already-smoked vendor API; no Modal duplicate and no local ESM runtime |
| Biohub ESMFold2 | Keep the already-smoked vendor API; no local inference |
| AlphaFold DB | Keep the public hosted lookup; this is retrieval, not inference |
| ESM Atlas and Foldseek Search | Enable and smoke their public APIs; do not mirror databases locally |
| DeepTMHMM and SignalP | Do not restore BioLib. Add only after a stable supported hosted API is found, or after their terms permit a user-owned Modal deployment |
| GigaTIME | Add only after a versioned input/output contract, upstream source, license, and cloud smoke fixture exist |
| Parabricks/DeepVariant | Implement as a remote managed workflow, not as a Godsgate-host process; require licensed container access and cloud reference data |

## Release waves

1. **Foundation:** fail-closed remote-only policy, persistent cloud job state, worker catalog, manifests, and automated deployment.
2. **Low-risk read-only services:** AlphaMissense, eggNOG, NONCODE, DeepLoc, CLEAN, and DeepFRI.
3. **Structure alternatives:** Chai-1 and optional ESMFold/ColabFold; preserve Biohub/NVIDIA primaries.
4. **Design services:** RFdiffusion, ProteinMPNN, and DiffDock behind consent, limits, and audit controls.
5. **Restricted or scientifically unresolved:** AlphaFold 3 after private weights; Evo 2 scoring after contract approval; GigaTIME and Parabricks after specifications exist.

## Verified upstream constraints

- Modal executes application containers in the cloud, supports explicit GPU selection, provides persistent Volumes intended for model assets, and injects credentials through named Secrets: [Modal guide](https://modal.com/docs/guide), [GPU guide](https://modal.com/docs/guide/gpu), [Volumes](https://modal.com/docs/guide/volumes), [Secrets](https://modal.com/docs/guide/secrets).
- AlphaMissense publishes precomputed predictions but not trained inference weights, so Godsgate must implement it as a hosted dataset lookup: [official AlphaMissense repository](https://github.com/google-deepmind/alphamissense).
- AlphaFold 3 weights must be received directly from Google and remain subject to their current terms; they cannot be bundled into Godsgate or a public image: [official AlphaFold 3 repository](https://github.com/google-deepmind/alphafold3) and [weights terms](https://github.com/google-deepmind/alphafold3/blob/main/WEIGHTS_TERMS_OF_USE.md).
- The official RFdiffusion, ProteinMPNN, and DiffDock repositories provide the upstream runtimes/weights that must be pinned and reviewed before cloud deployment: [RFdiffusion](https://github.com/RosettaCommons/RFdiffusion), [ProteinMPNN](https://github.com/dauparas/ProteinMPNN), [DiffDock](https://github.com/gcorso/DiffDock).
- DTU's DeepLoc 2.1 service documents its two model modes, input limits, and output classes, but Godsgate should not treat the HTML submission form as a stable API: [DeepLoc 2.1](https://services.healthtech.dtu.dk/services/DeepLoc-2.1/).

## Task 1: Make remote-only execution impossible to bypass

**Files:**
- Modify: `bioagent/integrations/design_mode.py`
- Modify: `bioagent/integrations/function_prediction.py`
- Modify: `bioagent/integrations/local_complex.py`
- Modify: `bioagent/integrations/protein_features.py`
- Modify: `bioagent/integrations/structure_prediction.py`
- Modify: `bioagent/integrations/alphafold3.py`
- Modify: `bioagent/execution_policy.py`
- Create: `tests/test_remote_model_execution_policy.py`

- [x] **Step 1: Add failing tests for every model-facing client**

  Instantiate each client without a hosted gateway and assert it returns `managed_endpoint_missing`. Monkeypatch `subprocess.run`, the process runner, CUDA detection, and local runner methods to raise `AssertionError`; verify none is called.

- [x] **Step 2: Run the focused tests and verify red**

  Run: `.venv/bin/python -m pytest -q tests/test_remote_model_execution_policy.py`

  Expected: failures identify the legacy local branches that are still selectable.

- [x] **Step 3: Add one enforcement function and remove production local branches**

  `require_hosted_gateway(operation, gateway)` must return the gateway or raise a typed `ModelServiceRequestError`. Retain old local modules only as migration references or test fixtures; production clients must not import or instantiate them.

- [x] **Step 4: Add a repository guard**

  Add a test that inspects model-facing client modules and rejects calls to `run_model_process`, `subprocess`, `torch.cuda`, local weight paths, or names ending in `LocalRunner`.

- [x] **Step 5: Verify (commit intentionally deferred for the existing dirty branch)**

  Run: `.venv/bin/python -m pytest -q tests/test_remote_model_execution_policy.py tests/test_modal_model_routes.py`

  Expected: all tests pass and all model routes fail closed without a hosted endpoint.

  Commit: `git commit -m "refactor: enforce hosted-only model execution"`

## Task 2: Replace the in-memory synchronous gateway with durable hosted jobs

**Files:**
- Modify: `services/model_gateway/contracts.py`
- Modify: `services/model_gateway/modal_app.py`
- Create: `services/model_gateway/jobs.py`
- Create: `services/model_gateway/dispatch.py`
- Create: `services/model_gateway/artifacts.py`
- Create: `services/model_gateway/worker_catalog.py`
- Modify: `bioagent/integrations/modal_gateway.py`
- Modify: `tests/test_model_gateway_contracts.py`
- Create: `tests/test_model_gateway_dispatch.py`
- Create: `tests/test_model_gateway_jobs.py`

- [x] **Step 1: Write failing job-lifecycle tests**

  Cover queued/running/succeeded/failed/expired states, idempotent `request_id`, worker timeouts, result retention, exact operation versions, output size limits, SHA-256 artifact verification, and deletion of expired cloud payloads.

- [x] **Step 2: Add a typed worker definition**

  ```python
  @dataclass(frozen=True)
  class WorkerDefinition:
      operation: str
      contract_version: str
      deployment_name: str
      image_digest: str
      timeout_seconds: int
      max_input_bytes: int
      max_output_bytes: int
      requires_gpu: bool
      license_gate: str | None = None
      safety_gate: str | None = None
  ```

  Every catalog entry must identify a real deployed function; catalog membership alone must not imply readiness.

- [x] **Step 3: Persist only bounded cloud job metadata**

  Store job state and artifact references in a Modal Dict or equivalent provider store. Pass biological payloads directly to the spawned worker and never put them in status metadata or logs. Store result artifacts in a cloud Volume with a seven-day default retention policy.

- [x] **Step 4: Make dispatch asynchronous**

  `POST /v1/jobs` validates and spawns the selected hosted function. Polling endpoints read durable state. Dispatch must never import a model package into the gateway’s CPU image.

- [x] **Step 5: Derive readiness from a deployment manifest and smoke receipt**

  A worker is ready only when its deployed code digest, model/data digest, contract version, license/safety gates, and last successful smoke receipt all match the catalog.

- [x] **Step 6: Verify (commit intentionally deferred for the existing dirty branch)**

  Run: `.venv/bin/python -m pytest -q tests/test_model_gateway_contracts.py tests/test_model_gateway_dispatch.py tests/test_model_gateway_jobs.py tests/test_modal_model_routes.py`

  Expected: all tests pass; restart-safe fake job storage proves polling survives a gateway instance restart.

  Commit: `git commit -m "feat: add durable hosted model jobs"`

## Task 3: Build reproducible isolated worker images and cloud-only asset bootstrap

**Files:**
- Create: `services/model_gateway/workers/__init__.py`
- Create: `services/model_gateway/worker_images.py`
- Create: `services/model_gateway/bootstrap.py`
- Create: `services/model_gateway/manifests.py`
- Create: `services/model_gateway/licenses.py`
- Create: `services/model_gateway/locks/`
- Modify: `pyproject.toml`
- Modify: `Makefile`
- Create: `tests/test_worker_images.py`
- Create: `tests/test_worker_bootstrap.py`
- Modify: `tests/test_hosted_dependency_metadata.py`

- [x] **Step 1: Test isolation and pinning**

  Require one image definition and lock/commit manifest per worker family. Reject unpinned Git branches, mutable `latest` images, asset downloads without expected SHA-256, and any core/client dependency on PyTorch, JAX, CUDA, model SDKs, or model repositories.

- [x] **Step 2: Define per-worker images**

  Keep gateway, lookup, structure, function-prediction, and design dependencies separate. Build and download operations execute in Modal image builders or Modal Functions only.

- [x] **Step 3: Add cloud-only bootstrap commands**

  Implement:

  ```bash
  make bootstrap-model-workers ENV=prod
  make deploy-model-workers ENV=prod
  make smoke-model-workers ENV=prod
  ```

  The local command sends deployment instructions to Modal. It must not stream model weights or datasets through the client, and it must stop before gated assets until the matching user acknowledgement exists.

- [x] **Step 4: Record immutable manifests**

  Each cloud Volume gets a manifest containing source commit, image digest, asset URL, asset SHA-256, license digest, creation time, and operation version. Do not store access tokens in manifests.

- [x] **Step 5: Verify (commit intentionally deferred for the existing dirty branch)**

  Run: `.venv/bin/python -m pytest -q tests/test_worker_images.py tests/test_worker_bootstrap.py tests/test_hosted_dependency_metadata.py`

  Expected: all tests pass and the core lock contains no model runtime packages.

  Commit: `git commit -m "build: add isolated cloud worker images"`

## Task 4: Implement AlphaMissense as a hosted indexed lookup

**Files:**
- Create: `services/model_gateway/workers/alphamissense.py`
- Create: `services/model_gateway/indexes/alphamissense.py`
- Create: `services/model_gateway/locks/alphamissense.lock`
- Modify: `services/model_gateway/worker_catalog.py`
- Create: `tests/test_alphamissense_worker.py`
- Create: `tests/integration/test_alphamissense_worker_live.py`

- [ ] **Step 1: Write lookup contract tests**

  Cover accession plus one-based amino-acid substitution, invalid reference residues, unknown variants, score range `[0, 1]`, allowed class labels, source URL, dataset version, and attribution.

- [ ] **Step 2: Bootstrap the official precomputed table entirely in Modal**

  Download from the official AlphaMissense bucket inside a Modal Function, verify checksum and schema, build a read-only indexed database on a Modal Volume, and record the dataset manifest. Do not run AlphaMissense inference; the official repository does not release trained weights.

- [ ] **Step 3: Implement constant-shape lookup output**

  Return the exact fields already consumed by `AlphaMissenseClient`; never return an unbounded source row or expose the cloud index path.

- [ ] **Step 4: Add a self-derived live smoke fixture**

  During bootstrap, copy one valid source row into the manifest. The smoke queries its accession/variant and asserts exact equality with that source row, avoiding a fabricated biological expectation.

- [ ] **Step 5: Verify and commit**

  Run: `.venv/bin/python -m pytest -q tests/test_alphamissense_worker.py tests/test_integration_alphamissense.py`

  Expected: local tests pass with a tiny fixture and no network/model downloads.

  Commit: `git commit -m "feat: add hosted AlphaMissense index"`

## Task 5: Implement DeepLoc, CLEAN, and DeepFRI read-only workers

**Files:**
- Create: `services/model_gateway/workers/deeploc.py`
- Create: `services/model_gateway/workers/clean.py`
- Create: `services/model_gateway/workers/deepfri.py`
- Create: `services/model_gateway/locks/deeploc.lock`
- Create: `services/model_gateway/locks/clean.lock`
- Create: `services/model_gateway/locks/deepfri.lock`
- Modify: `services/model_gateway/licenses.py`
- Modify: `services/model_gateway/worker_catalog.py`
- Create: `tests/test_function_workers.py`
- Create: `tests/test_deeploc_worker.py`
- Create: `tests/integration/test_readonly_workers_live.py`

- [ ] **Step 1: Freeze output contracts before installing models**

  DeepLoc returns all localization probabilities, membrane association, sorting signals, exact model mode, and truncation metadata. CLEAN returns EC identifiers with native distance/score semantics explicitly named. DeepFRI returns GO terms, scores, ontology, and whether structure or sequence mode was used.

- [ ] **Step 2: Add license and acquisition gates**

  Record the exact upstream license/terms digest for code and weights separately. If assets cannot legally be redistributed, have the user-owned Modal bootstrap acquire them directly after consent. If the rights are unclear, leave only that worker blocked while continuing the others.

- [ ] **Step 3: Build isolated runtimes in Modal**

  Pin source revisions and dependencies, fetch assets into separate Volumes, load models once per warm container, bound input sequence length/batch size, and set per-worker concurrency and timeout limits.

- [ ] **Step 4: Validate semantics, not just JSON shape**

  Assert DeepLoc probabilities are finite and bounded, CLEAN does not relabel a distance as confidence, and DeepFRI terms match GO identifier syntax. Record truncation and model revision in provenance.

- [ ] **Step 5: Verify and commit**

  Run: `.venv/bin/python -m pytest -q tests/test_function_workers.py tests/test_deeploc_worker.py tests/test_modal_model_routes.py`

  Expected: all tests pass using injected fake runtimes; no local test imports a model framework.

  Commit: `git commit -m "feat: add hosted protein annotation workers"`

## Task 6: Implement RFdiffusion, ProteinMPNN, and DiffDock with safety gates

**Files:**
- Create: `services/model_gateway/workers/rfdiffusion.py`
- Create: `services/model_gateway/workers/proteinmpnn.py`
- Create: `services/model_gateway/workers/diffdock.py`
- Create: `services/model_gateway/locks/rfdiffusion.lock`
- Create: `services/model_gateway/locks/proteinmpnn.lock`
- Create: `services/model_gateway/locks/diffdock.lock`
- Modify: `services/model_gateway/licenses.py`
- Modify: `services/model_gateway/worker_catalog.py`
- Modify: `bioagent/integrations/design_mode.py`
- Create: `tests/test_design_workers.py`
- Create: `tests/integration/test_design_workers_live.py`

- [ ] **Step 1: Write failing safety and resource-limit tests**

  Require `biosecurity_ack`, authenticated user identity hash, bounded sequence/structure/ligand sizes, `max_candidates <= 32`, fixed maximum GPU time, no arbitrary command/config interpolation, and rejection of unknown RFdiffusion Hydra options.

- [ ] **Step 2: Implement strict typed adapters**

  Map Godsgate fields onto small allowlists of upstream flags. Use temporary directories inside the hosted container, validate PDB/mmCIF/SDF/SMILES before invocation, and return normalized JSON plus cloud artifact manifests.

- [ ] **Step 3: Make model loading cloud-only**

  Pin official source commits and weight digests. Populate Modal Volumes from a Modal bootstrap Function and load them only in GPU worker containers. Never accept a client-supplied path, checkpoint, repository URL, or shell fragment.

- [ ] **Step 4: Validate scientific output boundaries**

  RFdiffusion returns backbones, ProteinMPNN returns sequences/scores, and DiffDock returns poses/confidence. DiffDock must never label its confidence as binding affinity.

- [ ] **Step 5: Add hosted smoke tests**

  Use small public, non-sensitive fixtures. Confirm candidate caps, parseability, model revision, execution location `hosted`, and artifact hashes. Smoke tests are explicit and cost-bearing; unit tests remain fake-runtime only.

- [ ] **Step 6: Verify and commit**

  Run: `.venv/bin/python -m pytest -q tests/test_design_workers.py tests/test_modal_model_routes.py tests/test_remote_model_execution_policy.py`

  Expected: all tests pass and missing consent fails before dispatch.

  Commit: `git commit -m "feat: deploy safety-gated design workers"`

## Task 7: Implement structure-worker alternatives without replacing healthy primaries

**Files:**
- Create: `services/model_gateway/workers/chai1.py`
- Create: `services/model_gateway/workers/esmfold.py`
- Create: `services/model_gateway/workers/colabfold.py`
- Create: `services/model_gateway/workers/boltz2.py`
- Create: `services/model_gateway/workers/openfold3.py`
- Create: `services/model_gateway/locks/structure-workers.lock`
- Modify: `services/model_gateway/worker_catalog.py`
- Modify: `bioagent/integrations/structure_prediction.py`
- Modify: `bioagent/integrations/local_complex.py`
- Create: `tests/test_structure_workers.py`
- Create: `tests/integration/test_structure_workers_live.py`

- [ ] **Step 1: Test deterministic provider selection**

  Exact user choice wins. Otherwise use the healthy vendor route for Biohub ESMFold2, NVIDIA Boltz-2, or NVIDIA OpenFold3. Use Modal only for an explicitly configured fallback with the same scientific operation; never silently substitute a different model.

- [ ] **Step 2: Build separate structure images**

  Keep conflicting CUDA/JAX/PyTorch stacks isolated. Pin sources/assets, attach private Volumes, enforce chain/residue/MSA limits, and return valid mmCIF plus native confidence fields.

- [ ] **Step 3: Add contract and hosted smokes**

  Validate atom-site records, chain identifiers, finite confidence values, exact model/version provenance, and client output limits. A provider HTTP 500 remains `provider_unavailable`; it must not be reported as schema success.

- [ ] **Step 4: Verify and commit**

  Run: `.venv/bin/python -m pytest -q tests/test_structure_workers.py tests/test_modal_model_routes.py tests/test_remote_model_execution_policy.py`

  Expected: all tests pass and local runners are never selected.

  Commit: `git commit -m "feat: add hosted structure worker alternatives"`

## Task 8: Deploy AlphaFold 3 only inside the user's licensed cloud boundary

**Files:**
- Create: `services/model_gateway/workers/alphafold3.py`
- Create: `services/model_gateway/locks/alphafold3.lock`
- Modify: `services/model_gateway/bootstrap.py`
- Modify: `services/model_gateway/licenses.py`
- Modify: `services/model_gateway/worker_catalog.py`
- Modify: `bioagent/provider_setup.py`
- Create: `tests/test_alphafold3_worker.py`
- Create: `tests/integration/test_alphafold3_worker_live.py`

- [ ] **Step 1: Add hard-gate tests**

  Require current terms digest, `weights_terms_accepted`, `non_commercial_ack`, private Volume manifest, weights received directly by the user from Google, and absence of AF3 weights from images, repository files, client caches, and logs.

- [ ] **Step 2: Add a remote upload/import flow**

  The onboarding UI explains where to request access, then launches an authenticated Modal-side import/upload command. Godsgate records only the resulting manifest digest; it never reads or copies weight bytes.

- [ ] **Step 3: Build the official pinned inference image**

  Follow the upstream GPU/runtime requirements, keep genetic databases in cloud Volumes, bound seeds/samples/input size, and emit ranked mmCIF/confidence artifacts.

- [ ] **Step 4: Verify and commit**

  Run: `.venv/bin/python -m pytest -q tests/test_alphafold3_worker.py tests/test_modal_model_routes.py tests/test_remote_model_execution_policy.py`

  Expected: all unit tests pass; without private weights, only AF3 remains truthfully blocked.

  Commit: `git commit -m "feat: add licensed hosted AlphaFold 3 worker"`

## Task 9: Implement lookup relays and unresolved scientific contracts

**Files:**
- Create: `services/model_gateway/workers/eggnog_lookup.py`
- Create: `services/model_gateway/workers/noncode_lookup.py`
- Create: `services/model_gateway/workers/evo2_score.py`
- Modify: `services/model_gateway/worker_catalog.py`
- Modify: `bioagent/databases/orthology/eggnog.py`
- Modify: `bioagent/databases/ncrna/noncode.py`
- Create: `tests/test_lookup_workers.py`
- Create: `tests/test_evo2_scoring_contract.py`

- [ ] **Step 1: Add eggNOG and NONCODE adapter tests**

  Pin upstream response versions, validate identifiers, bound responses, cache only public lookup results in cloud storage, and expose attribution/provenance.

- [ ] **Step 2: Implement relays with fail-closed upstream handling**

  Use documented APIs where available; otherwise use a legally redistributable cloud index. Do not scrape HTML or download a local mirror.

- [ ] **Step 3: Specify Evo 2 scoring before deployment**

  Write an approved contract for reference/alternate window construction, strand handling, ambiguous bases, context length, log-likelihood aggregation, delta sign, normalization, and calibration limitations. Generation output cannot satisfy this contract.

- [ ] **Step 4: Implement only after golden-contract approval**

  The worker stays `ready=false` until fixture scores, reverse-complement invariance where applicable, boundary behavior, and exact model revision all pass.

- [ ] **Step 5: Verify and commit**

  Run: `.venv/bin/python -m pytest -q tests/test_lookup_workers.py tests/test_evo2_scoring_contract.py`

  Expected: lookup tests pass; Evo 2 is either fully contract-approved and passing or explicitly blocked without weakening any gate.

  Commit: `git commit -m "feat: add hosted lookup relays and versioned scoring contract"`

## Task 10: Connect deployment to localhost onboarding and Hermes repair

**Files:**
- Modify: `bioagent/provider_setup.py`
- Modify: `bioagent/modal_setup.py`
- Modify: `bioagent/onboarding.py`
- Modify: `bioagent/agent/hermes_bridge.py`
- Modify: `bioagent/tools/registry.py`
- Modify: `frontend/app.js`
- Modify: `frontend/index.html`
- Modify: `tests/test_provider_setup.py`
- Modify: `tests/test_modal_setup.py`
- Modify: `tests/test_frontend_support.py`
- Modify: `tests/test_ai_model_tools.py`

- [ ] **Step 1: Add a selectable capability-to-worker map**

  When a user selects capabilities, show the exact providers/workers, estimated cloud resource class, data disclosure destination, license/safety gates, and whether setup is automatic or requires a human-granted asset.

- [ ] **Step 2: Automate all safe deployment actions**

  After consent, install deployment dependencies, authenticate Modal interactively, create the environment/Volumes/Secrets, bootstrap permitted assets remotely, deploy selected workers, run smokes, write runtime proxy credentials to the protected dotenv file, and refresh readiness.

- [ ] **Step 3: Keep unavoidable inputs local and masked**

  API keys and acknowledgements use the nonce-protected localhost UI. AlphaFold 3 weight access remains a direct Google-to-user and user-to-private-Modal flow. Neither Hermes nor the API response may accept, echo, or log a secret.

- [ ] **Step 4: Give Hermes bounded repair actions**

  Hermes may inspect secret-free manifests, rebuild a selected image, redeploy a selected worker, rerun its smoke, rotate a runtime proxy token, and explain a license/asset blocker. It may not accept arbitrary shell commands, bypass consent, alter safety limits, or mark readiness manually.

- [ ] **Step 5: Verify and commit**

  Run: `.venv/bin/python -m pytest -q tests/test_provider_setup.py tests/test_modal_setup.py tests/test_frontend_support.py tests/test_ai_model_tools.py`

  Expected: setup resumes after each user input and never claims an un-smoked worker is ready.

  Commit: `git commit -m "feat: automate hosted worker onboarding"`

## Task 11: Add deployment canaries, cost controls, and truthful documentation

**Files:**
- Create: `services/model_gateway/canary.py`
- Modify: `bioagent/cli.py`
- Modify: `docs/model-gateway-operations.md`
- Modify: `docs/hosted-provider-runbook.md`
- Modify: `docs/tool-availability-audit.md`
- Modify: `README.md`
- Create: `tests/test_model_gateway_canary.py`
- Modify: `tests/test_hosted_doctor.py`

- [ ] **Step 1: Add per-worker operational controls**

  Set GPU type/fallbacks, maximum container count, concurrency, idle timeout, job timeout, input/output ceilings, daily smoke budget, and artifact retention. Default expensive workers to scale-to-zero.

- [ ] **Step 2: Add canary and doctor output**

  `doctor --hosted --json` reports configured, reachable, authenticated, deployed digest, license/safety gate, last smoke, model/data version, and estimated resource class separately. It never exposes credentials or biological inputs.

- [ ] **Step 3: Update the exhaustive availability ledger from live evidence**

  Mark a row ready only after its hosted workload and exact schema pass. Preserve blocked rows and exact reasons for AF3, Evo 2, DeepTMHMM, SignalP, GigaTIME, or Parabricks if their prerequisites remain unresolved.

- [ ] **Step 4: Run full verification**

  Run: `.venv/bin/python -m pytest -q`

  Run: `.venv/bin/python -m ruff check bioagent services tests`

  Run: `.venv/bin/python -m mypy`

  Run: `git diff --check`

  Expected: all commands exit zero.

- [ ] **Step 5: Run explicit cloud canaries**

  Run: `.venv/bin/python -m bioagent.cli gateway smoke --environment prod --all --json`

  Expected: each deployed operation reports its exact version/digest and `ready=true`; gated or intentionally deferred operations remain `ready=false` with a typed blocker.

  Commit: `git commit -m "docs: publish hosted worker readiness evidence"`

## Completion criteria

- Every model-facing tool either has a successful hosted workload receipt or a precise external blocker; none has a local execution path.
- Selecting a capability in onboarding completes all automatable account, deployment, asset, smoke, and runtime configuration steps.
- Downloading Godsgate installs only the lightweight client and deployment tooling. Worker dependencies are declared and reproducibly built in remote images, not installed into the client environment.
- Gateway readiness is operation-specific and cryptographically tied to deployed code, assets, contracts, and smoke evidence.
- Vendor outages, missing licenses, missing weights, failed smokes, and unsupported scientific contracts remain visible and fail closed.

## Self-review

- **Scope coverage:** All 16 registered gateway operations plus the ready vendor routes and outstanding DeepTMHMM, SignalP, GigaTIME, and Parabricks targets have an explicit disposition.
- **Remote-only coverage:** The plan tests routing, dependencies, asset transfer, runtime imports, and failure behavior so “no local model” is enforceable rather than documentary.
- **Placeholder scan:** No TODO, TBD, or unspecified worker is used as a completion condition.
- **Type consistency:** Operation names match `OPERATION_VERSIONS`; readiness is derived from the same version/digest manifest used by dispatch and canaries.
- **Honesty gate:** Unlicensed, un-smoked, scientifically ambiguous, or provider-broken operations remain blocked without substitution.
