# AI Model Setup Matrix

> **Remote-only direction (2026-07-21):** No Godsgate model may run locally. The local rows below describe legacy adapters only and must not be enabled. The migration and credential plan is [`docs/superpowers/plans/2026-07-21-hosted-tools-full-connectivity.md`](superpowers/plans/2026-07-21-hosted-tools-full-connectivity.md).

Godsgate keeps every model backend optional. A backend is executable only when
its capability row reports `ready=true`, meaning reachability, authentication,
and the versioned response contract were verified live.
Predictions remain predicted evidence and can never be promoted to observations.

Load credentials explicitly without putting them in TOML:

```bash
chmod 600 ~/.config/godsgate/hosted-services.env
.venv-hosted/bin/python -m bioagent.cli doctor --hosted --json \
  --config configs/system.toml \
  --env-file ~/.config/godsgate/hosted-services.env
```

The dotenv parser accepts only documented Godsgate/provider variables, ignores
blank values, rejects shell syntax, and never reports secret values. It refuses
group/world-readable files unless `--allow-insecure-env-file` is supplied.

| Operation | Mode and default | Credential | Local dependency / asset | Accelerator | Data disclosure | Current status |
|---|---|---|---|---|---|---|
| AlphaFold DB lookup | Public lookup; enabled | None | None | Provider-managed | UniProt accession | Implemented |
| AlphaMissense lookup | Modal indexed API | Modal gateway proxy auth | Remote dataset/worker | Provider-managed | Variant/accession | Routed; worker missing |
| ESM Atlas lookup | Public lookup; disabled | None | None | Provider-managed | MGYP identifier | Implemented, best effort |
| ESM C embeddings | Biohub hosted; enabled | `GODSGATE_BIOHUB_API_TOKEN` | `requirements-hosted-models.lock` | Provider-managed | Protein sequence | Ready; workload passed |
| ESMFold2 | Biohub hosted; enabled | `GODSGATE_BIOHUB_API_TOKEN` | `requirements-hosted-models.lock` | Provider-managed | Protein sequence | Ready; workload passed |
| Boltz-2 NIM | NVIDIA hosted; enabled | `GODSGATE_NGC_API_KEY` | HTTP client | Provider-managed | Complex components | Ready; workload passed |
| OpenFold3 NIM | NVIDIA hosted; enabled | `GODSGATE_NGC_API_KEY` | HTTP client | Provider-managed | Protein sequence | Blocked; provider returned HTTP 500 twice |
| Evo 2 variant scoring | Hosted; disabled | `GODSGATE_NGC_API_KEY` | None | Provider-managed | Would disclose sequence | Blocked: score contract undecided |
| DeepTMHMM | No supported provider | None | None | Remote provider required | Protein sequence | Blocked; BioLib removed after hosted contract failure |
| SignalP 6 | No supported provider | None | None | Remote provider required | Protein sequence | Blocked; BioLib removed after unparseable hosted output |
| DeepLoc 2.1 | Modal | Modal gateway proxy auth | Remote worker | Provider-managed | Protein sequence | Routed; worker missing |
| AlphaFold 3 | User-licensed Modal worker | Modal proxy auth | Private remote weights/databases and accepted terms | Provider-managed | Complex components | Routed; worker missing |
| ESMFold v1 | Modal | Modal proxy auth | Remote worker | Provider-managed | Protein sequence | Routed; worker missing |
| ColabFold | Modal | Modal proxy auth | Remote worker | Provider-managed | Protein sequence | Routed; worker missing |
| Boltz-2 / Chai-1 | Modal alternatives | Modal proxy auth | Remote workers | Provider-managed | Complex components | Routed; workers missing |
| DeepFRI / CLEAN | Modal | Modal proxy auth | Remote workers and accepted licenses | Provider-managed | Protein sequence | Routed; workers missing |
| RFdiffusion / ProteinMPNN / DiffDock | Modal design workers | Modal proxy auth | Remote workers and safety acknowledgement | Provider-managed | Design inputs | Routed; workers missing |

Install hosted SDKs with:

```bash
make setup-hosted
```

Use these offline-safe checks after configuration:

```bash
.venv-hosted/bin/python -m bioagent.cli capability-matrix --config configs/system.toml --json
.venv-hosted/bin/python -m bioagent.cli show-tools --config configs/system.toml
.venv-hosted/bin/python -m bioagent.cli doctor --config configs/system.toml
```

Stable blockers such as `credential_missing`, `license_not_accepted`,
`weights_missing`, `gpu_unavailable`, `unsupported_model_version`, and
`unsafe_design_mode_disabled` identify the shortest missing prerequisite.
`live_probe_unsupported` means Godsgate deliberately did not submit a biological
workload merely to test credentials.
