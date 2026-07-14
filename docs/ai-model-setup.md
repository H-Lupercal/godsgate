# AI Model Setup Matrix

Godsgate keeps every model backend optional. A backend is executable only when
its capability row reports `ready=true`; `ready_local` means local configuration
checks passed, while `live_verified` means a safe provider probe actually ran.
Predictions remain predicted evidence and can never be promoted to observations.

Load credentials explicitly without putting them in TOML:

```bash
chmod 600 ~/.config/godsgate/model-credentials.env
python3 -m bioagent.cli doctor \
  --config configs/system.toml \
  --env-file ~/.config/godsgate/model-credentials.env \
  --live-models
```

The dotenv parser accepts only documented Godsgate/provider variables, ignores
blank values, rejects shell syntax, and never reports secret values. It refuses
group/world-readable files unless `--allow-insecure-env-file` is supplied.

| Operation | Mode and default | Credential | Local dependency / asset | Accelerator | Data disclosure | Current status |
|---|---|---|---|---|---|---|
| AlphaFold DB lookup | Public lookup; enabled | None | None | Provider-managed | UniProt accession | Implemented |
| AlphaMissense lookup | Local; enabled after data setup | None | Versioned TSV plus sidecar index | CPU | None | Implemented; non-clinical |
| ESM Atlas lookup | Public lookup; disabled | None | None | Provider-managed | MGYP identifier | Implemented, best effort |
| ESM C embeddings | Hosted; disabled | `GODSGATE_BIOHUB_API_TOKEN` | `requirements-hosted-models.txt` | Provider-managed | Protein sequence | Implemented |
| ESMFold2 | Hosted; disabled | `GODSGATE_BIOHUB_API_TOKEN` | `requirements-hosted-models.txt` | Provider-managed | Protein sequence | Implemented |
| Boltz-2 NIM | Hosted; disabled | `GODSGATE_NGC_API_KEY` | HTTP client | Provider-managed | Complex components | Implemented |
| OpenFold3 NIM | Hosted; disabled | `GODSGATE_NGC_API_KEY` | HTTP client | Provider-managed | Protein sequence | Implemented |
| Evo 2 variant scoring | Hosted; disabled | `GODSGATE_NGC_API_KEY` | None | Provider-managed | Would disclose sequence | Blocked: score contract undecided |
| DeepTMHMM | BioLib; license gated | `GODSGATE_BIOLIB_TOKEN` or `BIOLIB_TOKEN` | `pybiolib` | Provider-managed | Protein sequence | Implemented |
| SignalP 6 | BioLib; license gated | `GODSGATE_BIOLIB_TOKEN` or `BIOLIB_TOKEN` | `pybiolib` | Provider-managed | Protein sequence | Implemented |
| DeepLoc 2.1 | BioLib; license gated | Same as BioLib | Published DTU app required | Provider-managed | Protein sequence | Blocked: configured app unavailable |
| AlphaFold 3 | Local; disabled | None | Repository, weights, databases, terms acknowledgements | GPU | None | Implemented gated runner |
| ESMFold v1 | Local; disabled | None | `fair-esm` ESMFold environment and weights | GPU recommended | None | Implemented gated runner |
| ColabFold | Local; disabled | None | `colabfold_batch`; current mode is `single_sequence` | GPU recommended | None | Implemented limited runner |
| Boltz-2 | Local; disabled | None | `boltz`, weights, accepted terms | GPU | None | Implemented gated runner |
| Chai-1 | Local; disabled | None | `chai_lab`, downloads/weights, accepted terms | GPU | None | Implemented structure-only runner |
| DeepFRI | Local; disabled | None | DeepFRI repo and model config | CPU/GPU | None | Implemented sequence runner |
| CLEAN | Local; disabled | None | CLEAN repo and weights | CPU/GPU | None | Blocked: lower-is-better score contract |
| RFdiffusion / ProteinMPNN / DiffDock | Local design; disabled | None | Repositories and weights | GPU | None | Stub-blocked pending design policy |

Install hosted SDKs with:

```bash
python -m pip install -r requirements-hosted-models.txt
```

Use these offline-safe checks after configuration:

```bash
python3 -m bioagent.cli capability-matrix --config configs/system.toml --json
python3 -m bioagent.cli show-tools --config configs/system.toml
python3 -m bioagent.cli doctor --config configs/system.toml
```

Stable blockers such as `credential_missing`, `license_not_accepted`,
`weights_missing`, `gpu_unavailable`, `unsupported_model_version`, and
`unsafe_design_mode_disabled` identify the shortest missing prerequisite.
`live_probe_unsupported` means Godsgate deliberately did not submit a biological
workload merely to test credentials.
