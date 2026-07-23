# Hosted Tools Full Connectivity Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make every Godsgate model and scientific-tool feature execute through a live, authenticated hosted API, with no local model inference or local scientific CLI fallback.

**Architecture:** Godsgate remains a local orchestration, validation, caching, and artifact client. A remote-only policy sends public/vendor operations to Biohub, BioLib, NVIDIA, NCBI, EBI, and Galaxy; operations without a stable public API run behind one authenticated Godsgate model gateway deployed on Modal. Readiness is derived from live provider probes and smoke evidence, never merely from a configured key or installed binary.

**Tech Stack:** Python 3.11, typed dataclasses, `urllib`/BioBlend/provider SDKs, Galaxy API, Biohub ESM SDK, BioLib SDK, NVIDIA NIM HTTP APIs, Modal web functions, pytest, TOML, dotenv.

---

## Non-negotiable runtime contract

1. No model weights, model process, GPU inference, scientific CLI, or scientific workflow executes on the Godsgate host.
2. Local work is limited to request validation, routing, polling, redacted logs, deterministic parsing, caching, and result/artifact storage.
3. There is no automatic fallback from a remote provider to a local backend. A remote outage produces a typed blocker.
4. A capability is `ready=true` only after reachability and authentication are live-verified. Workload smoke tests are recorded separately because some cost money or disclose biological inputs.
5. Inputs sent to a provider are recorded by provider, data class, and consent policy; secrets are never written to TOML, logs, run artifacts, or Git.
6. Design and dual-use model routes remain explicit, policy-gated, and hypothesis-only even after their remote endpoint is healthy.

```text
Godsgate tool call
  -> RemoteExecutionPolicy (deny local)
  -> ProviderRegistry (operation -> provider + versioned contract)
       -> Vendor API: Biohub | BioLib | NVIDIA hosted | public data API
       -> Galaxy API: deterministic bioinformatics tools/workflows
       -> Modal API: models/NIMs with no stable vendor-hosted endpoint
  -> schema validation -> provenance -> local cache/artifact
```

The existing local implementations may remain as test fixtures or migration references, but production routing must be unable to select them.

## Exhaustive target-routing ledger

The audit baseline is [`docs/tool-availability-audit.md`](../../tool-availability-audit.md). All 46 registered tool calls remain covered, including the hosted setup-status call. The calls already classified as ready/conditional retain their public API or deterministic orchestration behavior; the following table gives a concrete route for every currently unavailable registered call.

| Currently unavailable registered tool call | Target hosted route | Completion evidence |
|---|---|---|
| `run_phylogeny` | Galaxy IQ-TREE tool | Minimal four-sequence tree completes and Newick validates |
| `build_profile_hmm` | Galaxy HMMER `hmmbuild` + `hmmsearch` | Profile and hit table download and validate |
| `reconcile_gene_tree` | Galaxy GeneRax tool or imported trusted workflow | Reconciled tree and event summary download |
| `predict_variant_effect` | AlphaMissense indexed API on Modal | Known benign/pathogenic fixture scores match source data |
| `predict_membrane_topology` | BioLib DeepTMHMM | Licensed smoke sequence returns topology segments |
| `predict_signal_peptide` | BioLib SignalP 6 | Licensed smoke sequence returns parsed prediction |
| `predict_subcellular_localization` | DeepLoc worker on Modal | Smoke sequence returns normalized compartments |
| `predict_enzyme_function` | CLEAN and DeepFRI workers on Modal | Both return calibrated, backend-specific EC evidence |
| `predict_complex_affinity` | NVIDIA hosted Boltz-2 when offered; otherwise Boltz-2 NIM on Modal | Structure and affinity response validates |
| `predict_structure_nim` | NVIDIA hosted OpenFold3 when offered; otherwise OpenFold3 NIM on Modal | mmCIF and confidence validate |
| `score_genomic_variant` | Evo 2 NIM forward/log-likelihood contract on Modal | Reference/alternate delta definition and fixture are approved |
| `predict_protein_structure` | Biohub ESMFold2 primary; remote ESMFold/ColabFold alternatives | Hosted fold returns valid coordinates |
| `embed_protein_sequence` | Biohub ESMC | Embedding dimensions and model revision validate |
| `fetch_metagenomic_structure` | ESM Atlas API | Known MGYP identifier returns valid coordinates |
| `predict_complex_local` | Backward-compatible tool name routed to remote Boltz-2 or Chai-1 worker | Provenance says `remote`; local process runner is never called |
| `design_protein_backbone` | NVIDIA RFdiffusion NIM deployed on Modal | Safety-approved smoke request returns valid PDB |
| `design_protein_sequence` | NVIDIA ProteinMPNN NIM deployed on Modal | Safety-approved backbone returns FASTA candidates |
| `dock_ligand` | NVIDIA DiffDock NIM deployed on Modal | Pose SDF/PDB and confidence validate |
| `predict_complex_alphafold3` | User-licensed AlphaFold 3 worker on Modal | Terms-gated smoke prediction returns ranked mmCIF |

These backend rows are also in scope even though they are alternatives or currently marked track-only: ESMFold v1, ColabFold, Boltz-2, Chai-1, CLEAN, DeepFRI, RFdiffusion, ProteinMPNN, DiffDock, AlphaFold 3, GigaTIME, Parabricks/DeepVariant, and Evo 2 beyond lookup. Each receives a remote endpoint contract; none receives a local production route.

The non-model execution gaps are also in scope:

| Gap | Hosted route |
|---|---|
| BLAST, DIAMOND, MAFFT, Clustal Omega, Pfam/HMMER, IQ-TREE, GeneRax, Foldseek | Galaxy tool execution; NCBI remote BLAST and Foldseek Search remain provider fallbacks only when their documented APIs are healthy |
| The 16 non-runnable Galaxy candidates from the audit | Exact live discovery, trusted registry promotion, planner contract, then one smoke invocation each |
| eggNOG and NONCODE connector failures | Provider API through the Modal connector relay; no HTML scraping fallback |
| Hermes bridge persistence | Supervised local bridge process calling hosted OpenAI only; health and model-provider provenance included in doctor output |
| Dataset staging/submit/download calls | Stay conditional on valid user inputs/job state, but live authenticated paths must pass fixture and opt-in smoke tests |

## Credential and account acquisition

Do not paste keys into chat. Create the file once, edit it locally, and keep it outside the repository:

```bash
install -d -m 700 "$HOME/.config/godsgate"
install -m 600 /dev/null "$HOME/.config/godsgate/hosted-services.env"
${EDITOR:-vi} "$HOME/.config/godsgate/hosted-services.env"
```

The final allowlisted file has these variable names; enter values after the equals sign only:

```dotenv
GODSGATE_BIOHUB_API_TOKEN=
GODSGATE_BIOLIB_TOKEN=
GODSGATE_NGC_API_KEY=
GODSGATE_GALAXY_BASE_API_KEY=
GODSGATE_MODAL_PROXY_TOKEN_ID=
GODSGATE_MODAL_PROXY_TOKEN_SECRET=
GODSGATE_MODAL_GATEWAY_URL=
GODSGATE_NCBI_API_KEY=
GODSGATE_OPENALEX_API_KEY=
GODSGATE_HERMES_BRIDGE_TOKEN=
```

| Provider | Current audit state | User action |
|---|---|---|
| Galaxy | Already reachable and authenticated | Keep the existing key. To rotate it: sign in to `usegalaxy.org`, open **User → Preferences → Manage API key**, create/copy the key, and set `GODSGATE_GALAXY_BASE_API_KEY`. Galaxy documents this flow in its [API guide](https://galaxyproject.org/develop/api/). |
| Hosted OpenAI via Hermes | Already live in the audit | Keep the existing provider credential. Only the bridge-to-Godsgate token belongs in this dotenv file. |
| Biohub | Missing | Create a Biohub account, open the developer console, create an API token, and set `GODSGATE_BIOHUB_API_TOKEN`. The official [ESM repository](https://github.com/evolutionaryscale/esm) documents `biohub.ai`, ESMC, and ESMFold2. |
| BioLib | Missing/license-gated | Create a BioLib account and API token, set `GODSGATE_BIOLIB_TOKEN`, then open and accept the applicable DeepTMHMM and SignalP terms in the BioLib UI. The official [Python guide](https://biolib.com/docs/using-applications/python/) documents token auth and remote jobs. |
| NVIDIA | Missing/disabled | Sign in to NGC, create a personal key with **NVIDIA Public API Endpoints** and NGC Catalog permissions, and set `GODSGATE_NGC_API_KEY`. NVIDIA's [NGC key guide](https://docs.nvidia.com/ngc/latest/ngc-catalog-user-guide.html#ngc-api-keys) notes that public inference endpoints require that permission. Accept each NIM/model license before deployment. |
| Modal managed gateway | Missing | Create and verify a Modal workspace, install the Modal CLI extra, run `modal token new`, create a restricted `prod` environment, then run `modal workspace proxy-tokens create`. Put only the proxy token pair and deployed gateway URL in the Godsgate dotenv file. Modal documents [account setup](https://modal.com/docs/guide/modal-user-account-setup), [deployment](https://modal.com/docs/guide/managing-deployments), and [proxy tokens](https://modal.com/docs/guide/webhook-proxy-auth). |
| AlphaFold 3 | Terms/weights missing | Request weights directly from Google through the form linked by the official [AlphaFold 3 repository](https://github.com/google-deepmind/alphafold3), accept the weight terms, and place the received weights in a private Modal Volume. Do not copy them to the Godsgate host. |
| NCBI | Optional but recommended for sustained throughput | In My NCBI, open **Account Settings**, create the single API key, and set `GODSGATE_NCBI_API_KEY`. The [E-utilities guide](https://www.ncbi.nlm.nih.gov/books/NBK25497/) documents the higher authenticated rate. |

NVIDIA's public catalog currently distinguishes trial/free endpoints from downloadable NIMs. A key does not guarantee that every biology NIM is hosted. Godsgate must use a live NVIDIA endpoint when one exists and the Modal NIM deployment otherwise. The deprecated Parabricks DeepVariant hosted endpoint must not be treated as usable; deploy the supported Parabricks workflow remotely instead.

## Task 1: Enforce remote-only execution in configuration

**Files:**
- Modify: `bioagent/config.py`
- Modify: `configs/system.example.toml`
- Modify: `.env.example`
- Modify: `tests/test_config.py`
- Create: `tests/test_remote_execution_policy.py`

- [ ] **Step 1: Write failing policy tests**

Add round-trip tests proving the production defaults deny local models and local scientific tools, and that an explicit local backend cannot be selected:

```python
def test_default_execution_policy_is_remote_only():
    settings = Settings()
    assert settings.execution_policy.model_execution == "remote_only"
    assert settings.execution_policy.scientific_tool_execution == "remote_only"

def test_remote_only_policy_rejects_local_provider():
    with pytest.raises(RemoteExecutionRequiredError, match="local provider"):
        require_remote_provider("local", operation="predict_complex")
```

- [ ] **Step 2: Run the focused tests and verify red**

Run: `python -m pytest tests/test_config.py tests/test_remote_execution_policy.py -q`

Expected: failures because `ExecutionPolicySettings` and `require_remote_provider` do not exist.

- [ ] **Step 3: Implement the policy**

Create a frozen policy model in `bioagent/config.py` and a small enforcement module:

```python
@dataclass
class ExecutionPolicySettings:
    model_execution: str = "remote_only"
    scientific_tool_execution: str = "remote_only"
    allow_public_lookup_without_auth: bool = True
```

```python
def require_remote_provider(provider: str, *, operation: str) -> None:
    if provider.strip().lower() in {"local", "process", "binary"}:
        raise RemoteExecutionRequiredError(
            f"{operation} selected a local provider while remote_only is active."
        )
```

Remove `local_bulk_rnaseq_fallback=true` from the example configuration and make routing fail closed when Galaxy is unavailable.

- [ ] **Step 4: Verify and commit**

Run: `python -m pytest tests/test_config.py tests/test_remote_execution_policy.py tests/test_research_execution.py -q`

Expected: all selected tests pass and no tested branch selects `local_pipeline` under the default policy.

Commit: `git commit -m "feat: enforce remote-only execution policy"`

## Task 2: Add typed hosted-provider settings and secret loading

**Files:**
- Modify: `bioagent/config.py`
- Modify: `bioagent/cli.py`
- Modify: `.env.example`
- Modify: `configs/system.example.toml`
- Modify: `tests/test_config.py`
- Modify: `tests/test_ai_model_tools.py`

- [ ] **Step 1: Add failing settings and redaction tests**

Cover per-operation base URLs, Modal proxy headers, environment precedence, blank values, file permissions, and serialization that never emits credentials.

- [ ] **Step 2: Introduce provider settings**

Use one generic shape with operation-specific sections instead of overloading `BioNeMoSettings.base_url`:

```python
@dataclass
class HostedEndpointSettings:
    enabled: bool = False
    base_url: str = ""
    auth_scheme: str = "bearer"
    credential_env: str = ""
    timeout_seconds: int = 900
    health_path: str = "/v1/health/ready"

@dataclass
class ModalGatewaySettings:
    enabled: bool = False
    base_url: str = ""
    proxy_token_id: str = ""
    proxy_token_secret: str = ""
    timeout_seconds: int = 7200
```

Allowlist the three Modal variables and keep deployment credentials (`MODAL_TOKEN_ID`, `MODAL_TOKEN_SECRET`) out of the runtime dotenv parser.

- [ ] **Step 3: Verify and commit**

Run: `python -m pytest tests/test_config.py tests/test_ai_model_tools.py -q`

Expected: settings round-trip, environment overrides win, and captured output contains no token value.

Commit: `git commit -m "feat: configure hosted provider endpoints"`

## Task 3: Build the shared authenticated remote transport

**Files:**
- Create: `bioagent/integrations/hosted_endpoint.py`
- Modify: `bioagent/integrations/model_transport.py`
- Modify: `bioagent/integrations/model_service.py`
- Create: `tests/test_hosted_endpoint.py`
- Modify: `tests/test_model_transport.py`

- [ ] **Step 1: Write failing contract tests**

Test bearer and Modal proxy authentication, request IDs, bounded retries, `Retry-After`, asynchronous submit/poll/download, content hashes, response-size ceilings, schema failures, timeouts, and total secret redaction.

- [ ] **Step 2: Implement one narrow client**

```python
@dataclass(frozen=True)
class RemoteOperation:
    name: str
    submit_path: str
    status_path: str | None
    result_path: str | None
    request_schema: str
    response_schema: str
    idempotent: bool = True

class HostedEndpointClient:
    def probe(self) -> CapabilityReadiness: ...
    def execute(self, operation: RemoteOperation, payload: dict) -> dict: ...
```

Only retry connection errors, HTTP 408/429/5xx, and idempotent submits. Never retry 400/401/403 or schema-invalid responses. Cap downloaded artifacts before parsing.

- [ ] **Step 3: Verify and commit**

Run: `python -m pytest tests/test_hosted_endpoint.py tests/test_model_transport.py tests/test_model_service.py -q`

Expected: all tests pass, including assertions that error text and provenance are credential-free.

Commit: `git commit -m "feat: add authenticated hosted endpoint transport"`

## Task 4: Make readiness truthful and live-verifiable

**Files:**
- Modify: `bioagent/integrations/model_service.py`
- Modify: `bioagent/research/execution.py`
- Modify: `bioagent/onboarding.py`
- Modify: `bioagent/cli.py`
- Modify: `tests/test_capability_matrix.py`
- Modify: `tests/test_ai_model_tools.py`
- Create: `tests/test_hosted_doctor.py`

- [ ] **Step 1: Add failing readiness tests**

Require distinct fields for configured, reachable, authenticated, contract-verified, and workload-smoke-verified. A configured key with a failed probe must be `ready=false`.

- [ ] **Step 2: Replace `ready_local` as the remote readiness signal**

```python
@dataclass(frozen=True)
class CapabilityReadiness:
    state: ModelLifecycleState
    configured: bool
    reachable: bool
    authenticated: bool
    contract_verified: bool
    workload_verified: bool
    blocker: str | None = None
    provider: str = ""
    backend: str = ""

    @property
    def ready(self) -> bool:
        return self.reachable and self.authenticated and self.contract_verified
```

Preserve compatibility when reading old artifacts but emit only the new fields. Add `doctor --hosted --json` for free health/metadata probes and `hosted-smoke --provider all --max-cost-usd 25` for explicit workload submission.

- [ ] **Step 3: Verify and commit**

Run: `python -m pytest tests/test_capability_matrix.py tests/test_ai_model_tools.py tests/test_hosted_doctor.py -q`

Expected: a missing/rejected key yields the correct typed blocker and no provider is ready from configuration alone.

Commit: `git commit -m "feat: require live hosted readiness evidence"`

## Task 5: Activate Biohub ESMC and ESMFold2

**Files:**
- Modify: `bioagent/integrations/biohub.py`
- Modify: `bioagent/integrations/esm_embeddings.py`
- Modify: `bioagent/integrations/structure_prediction.py`
- Modify: `requirements-hosted-models.txt`
- Modify: `tests/test_model_service.py`
- Modify: `tests/test_ai_model_tools.py`
- Create: `tests/live/test_biohub_live.py`

- [ ] **Step 1: Pin the official SDK revision and snapshot contracts**

Record the Biohub model IDs `esmc-600m-2024-12` and `esmfold2-fast-2026-05`, request fields, response shapes, SDK revision, rate behavior, and license in `docs/external-tool-sources.md`.

- [ ] **Step 2: Add fixture-first tests**

Test embedding shape/model provenance, structure validation, auth rejection, rate limiting, provider schema change, and cache identity including provider model revision.

- [ ] **Step 3: Wire both operations through `BiohubFacade`**

Delete any selection path that imports local weights for these tool calls. Keep `predict_protein_structure` on ESMFold2 and `embed_protein_sequence` on ESMC.

- [ ] **Step 4: Run opt-in smoke and commit**

Run: `GODSGATE_LIVE_MODELS=1 python -m pytest tests/live/test_biohub_live.py -q`

Expected: one short public smoke sequence embeds and folds; both results record `provider=biohub` and the exact model ID.

Commit: `git commit -m "feat: activate hosted Biohub models"`

## Task 6: Activate BioLib protein features

**Files:**
- Modify: `bioagent/integrations/biolib_worker.py`
- Modify: `bioagent/integrations/protein_features.py`
- Modify: `bioagent/config.py`
- Modify: `tests/test_ai_model_tools.py`
- Create: `tests/test_biolib_worker.py`
- Create: `tests/live/test_biolib_live.py`

- [ ] **Step 1: Discover live app IDs after license acceptance**

Use authenticated BioLib metadata/listing calls to resolve DeepTMHMM, SignalP 6, and DeepLoc instead of assuming the current `DTU/DeepLoc-2.1` identifier. Pin the resolved owner/app/version in the provider source snapshot.

- [ ] **Step 2: Add isolated worker tests**

Test token propagation through `BIOLIB_TOKEN`, per-tool arguments, job polling, stdout/stderr redaction, result download, license errors, and normalized typed outputs.

- [ ] **Step 3: Implement and smoke all three tools**

Run: `GODSGATE_LIVE_MODELS=1 python -m pytest tests/live/test_biolib_live.py -q`

Expected: three remote jobs complete using a non-sensitive fixture sequence.

- [ ] **Step 4: Commit**

Commit: `git commit -m "feat: activate hosted BioLib protein features"`

## Task 7: Split NVIDIA hosted and managed NIM contracts

**Files:**
- Modify: `bioagent/integrations/bionemo_nim.py`
- Modify: `bioagent/config.py`
- Modify: `tests/test_bionemo_nim.py`
- Create: `tests/live/test_nvidia_nim_live.py`
- Modify: `docs/external-tool-sources.md`

- [ ] **Step 1: Add one settings object per NIM**

Boltz-2, OpenFold3, Evo 2, RFdiffusion, ProteinMPNN, and DiffDock must each carry an independent base URL, operation path, auth mode, model version, and hosted-vs-managed deployment kind.

- [ ] **Step 2: Verify the public catalog before each smoke run**

Probe the exact operation, not `https://health.api.nvidia.com`. If the catalog offers a hosted endpoint, call it with the NGC key. If it is marked downloadable only, report `managed_endpoint_missing` until its Modal NIM is deployed.

- [ ] **Step 3: Complete Evo 2 scoring semantics**

Define the score as a versioned log-likelihood delta between reference and alternate sequence windows, including orientation, window length, aggregation, normalization, and interpretation. Add a golden fixture before removing `UNSUPPORTED_MODEL_VERSION`.

- [ ] **Step 4: Verify and commit**

Run: `python -m pytest tests/test_bionemo_nim.py tests/test_ai_model_tools.py -q`

Expected: every NIM independently reports hosted-ready, managed-endpoint-missing, auth failure, or schema failure.

Commit: `git commit -m "feat: split hosted and managed NIM operations"`

## Task 8: Deploy the authenticated Modal model gateway foundation

**Files:**
- Create: `services/model_gateway/__init__.py`
- Create: `services/model_gateway/modal_app.py`
- Create: `services/model_gateway/contracts.py`
- Create: `services/model_gateway/security.py`
- Create: `tests/test_model_gateway_contracts.py`
- Modify: `pyproject.toml`
- Create: `docs/model-gateway-operations.md`

- [ ] **Step 1: Test the provider-neutral gateway contract**

Require `/v1/health/ready`, `/v1/metadata`, asynchronous submit/status/result routes, request IDs, bounded uploads, SHA-256 artifact manifests, provider/model revision, license tag, and no raw biological input in logs.

- [ ] **Step 2: Implement an authenticated Modal web function**

```python
app = modal.App("godsgate-model-gateway")

@app.function(cpu=1, timeout=60)
@modal.asgi_app(requires_proxy_auth=True)
def api():
    return build_fastapi_app()
```

GPU workers are separate Modal functions and are invoked remotely from the API. No model package is added to the Godsgate application environment.

- [ ] **Step 3: Deploy to a restricted environment**

Run: `modal deploy -m services.model_gateway.modal_app --env prod --strategy rolling`

Expected: Modal reports a persistent HTTPS URL; an unauthenticated health request returns 401 and a proxy-authenticated request returns metadata.

- [ ] **Step 4: Verify and commit**

Run: `python -m pytest tests/test_model_gateway_contracts.py -q`

Commit: `git commit -m "feat: add remote model gateway foundation"`

## Task 9: Move prediction, lookup, and function backends to Modal workers

**Files:**
- Create: `services/model_gateway/workers/structure.py`
- Create: `services/model_gateway/workers/function.py`
- Create: `services/model_gateway/workers/alphamissense.py`
- Create: `bioagent/integrations/modal_gateway.py`
- Modify: `bioagent/integrations/local_complex.py`
- Modify: `bioagent/integrations/alphafold3.py`
- Modify: `bioagent/integrations/function_prediction.py`
- Modify: `bioagent/integrations/alphamissense.py`
- Create: `tests/test_modal_model_routes.py`

- [ ] **Step 1: Add contract fixtures for every backend**

Cover ESMFold v1, ColabFold, Boltz-2, Chai-1, AlphaFold 3, CLEAN, DeepFRI, and AlphaMissense. Each fixture includes model/data revision, license identifier, input hash, normalized output, confidence semantics, and remote execution provenance.

- [ ] **Step 2: Implement isolated GPU/CPU worker images**

Use one immutable Modal image and Volume set per backend. AlphaFold 3 weights and databases remain in private Modal storage; the AlphaMissense TSV/index is built and queried there; CLEAN and DeepFRI score semantics remain distinct.

- [ ] **Step 3: Replace local client invocation**

Keep public method names for compatibility, but make `LocalComplexClient`, `AlphaFold3Client`, and function/variant clients delegate to `ModalGatewayClient`. Add a test that patches `ProcessRunner.run` to raise and proves every route still succeeds from its remote fixture.

- [ ] **Step 4: Run remote smoke tests and commit**

Run: `GODSGATE_LIVE_MODELS=1 python -m pytest tests/live/test_modal_prediction_routes.py -q`

Expected: all eight backend routes return schema-valid results without a local executable or model asset.

Commit: `git commit -m "feat: run prediction models on managed endpoints"`

## Task 10: Move design, docking, pathology, and genomics backends to remote workers

**Files:**
- Create: `services/model_gateway/workers/design.py`
- Create: `services/model_gateway/workers/pathology.py`
- Create: `services/model_gateway/workers/genomics.py`
- Modify: `bioagent/integrations/design_mode.py`
- Create: `bioagent/integrations/gigatime.py`
- Create: `bioagent/integrations/parabricks.py`
- Modify: `bioagent/research/model_evidence.py`
- Modify: `bioagent/research/execution.py`
- Create: `tests/test_remote_design_routes.py`

- [ ] **Step 1: Preserve explicit safety gates**

Tests must prove RFdiffusion, ProteinMPNN, DiffDock, and Evo 2 generative routes reject implicit routing, require the existing biosecurity acknowledgement, cap batch/candidate sizes, and remain hypothesis-only.

- [ ] **Step 2: Implement NIM-backed design operations**

Deploy RFdiffusion, ProteinMPNN, and DiffDock NIM containers as independent Modal workers. Normalize PDB/mmCIF/FASTA/SDF outputs and attach model card/license revisions.

- [ ] **Step 3: Turn track-only features into real remote contracts**

Implement GigaTIME as a pathology image job contract with bounded image formats and Parabricks/DeepVariant as a remote batch contract accepting cloud-object references rather than uploading whole genomes through Godsgate. Reject the deprecated NVIDIA hosted DeepVariant endpoint.

- [ ] **Step 4: Verify and commit**

Run: `python -m pytest tests/test_remote_design_routes.py tests/test_model_evidence.py tests/test_research_execution.py -q`

Expected: safety denials are deterministic; approved fixture jobs carry remote provider provenance and never promote predicted evidence to observed evidence.

Commit: `git commit -m "feat: activate remote design and genomics routes"`

## Task 11: Route every scientific CLI through Galaxy

**Files:**
- Create: `bioagent/integrations/galaxy_tool_executor.py`
- Modify: `bioagent/integrations/blast.py`
- Modify: `bioagent/integrations/diamond.py`
- Modify: `bioagent/integrations/alignment.py`
- Modify: `bioagent/integrations/hmmer_profile.py`
- Modify: `bioagent/integrations/iqtree.py`
- Modify: `bioagent/integrations/generax.py`
- Modify: `bioagent/integrations/foldseek.py`
- Modify: `bioagent/research/execution.py`
- Create: `tests/test_remote_scientific_tools.py`

- [ ] **Step 1: Define a generic Galaxy tool contract**

```python
@dataclass(frozen=True)
class GalaxyToolContract:
    capability: str
    tool_id: str
    version: str
    input_map: dict[str, str]
    output_map: dict[str, str]
    validators: tuple[str, ...]
```

- [ ] **Step 2: Add tests that forbid subprocess use**

For BLAST/DIAMOND, MAFFT/Clustal, HMMER, IQ-TREE, GeneRax, and Foldseek, patch all process entry points to fail and prove submit/poll/download succeeds through a fake Galaxy API.

- [ ] **Step 3: Implement remote routing**

Use Galaxy by default. Retain NCBI remote BLAST and Foldseek Search only as explicit remote-provider alternatives. Remove readiness based on `shutil.which` or local database paths when remote-only policy is active.

- [ ] **Step 4: Verify and commit**

Run: `python -m pytest tests/test_remote_scientific_tools.py tests/test_research_execution.py tests/test_structure_capability_gate.py -q`

Commit: `git commit -m "feat: execute scientific tools through Galaxy"`

## Task 12: Promote all Galaxy candidates with real contracts

**Files:**
- Modify: `configs/galaxy_tools.toml`
- Modify: `configs/galaxy_workflows.toml`
- Modify: `configs/galaxy_trusted_sources.toml`
- Modify: `bioagent/galaxy_capabilities/planner.py`
- Modify: `bioagent/pipeline/galaxy_contracts.py`
- Modify: `tests/test_galaxy_tool_registry.py`
- Modify: `tests/test_galaxy_capability_execution.py`
- Create: `tests/live/test_galaxy_candidate_smokes.py`

- [ ] **Step 1: Live-discover exact IDs and versions**

Resolve and snapshot edgeR, limma-voom, both BUSCO candidates, featureCounts, Falco, MultiQC, Bakta, Prokka, Kraken2, Bracken, Scanpy Normalize, IWC RNA-seq DE, IWC Scanpy clustering, IWC BRAKER3, and IWC nuclei segmentation. Do not promote fuzzy/name-only matches.

- [ ] **Step 2: Add planner and I/O contracts**

For each candidate, define typed input roles, Galaxy parameter mapping, output roles, validators, server, exact version, license, trusted source, and promotion evidence. Keep DESeq2's existing contract intact.

- [ ] **Step 3: Smoke one minimal job per candidate**

Run: `GODSGATE_LIVE_GALAXY=1 python -m pytest tests/live/test_galaxy_candidate_smokes.py -q`

Expected: 17/17 audited Galaxy candidates are either completed or explicitly rejected because the exact tool is absent from `usegalaxy.org`; an absent candidate must receive a documented second trusted Galaxy server rather than a local fallback.

- [ ] **Step 4: Commit**

Commit: `git commit -m "feat: promote complete Galaxy capability set"`

## Task 13: Add a hosted connector relay for eggNOG and NONCODE

**Files:**
- Create: `services/model_gateway/connector_relay.py`
- Create: `bioagent/integrations/connector_relay.py`
- Modify: `bioagent/data_acquisition/service.py`
- Modify: `bioagent/tools/registry.py`
- Create: `tests/test_connector_relay.py`
- Modify: `tests/test_connector_health.py`

- [ ] **Step 1: Add strict provider relay tests**

Allowlist only official eggNOG and NONCODE API hosts/paths, reject redirects to other hosts, enforce TLS, cap bodies, preserve provider citations, and prohibit generic proxy behavior.

- [ ] **Step 2: Implement remote relay routes**

The Modal relay performs the provider request from managed infrastructure and returns a normalized response plus original provider URL/status. Godsgate uses it only after a direct official API route fails for a classified network reason.

- [ ] **Step 3: Verify live reachability and commit**

Run: `GODSGATE_LIVE_CONNECTORS=1 python -m pytest tests/test_connector_health.py -q`

Expected: all 37 database connectors and all 7 literature connectors report live provider reachability.

Commit: `git commit -m "feat: relay unreachable official data APIs"`

## Task 14: Supervise Hermes while keeping inference hosted

**Files:**
- Create: `deploy/systemd/godsgate-hermes.service`
- Modify: `bioagent/agent/hermes_inference.py`
- Modify: `bioagent/agent/hermes_bridge.py`
- Modify: `bioagent/onboarding.py`
- Modify: `docs/ai-model-setup.md`
- Create: `tests/test_hermes_service_contract.py`

- [ ] **Step 1: Add provenance and health tests**

Require bridge health to include `inference_location=hosted`, provider/model, bridge version, and authentication state without a key. Reject any Hermes configuration whose provider resolves to a local engine.

- [ ] **Step 2: Add the supervised unit**

Use the repository working directory, explicit config/env-file paths, restart-on-failure, a non-root service user, and no embedded secret. Document install/start/status commands; do not install or enable it automatically.

- [ ] **Step 3: Verify and commit**

Run: `python -m pytest tests/test_hermes_service_contract.py tests/test_ai_model_tools.py -q`

Expected: the unit passes static assertions and bridge metadata proves hosted inference.

Commit: `git commit -m "ops: supervise hosted Hermes bridge"`

## Task 15: Complete onboarding, cost/privacy controls, and exhaustive verification

**Files:**
- Modify: `bioagent/onboarding.py`
- Modify: `bioagent/cli.py`
- Modify: `bioagent/app/main.py`
- Modify: `docs/ai-model-setup.md`
- Modify: `docs/tool-availability-audit.md`
- Create: `docs/hosted-provider-runbook.md`
- Create: `tests/test_hosted_end_to_end_matrix.py`
- Modify: `README.md`

- [ ] **Step 1: Add an exhaustive parameterized matrix**

The test enumerates all 46 registered tool calls, every model/backend row, all Galaxy candidates, all 37 database connectors, and all 7 literature connectors. It fails if a registry entry lacks a route, readiness probe, auth instructions, privacy classification, output validator, or smoke-test reference.

- [ ] **Step 2: Add operational guardrails**

Before submission, show provider, disclosed data classes, estimated cost ceiling, timeout, and retention policy. Require explicit confirmation for design/dual-use routes and cloud-object genomic jobs. Add per-provider concurrency and daily-spend ceilings.

- [ ] **Step 3: Run staged verification**

Run fixture suite: `python -m pytest -q`

Expected: the full deterministic suite passes.

Run free/auth probes: `python -m bioagent.cli doctor --config configs/system.toml --env-file "$HOME/.config/godsgate/hosted-services.env" --hosted --json`

Expected: every configured provider is reachable/authenticated; secrets are absent from output.

Run explicit smokes: `python -m bioagent.cli hosted-smoke --config configs/system.toml --env-file "$HOME/.config/godsgate/hosted-services.env" --provider all --max-cost-usd 25`

Expected: every enabled operation records a successful provider/model/contract version and artifact hash, or a precise external blocker with acquisition/remediation instructions.

- [ ] **Step 4: Regenerate the availability audit**

The final table must distinguish `ready`, `input-conditional`, `policy-gated`, and `externally-blocked`. Input-dependent submit/download operations remain conditional by nature; they are considered usable when a valid fixture completes end to end.

- [ ] **Step 5: Final review and commit**

Run: `rg -n "local_pipeline|provider=\"local\"|shutil\.which|ProcessRunner" bioagent`

Expected: any remaining hits are compatibility parsing, explicitly test-only code, or paths blocked by `RemoteExecutionPolicy`; no production route can invoke them.

Run: `rg -n "TODO|TBD|<[^>]+>" docs/hosted-provider-runbook.md docs/ai-model-setup.md`

Expected: no unresolved setup placeholder remains.

Commit: `git commit -m "docs: complete hosted tools operations runbook"`

## Sequencing, parallel ownership, and release gate

Tasks 1–4 are the critical path and must land in order. After Task 4, Tasks 5–7 can proceed independently. Task 8 precedes Tasks 9, 10, and 13; those three may proceed independently with non-overlapping worker files. Task 11 precedes Task 12. Task 14 is independent after Task 2. Task 15 is last.

Do not enable a provider in `configs/system.toml` merely because its adapter merged. Enable it only after credentials/licenses are present and its live probe succeeds. Do not claim “all features work” until Task 15's exhaustive matrix and opt-in live smokes pass.

## Architecture and failure-mode review checklist

- Provider outage: typed `provider_unavailable`; no local fallback.
- Bad/expired key: typed `credential_rejected`; no secret in output.
- Rate/quota limit: honor `Retry-After`, stop at bounded retry/deadline, preserve resumable job ID.
- Provider schema/version drift: fail closed with `response_schema_changed` and record the response contract version.
- Large uploads/results: prefer signed cloud-object references; cap direct payloads and verify hashes.
- Duplicate submit after timeout: send an idempotency/request key and reconcile before resubmitting.
- Partial asynchronous job: persist provider job ID and allow polling after Godsgate restarts.
- Modal cold start: expose readiness separately from workload latency and set per-operation deadlines.
- Galaxy tool disappearance: exact-version probe fails; planner does not fuzzy-substitute an untrusted version.
- Restricted or sensitive inputs: provider disclosure gate blocks submission before network I/O.
- Biosecurity route: explicit acknowledgement, bounded candidates, auditable reason, hypothesis-only evidence.
- Cost runaway: provider concurrency, per-job ceiling, and daily ceiling enforced before submit.
- Rollback: disable the affected provider/operation and retain prior adapter version; never reactivate a local backend.
