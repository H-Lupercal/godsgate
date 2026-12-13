# AI Bioinformatics Backends Completion Design

## Status

Approved design for a program of independently deliverable implementation phases. This document specifies the target behavior and acceptance criteria; it does not authorize automatic license acceptance, restricted-weight downloads, production deployment, or relaxation of Godsgate's evidence gates.

## Objective

Make every AI-bioinformatics tool advertised by Godsgate either genuinely executable or explicitly classified as unavailable with a correct, actionable blocker. Complete hosted and local model adapters, standardize readiness and evidence behavior, and prevent configured-but-nonfunctional integrations from appearing ready.

The completed system must preserve Godsgate's local-first and honesty-gated operating model:

- remote inference is opt-in and records that biological data left the machine;
- local inference never assumes weights, databases, licenses, or GPUs are present;
- model output is always prediction or hypothesis evidence, never observation;
- malformed, incomplete, or unverified output never becomes scientific evidence;
- restricted assets and licenses are never fetched or accepted automatically.

## Scope

This design covers all currently declared AI-model backends:

- Biohub ESM C embeddings and hosted ESM structure prediction;
- NVIDIA BioNeMo NIM Boltz-2, OpenFold3, and Evo 2;
- BioLib DeepTMHMM, SignalP 6, and DeepLoc 2.1;
- local ESMFold, ColabFold, Boltz-2, Chai-1, and AlphaFold3;
- local CLEAN and DeepFRI function prediction;
- RFdiffusion, ProteinMPNN, and DiffDock design mode;
- AlphaFold DB, AlphaMissense, and ESM Atlas lookup paths;
- configuration, credentials, readiness, onboarding, tool schemas, evidence records, post-run verification, tests, and documentation for those backends.

This is an umbrella design. Each delivery phase must receive its own implementation plan and must leave the repository in a working, testable state without depending on a later phase.

## Non-goals

- Do not make model predictions sufficient evidence for observed biological claims.
- Do not make design tools part of automatic research-paper routing.
- Do not implement clinical interpretation, therapeutic recommendations, or wet-lab validation.
- Do not create a generic arbitrary-command runner or user-editable shell command templates.
- Do not bundle or redistribute model weights, databases, vendor SDKs, or restricted assets.
- Do not silently substitute one model or provider for another.
- Do not promise stable hosted costs, quotas, endpoints, model names, or license terms.
- Do not add GigaTIME, Parabricks, DeepVariant, or other track-only modalities in this program.

## Current-state audit

Godsgate already has settings, controller methods, tool declarations, evidence wrappers, parsers, and initial readiness gates for most of the intended surface. That scaffolding must be retained where correct. The following gaps prevent the advertised surface from being considered complete.

| Backend | Current state | Required correction |
|---|---|---|
| Biohub ESM C | Credential and SDK checks exist, but execution always raises a request-shape error. | Implement the current official SDK encode/logits or embedding flow and validate dimensions and finite values. |
| Biohub ESM structure | Credential and SDK checks exist, but execution always raises a request-shape error. | Implement the current official Biohub sequence-to-structure client and parse its typed result. |
| BioNeMo NIM | Raw HTTP, async polling, and response parsers exist. | Verify each model's current hosted endpoint, request schema, job protocol, and response schema; separate per-model contracts and add fixture/live contract tests. |
| BioLib feature tools | SDK invocation exists, but `protein_features.biolib_token` is never consumed. | Use a verified authentication mechanism without placing the token in argv or artifacts; recognize the provider-native `BIOLIB_TOKEN`. |
| Local ESMFold | An assumed `python -m esmfold` command and output shape are hard-coded. | Replace with a verified SDK/CLI adapter and validate structure plus confidence artifacts. |
| ColabFold | CLI execution exists, but readiness conflates MSA configuration with weights and output selection is first-file wins. | Verify CLI/version, distinguish dependencies, choose ranked output deterministically, and preserve scores. |
| Local Boltz-2 | A generic JSON input and recursive output assumptions are incomplete. | Generate the verified upstream input format, support model version detection, and parse ranked structure/affinity/confidence outputs. |
| Chai-1 | Readiness exists, but execution always raises a verified-invocation error. | Implement the supported `chai_lab` API in a bounded adapter and preserve ranking/confidence metadata. |
| AlphaFold3 | Runner exists, but input JSON is a Godsgate component envelope rather than a verified AlphaFold3 input contract. | Translate supported components to the official schema, preserve seeds/model metadata, and parse ranked outputs. |
| CLEAN | A guessed `predict.py` command is used. | Implement against a pinned, verified release and parse scored EC output by documented fields. |
| DeepFRI | A guessed `python -m deepfri` command is used. | Implement against a pinned, verified release and parse GO/EC scores with ontology metadata. |
| RFdiffusion | Tool and parser exist, but execution is an explicit stub. | Add a verified local runner, artifact collection, and hypothesis-only evidence. |
| ProteinMPNN | Tool and parser exist, but execution is an explicit stub. | Add a verified local runner with backbone validation and ranked sequence candidates. |
| DiffDock | Tool and parser exist, but execution is an explicit stub. | Add a verified local runner with receptor/ligand validation and ranked pose/confidence artifacts. |
| AlphaFold DB | Implemented lookup. | Retain as the preferred structure path and add regression/contract coverage where missing. |
| AlphaMissense | Implemented local indexed lookup. | Retain fail-closed schema/version checks and complete bootstrap/status documentation. |
| ESM Atlas | Basic best-effort JSON retrieval exists. | Verify the current public endpoint/response contract and keep it non-load-bearing. |

The existing `specs/ai-model-tools-implementation-plan.md` describes much of the intended scaffolding but was partially implemented with placeholder invocation shapes. This design supersedes any acceptance claim based only on class presence, parser presence, or a readiness boolean.

## Architectural decision

All AI-model tools use one execution pipeline with provider-specific adapters:

```text
tool request
  -> capability/readiness gate
  -> provider-specific hosted, local, or lookup adapter
  -> backend-specific typed result
  -> shared model-evidence envelope
  -> research workflow and honesty gate
```

The shared layer owns readiness vocabulary, credential handling, redaction, retry policy, process isolation, provenance, artifact persistence, and evidence classification. Provider adapters own request construction, SDK/CLI invocation, response validation, and translation into dedicated domain result types.

Scientifically distinct results remain distinct. `PredictedStructure`, `ComplexPrediction`, `SequenceEmbedding`, `EnzymeFunctionPrediction`, `TopologyPrediction`, `SignalPeptidePrediction`, `LocalizationPrediction`, `GenomicScore`, `DesignCandidate`, and `DockingPose` must not be collapsed into an untyped dictionary merely to share execution infrastructure.

## Shared execution contract

### Lifecycle

Every adapter reports one of these lifecycle states:

```text
disabled -> configured -> ready -> running -> succeeded | blocked | failed
```

- `disabled`: explicitly turned off.
- `configured`: selected and partially configured, but not yet proven runnable.
- `ready`: all locally checkable prerequisites pass. For hosted providers, this does not claim network reachability unless a live probe was requested.
- `running`: an invocation has started.
- `succeeded`: a backend-specific minimum output contract passed validation.
- `blocked`: execution did not start because an actionable prerequisite was absent.
- `failed`: execution started but the backend, transport, parser, or output contract failed.

The public capability matrix must distinguish `configured`, `ready_local`, and optional `live_verified` rather than representing a credential plus import as full end-to-end readiness.

### Stable blockers

Adapters translate provider-specific failures into a stable vocabulary:

- `disabled`
- `credential_missing`
- `credential_rejected`
- `license_not_accepted`
- `sdk_missing`
- `binary_missing`
- `repository_missing`
- `weights_missing`
- `database_missing`
- `gpu_unavailable`
- `insufficient_gpu_memory`
- `provider_rate_limited`
- `provider_quota_exhausted`
- `provider_unavailable`
- `unsupported_model_version`
- `response_schema_changed`
- `output_missing`
- `output_invalid`
- `unsafe_design_mode_disabled`

Compatibility mappings may preserve old blocker strings in serialized historical artifacts, but newly generated capability records use the stable vocabulary. Each blocker includes a shortest-path-to-unblock message that does not expose secrets.

### Credentials

Credential precedence is explicit and documented:

1. a Godsgate-specific process environment variable;
2. a supported provider-native process environment variable;
3. an in-memory setting supplied by a trusted local caller;
4. an ignored local TOML value only for backward compatibility.

Generated configuration and onboarding output never serialize credential values. Logs and exceptions redact authorization headers, tokens, signed URLs, environment contents, and provider account metadata.

Required mappings are:

| Provider | Preferred variable | Provider-native/legacy compatibility |
|---|---|---|
| Biohub | `GODSGATE_BIOHUB_API_TOKEN` | `GODSGATE_ESM_FORGE_TOKEN` is a deprecated alias. |
| NVIDIA NIM | `GODSGATE_NGC_API_KEY` | No additional Godsgate alias. |
| BioLib | `GODSGATE_BIOLIB_TOKEN` | `BIOLIB_TOKEN` must also be recognized. |

If BioLib's supported SDK authenticates only through `BIOLIB_TOKEN`, execution must occur through an isolated worker process whose environment receives the token. The secret must not be placed in the command line, a temporary file, or global long-lived process state. If a current explicit SDK token API is verified, the adapter may use it instead.

### Hosted transport

Hosted adapters use official provider SDKs when the SDK is the stable public contract. Raw HTTP is acceptable only when official documentation defines the REST contract directly.

The hosted transport layer provides:

- bounded connect/read/total timeouts;
- retry with jitter for connection resets, HTTP 429, and selected 5xx responses;
- `Retry-After` support;
- no retries for authentication, authorization, license, validation, or schema failures;
- bounded async polling with terminal-state validation;
- response-size limits before parsing;
- sanitized diagnostics containing provider, operation, status, and request ID when safe;
- injectable SDK factories or HTTP callables for deterministic tests.

Each remote result records provider, endpoint domain, model identifier, model version when reported, request time, response time, sequence/input hash, payload category, and whether a live or cached response was used. It records that biological data left the machine without duplicating raw sequence or structure content into telemetry metadata.

### Local process execution

Local backends use backend-specific argument builders; no shell invocation or arbitrary string templates are allowed. A shared process helper provides:

- argument-array execution with `shell=False`;
- bounded timeout and process-group termination;
- isolated temporary working directories;
- explicit input and output paths;
- stdout/stderr size caps and secret redaction;
- executable and model version capture;
- exit-code translation;
- required-output validation before temporary files are removed;
- copying accepted artifacts into a persistent run or cache directory.

Readiness checks executable presence, configured repositories, weights, databases, license acknowledgements, accelerator availability, and backend-specific prerequisites separately. CPU fallback is reported only when the selected backend officially supports it and the user explicitly selects it.

### Minimum output validation

A backend invocation succeeds only after its dedicated minimum contract passes:

- Embeddings: nonempty finite numeric tensor/vector, expected rank, deterministic pooling definition, exact persisted dimensions, model/version, and input hash.
- Structures: parseable PDB or mmCIF content, at least one model/chain, model identity, ranking identity, and all available native confidence artifacts.
- Complex/affinity: validated component mapping, parseable structure, units for affinity-like values, and provider-native confidence fields without invented defaults.
- Function: controlled EC or GO identifiers, finite scores, ontology/model version, and documented threshold semantics.
- Protein features: recognized topology/localization/signal labels, valid probabilities when provided, and model version.
- Genomic scores: named score, finite values, direction/interpretation metadata, and calibration status.
- Design candidates: valid sequence and/or coordinate artifact, parent-input linkage, generation parameters, rank, and hypothesis-only tier.
- Docking poses: parseable pose artifact, ligand/receptor linkage, rank, and native confidence; a docking score is never represented as measured binding affinity.

An incomplete response is `failed/output_invalid`, not partial evidence. Parsers must use documented field names and must fail closed when a required field disappears.

### Evidence and caching

Every successful model result enters the existing model-evidence contract with:

- tool, backend, provider, model, and model version;
- normalized input identity and hash;
- execution parameters that can change scientific output;
- native confidence name, value, units, and calibration status;
- artifact paths and content hashes;
- source/license snapshot reference;
- execution timestamp and software version;
- claim tier and explicit caveat.

Model outputs are never `observed`. Embeddings are representations, not direct biological claims. Design and docking outputs are always `hypothesis_only`. Prediction confidence thresholds must be backend-specific and documented; a generic score of `0.7` must not automatically mean high confidence across unrelated tools.

Cache keys include normalized input, backend, model/version, scientifically meaningful parameters, and relevant database/weights version. Cached records preserve original provenance. Unknown model versions, unversioned weights, and changed parameters prevent cache reuse. Remote caching is opt-in per provider; local artifact caching is allowed when license terms permit it.

## Provider and backend designs

### Biohub ESM

Create a narrow Biohub SDK facade used by both embedding and structure clients. The facade receives an explicit token and model identifier and hides SDK-specific class names from the controller.

The ESM C embedding path must:

- validate and normalize a protein sequence;
- call the currently documented Biohub ESM C client;
- request embeddings through the documented encode/logits interface;
- define whether residue-level, sequence-pooled, or both representations are persisted;
- store tensors in a bounded binary format plus small JSON metadata, not a huge JSON vector;
- reject NaN, infinity, empty tensors, unexpected ranks, and dimension mismatch;
- record pooling method, model/version, sequence length, and SDK version.

The hosted structure path must use the currently documented sequence-structure client, preserve PDB/mmCIF and confidence outputs, and remain separate from ESM C embeddings. Biohub model names are configuration values and must be verified during each implementation phase rather than copied from stale examples.

### NVIDIA BioNeMo NIM

Keep a single credential and base provider configuration, but give Boltz-2, OpenFold3, and Evo 2 independent operation contracts. Each operation defines its endpoint, request builder, async/sync behavior, parser, required fields, and model metadata.

Do not infer one NIM's envelope from another. Poll and result URLs must be constrained to the configured provider origin unless official documentation explicitly permits a second trusted origin. The parser must preserve request IDs and native confidence fields while rejecting unexpected cross-model response shapes.

Live probes are opt-in because they can consume quota. A default readiness check validates configuration and credential presence only; `doctor --live-models` may perform the cheapest documented non-destructive provider operation and report quota/auth/service status without printing inputs or credentials.

### BioLib protein features

Run DeepTMHMM, SignalP, and DeepLoc as separate operations with separately verified app IDs, CLI flags, output schemas, and license notes. Shared BioLib authentication and worker isolation are reusable, but one tool's successful parse must not validate the others.

The adapter must consume the configured token or clearly require `BIOLIB_TOKEN`; the current no-op `biolib_token` setting is forbidden. The worker returns a small typed JSON envelope over stdout and stores provider output in a controlled temporary directory. The parent validates and translates the result. License acceptance remains explicit, and documentation distinguishes academic, public-web, packaged, and commercial terms per tool.

### Local structures and complexes

Split orchestration from backend invocation:

- `StructurePredictionClient` selects Biohub, OpenFold3 NIM, local ESMFold, or ColabFold and retains AlphaFold DB miss-first behavior.
- `LocalComplexClient` selects local Boltz-2 or Chai-1.
- `AlphaFold3Client` remains an explicitly gated complex predictor.

Backend-specific modules own exact input schemas and output discovery. Ranking must follow the upstream rank/score metadata rather than filesystem ordering. All available confidence files are persisted and linked to the selected structure.

AlphaFold3 input translation supports only component types that Godsgate can map unambiguously to the verified official schema. Unsupported modifications, ligands, ions, covalent bonds, or templates block with a precise validation error instead of being guessed.

### CLEAN and DeepFRI

Treat CLEAN and DeepFRI as independent adapters behind `FunctionPredictionClient`. Each adapter has its own repository/model settings, license acknowledgement, executable/module check, version probe, input builder, and parser.

CLEAN and DeepFRI outputs must not be merged as though their scores were calibrated identically. The evidence record identifies the ontology, score semantics, threshold source, and backend. Function predictions do not replace homology, domain, or experimental evidence; the research layer presents them as supporting prediction evidence.

### Design and docking

Replace the shared design stub with three backend-specific local runners:

- RFdiffusion accepts a validated design specification and emits ranked backbone artifacts.
- ProteinMPNN accepts a validated backbone file and emits ranked sequences linked to that backbone.
- DiffDock accepts a parseable receptor and validated ligand representation and emits ranked poses.

Design mode requires both `enabled=true` and an explicit biosecurity acknowledgement. General research-paper planning cannot select these tools implicitly. The public tool calls remain available only when the gate passes, and every result includes non-validation language.

The design pipeline does not automatically chain generated candidates into biological claims. Any future automatic RFdiffusion -> ProteinMPNN -> structure validation chain requires a separate design and safety review.

### Public and precomputed sources

AlphaFold DB remains the preferred structure route. ESM Atlas remains best-effort and cannot be load-bearing for readiness. AlphaMissense remains a local, versioned lookup and cannot be treated as a clinical classification.

Public-dataset bootstrap commands must show source, license, expected size, checksum strategy, version/date, and storage path. Restricted model weights are never handled by the bootstrap system.

## Configuration design

Configuration must express backend choices without exposing secrets. Backend-specific requirements must not be hidden behind ambiguous shared fields.

Required improvements include:

- add all supported credential names to `.env.example` with comments identifying optional and currently disabled providers;
- either load `.env` deliberately through a documented mechanism or state unambiguously that callers must load it into the process environment;
- replace ambiguous readiness messages such as `weights_missing` when the actual blocker is a binary, repository, MSA database, or SDK;
- add per-backend model identifiers and version fields where provider defaults are perishable;
- add separate license acknowledgements when backends under one selector have different terms;
- add persistent artifact/cache roots rather than returning paths inside temporary directories;
- keep hosted and local timeouts separate;
- retain deprecated aliases for one release cycle with a warning, never by silently preferring an old name over a new one.

`configs/system.example.toml` must remain safe by default: all hosted, heavy local, and design backends are disabled. Lookup integrations may remain enabled only when their default behavior is public, bounded, and fail-closed.

## Orchestration and routing

An adapter is not complete until it succeeds through the public tool registry. Each completed backend must be connected consistently through settings loading, controller construction, tool schema, capability matrix, CLI doctor/onboarding, run artifacts, and post-run verification.

Routing rules are conservative:

- AlphaFold DB lookup precedes structure prediction unless the caller explicitly requests a predictor.
- A selected backend never silently falls back to a scientifically different model.
- Hosted-to-local fallback requires an explicit ordered backend policy and records the reason for each attempted backend.
- Design tools are never selected by ordinary research-paper routing.
- Model-service failure cannot be converted into placeholder evidence.
- Manuscript readiness remains blocked when the requested analysis did not execute or its prediction evidence is insufficient.

## Delivery phases

### Phase 0: shared model-service foundation

Standardize lifecycle/readiness, blockers, credential resolution, redaction, hosted retries, process isolation, output validation hooks, provenance, and backend-specific confidence policies. Migrate existing adapters without changing their advertised scientific capability.

Exit condition: existing lookup tools and deliberately blocked model tools still behave correctly, and no configured-but-stubbed adapter reports ready.

### Phase 1: public and precomputed sources

Verify AlphaFold DB, AlphaMissense, and ESM Atlas contracts; complete status/bootstrap documentation and offline behavior.

Exit condition: all three paths have deterministic fixture tests, optional live tests, versioned provenance, and honest absence/unavailability behavior.

### Phase 2: hosted services

Implement Biohub ESM C and structure calls, validate BioNeMo operations, and fix BioLib authentication and per-tool invocation.

Exit condition: every hosted tool succeeds through the public registry with mocked provider fixtures; each provider has an opt-in live smoke test; authentication, quota, timeout, schema-change, and malformed-output tests pass.

### Phase 3: local prediction and function models

Complete ESMFold, ColabFold, Boltz-2, Chai-1, AlphaFold3, CLEAN, and DeepFRI through verified pinned upstream contracts.

Exit condition: each runner passes argument-builder, readiness, fixture-output, timeout, nonzero-exit, missing-output, malformed-output, and provenance tests. At least one opt-in real smoke test is documented for each installed backend.

### Phase 4: design and docking

Implement RFdiffusion, ProteinMPNN, and DiffDock runners with biosecurity gating and hypothesis-only records.

Exit condition: no design operation runs without both gates; fixture executions succeed through the registry; design results cannot independently raise manuscript readiness.

### Phase 5: orchestration and user experience

Complete capability reporting, `doctor`, onboarding, environment/config examples, data-transmission notices, cost/quota caveats, license/hardware guidance, post-run verification, and end-to-end tool registry tests.

Exit condition: a user can identify the exact shortest path to enable any backend, and every enabled backend is either executable or reports a precise non-secret blocker.

## Testing strategy

Production code follows test-driven development. No unit test may require a real credential, network, proprietary weight, or GPU.

### Unit and fixture tests

Each adapter requires tests for:

- disabled and partially configured states;
- every relevant blocker and blocker precedence;
- credential precedence and redaction;
- request/argument construction from valid inputs;
- rejection of invalid or unsupported inputs;
- successful parsing of sanitized provider/upstream fixtures;
- required-field removal and schema-change detection;
- NaN, infinity, empty, oversized, and malformed outputs;
- transient retry versus permanent no-retry behavior;
- timeout, process exit, and output-file cleanup;
- model/version and artifact provenance;
- backend-specific confidence and claim-tier policy;
- cache hit, miss, and invalidation behavior.

Provider SDKs are injected or replaced by narrow fake modules. Local processes are exercised through fake executables or mocked process results for unit tests; parsers operate on committed minimal fixtures whose sources and sanitization are documented.

### Contract and live tests

Live tests are opt-in through `GODSGATE_RUN_NETWORK_TESTS` and provider-specific credentials. Heavy local tests are separately opt-in and require explicit configured asset paths. Live tests must use tiny inputs, bounded quotas/timeouts, and skip with an exact reason when prerequisites are absent.

A live smoke test never runs in the default suite and never prints secrets or raw provider payloads. Its purpose is contract drift detection, not scientific validation.

### Integration tests

For every backend, at least one integration test calls the public tool registry and verifies:

1. readiness and tool availability agree;
2. the controller invokes the selected backend;
3. the typed result becomes a complete model-evidence record;
4. provenance and claim tier survive serialization;
5. failure creates a blocker/failure artifact and no scientific evidence row;
6. post-run verification reports executed, blocked, or failed consistently.

### Scientific-policy regression tests

Tests must prove:

- model results never become `observed` evidence;
- embeddings alone cannot support a biological-function claim;
- docking scores are not represented as measured affinity;
- AlphaMissense is non-clinical prediction evidence;
- low-confidence or uncalibrated predictions remain labeled accordingly;
- design results are always `hypothesis_only`;
- a failed requested model execution cannot improve paper readiness;
- existing honest preprint blockers remain effective.

### Verification commands

Each phase defines focused test commands in its implementation plan. Before phase completion, run:

```bash
python3 -m pytest tests/test_model_service.py tests/test_local_models.py tests/test_ai_model_tools.py -q
python3 -m bioagent.cli show-tools --config configs/system.toml
python3 -m bioagent.cli doctor --config configs/system.toml --workflow configs/hermes_research_paper_workflow.yaml
python3 -m pytest -q
```

Provider-specific and heavy opt-in commands must be documented but are not required to pass on machines without credentials, assets, or GPUs. A skipped live test is not evidence that a provider contract works.

## Documentation and source verification

Every backend implementation begins by re-verifying its official upstream documentation, model/version, license, authentication, invocation, and response/output contract. Record an access-dated snapshot in `docs/external-tool-sources.md` before writing the production adapter.

Primary sources include:

- Biohub ESM: https://github.com/Biohub/esm and https://biohub.ai/api-reference/
- NVIDIA BioNeMo: https://build.nvidia.com/explore/biology and official NIM documentation
- BioLib: https://biolib.com/docs/using-applications/python/ and the applicable DTU/BioLib tool pages
- Boltz: https://github.com/jwohlwend/boltz
- Chai-1: https://github.com/chaidiscovery/chai-lab
- AlphaFold3: https://github.com/google-deepmind/alphafold3
- ColabFold: https://github.com/sokrypton/ColabFold
- CLEAN: https://github.com/tttianhao/CLEAN
- DeepFRI: https://github.com/flatironinstitute/DeepFRI
- RFdiffusion: https://github.com/RosettaCommons/RFdiffusion
- ProteinMPNN: https://github.com/dauparas/ProteinMPNN
- DiffDock: https://github.com/gcorso/DiffDock
- AlphaMissense: https://github.com/google-deepmind/alphamissense

Documentation must distinguish code license, weight license, hosted-service terms, allowed use context, data handling, and commercial restrictions. A single `license_accepted` statement must not imply acceptance of unrelated terms.

## File ownership and intended changes

The phase plans may refine exact line numbers, but the design expects changes in these areas:

- Shared: `bioagent/integrations/model_service.py`, `bioagent/integrations/local_models.py`, `bioagent/research/model_evidence.py`, `bioagent/models.py`, and focused new hosted/process helper modules.
- Hosted: `bioagent/integrations/esm_embeddings.py`, `bioagent/integrations/structure_prediction.py`, `bioagent/integrations/bionemo_nim.py`, `bioagent/integrations/protein_features.py`, and a BioLib worker/facade.
- Local: `bioagent/integrations/structure_prediction.py`, `bioagent/integrations/local_complex.py`, `bioagent/integrations/alphafold3.py`, `bioagent/integrations/function_prediction.py`, plus backend-specific runner modules.
- Design: `bioagent/integrations/design_mode.py` plus RFdiffusion, ProteinMPNN, and DiffDock runner modules.
- Wiring: `bioagent/config.py`, `bioagent/controller.py`, `bioagent/tools/registry.py`, `bioagent/research/execution.py`, `bioagent/research/post_run_verification.py`, `bioagent/onboarding.py`, and `bioagent/cli.py`.
- Configuration/docs: `.env.example`, `configs/system.example.toml`, `README.md`, `CLAUDE.md`, `docs/external-tool-sources.md`, and `docs/tool-inventory.md`.
- Tests: expand `tests/test_ai_model_tools.py`, `tests/test_model_service.py`, and `tests/test_local_models.py`; add focused test and fixture files per provider/backend rather than accumulating all behavior in one large test module.

Backend-specific modules should be split by responsibility when implementation begins. This design does not require an unrelated repository-wide refactor.

## Global acceptance criteria

The program is complete when all of the following are true:

1. No public AI-model tool reaches an unconditional stub or "verified runner required" error after reporting ready.
2. Every declared backend has a real adapter or is explicitly track-only and absent from executable readiness.
3. Every backend can be exercised through the public tool registry using deterministic fixtures.
4. Hosted credentials are consumed correctly, redacted everywhere, and never serialized into generated configuration.
5. Local readiness distinguishes SDK, binary, repository, weights, database, license, GPU, and memory blockers.
6. Provider/upstream schema drift fails closed with `response_schema_changed` or `output_invalid`.
7. Successful records contain model/version, input hash, parameters, native confidence, artifacts, license/source snapshot, and claim tier.
8. Model results never become observed evidence; design/docking results remain hypothesis-only.
9. Requested execution failure cannot create placeholder evidence or improve manuscript readiness.
10. Default installation remains local-first, safe, and usable without any hosted credential or heavy model.
11. `doctor`, capability reporting, onboarding, `.env.example`, and configuration documentation agree.
12. Focused, integration, scientific-policy, and full test suites pass; opt-in live/heavy test status is reported separately.

## Implementation sequencing

The dependency graph is:

```text
Phase 0 shared contracts
  |-> Phase 1 lookup verification -----------|
  |-> Phase 2 hosted services ---------------|-> Phase 5 orchestration and UX completion
  `-> Phase 3 local prediction/function -> Phase 4 design/docking -|
```

After this design is approved, create one detailed implementation plan per phase. Do not execute the entire umbrella as a single unreviewed change set. Phase 0 must land first; Phases 1 and 2 may then proceed independently; Phase 3 follows shared contracts but does not depend on hosted services; Phase 4 follows the process-runner and evidence-policy portions of Phases 0 and 3; Phase 5 closes cross-cutting consistency after each implemented backend is available.

## Decisions fixed by this design

- Full declared AI-backend coverage is in scope.
- Delivery uses one umbrella design and independently executable phase plans.
- Official SDKs are preferred when they are the provider's supported contract.
- Readiness does not imply a successful live call unless explicitly live-verified.
- No restricted asset download or automatic license acceptance is permitted.
- No silent model substitution or fabricated fallback is permitted.
- Design tools remain explicit, biosecurity-gated, and hypothesis-only.
- Godsgate's existing evidence and preprint-readiness gates must not be weakened.
