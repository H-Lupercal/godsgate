# Godsgate hosted-provider runbook

Godsgate is remote-only in production. The local process validates requests,
routes jobs, polls providers, parses responses, and stores artifacts; it does not
run model weights or scientific binaries.

## What Hermes does when setup is missing

When a requested tool returns a credential, license, endpoint, or authentication
blocker, Hermes calls `get_hosted_setup_status` or the bounded
`repair_hosted_setup` tool. It responds with:

- the provider and affected capability;
- the provider's account or token page;
- the exact environment-variable names;
- the protected credential-file path; and
- the next safe verification command.

Hermes never asks for a secret in chat. It sends the user to the local Provider
Setup dialog at <http://127.0.0.1:8080/app>. Hermes may diagnose any listed
provider and run only the fixed automatic repair for Modal or the Hermes bridge;
it cannot receive a key, choose a command, or write an arbitrary setting.

## Use the local onboarding dialog

```bash
make serve
```

Open <http://127.0.0.1:8080/app>. On a fresh configuration the dialog opens
automatically. Select the capabilities you want, approve the fixed setup
actions, and click Continue.

- Modal setup installs its locked CLI environment, launches official browser
  authentication when required, deploys the gateway, creates scoped runtime
  credentials, and saves them.
- Hermes bridge setup creates a bridge token, renders a checkout-portable
  `systemd --user` unit, and starts it. Hermes's model provider remains hosted
  and is authenticated in Hermes itself.
- Galaxy, Biohub, NVIDIA, NCBI, and OpenAlex open their official key pages and
  show a masked key box. Paste the key, press Enter, and continue. Biohub uses
  direct HTTPS, so saving its key installs no local model SDK or runtime.

The backend creates the protected runtime file automatically. The resulting
format is:

```dotenv
GODSGATE_GALAXY_BASE_API_KEY=
GODSGATE_BIOHUB_API_TOKEN=
GODSGATE_NGC_API_KEY=
GODSGATE_MODAL_GATEWAY_URL=
GODSGATE_MODAL_PROXY_TOKEN_ID=
GODSGATE_MODAL_PROXY_TOKEN_SECRET=
GODSGATE_NCBI_API_KEY=
GODSGATE_OPENALEX_API_KEY=
GODSGATE_HERMES_BRIDGE_TOKEN=
```

Godsgate automatically loads this default protected file on later starts. For a
reproducible installation, install Godsgate and its lightweight hosted-provider
clients into the interpreter used by the service. The lock excludes tensor,
GPU, model, and weight packages:

```bash
make setup-hosted
# Equivalent reproducible install:
uv venv --python 3.12 .venv-hosted --allow-existing
uv pip sync --python .venv-hosted/bin/python requirements-hosted-models.lock
uv pip install --python .venv-hosted/bin/python --no-deps -e .
```

Do not put Modal deployment credentials (`MODAL_TOKEN_ID` or
`MODAL_TOKEN_SECRET`) in this file. Godsgate accepts only scoped runtime proxy
credentials.

## Provider setup

| Provider | Enables | Account/token action | Additional gate |
|---|---|---|---|
| Galaxy | BLAST, MAFFT, IQ-TREE, HMMER, InterProScan and trusted workflows | Select Galaxy; the dialog opens <https://usegalaxy.org/user/api_key>, then accepts the key in a masked box. | Exact wrapper/version must be live-visible. |
| Biohub | ESMC embeddings and ESMFold2 | Select Biohub; the dialog opens <https://biohub.ai/console> and accepts the developer token in a masked box. No model package is installed locally. | Refresh provider status or restart the current Godsgate process. |
| NVIDIA NGC | Hosted Boltz-2/OpenFold3 and eligible NIM deployments | Select NVIDIA; the dialog opens <https://org.ngc.nvidia.com/setup/api-keys>, then accepts the one-time key in a masked box. | Accept each model license and enable only endpoints that pass live metadata validation. |
| Modal | Managed workers for models without a stable vendor API | Select Modal and approve automatic setup; no token copying is required. | Each operation stays blocked until its worker metadata says ready and its workload smoke passes. |
| NCBI | Higher E-utilities throughput | Select optional NCBI; the dialog opens My NCBI settings and accepts the key. | Optional; unauthenticated public access remains rate-limited. |
| OpenAlex | Sustained OpenAlex literature retrieval | Select optional OpenAlex; the dialog opens its settings page and accepts the key. | Optional for low-volume requests. |

BioLib was removed from the supported runtime after repeated DeepTMHMM upload
contract failures and an unparseable SignalP result. Protein topology and signal
peptide prediction now fail closed until another verified hosted provider is
implemented. DeepLoc is a managed-gateway operation. AlphaFold 3 also
requires separately granted weights and terms stored in private remote storage;
its weights must never be copied to the Godsgate host.

## Deploy the managed gateway

Modal setup is opt-in and automatic after the user creates a Modal workspace:

```bash
make setup-modal
```

The target uses the committed `requirements-modal.lock` in a dedicated Python
3.12 `.venv-modal`, launches Modal's browser authentication if necessary,
creates or reuses the `prod` environment, deploys the gateway, creates and
scopes a proxy token, and atomically updates `hosted-services.env` with mode
600. Re-running the target reuses that runtime token instead of accumulating
credentials; pass `--rotate-proxy-token` to the underlying `setup-modal`
command only for deliberate rotation. Deployment credentials stay in Modal's
CLI profile and are never copied into Godsgate. A healthy gateway foundation is not enough: undeployed model
workers intentionally report `managed_endpoint_missing`.

## Keep Hermes available

Hermes performs reasoning through a hosted model; the local bridge is only an
authenticated transport process. Select Hermes in Provider Setup to generate
the bridge token, install the user unit using the current checkout and Python
paths, reload `systemd --user`, and enable/start `godsgate-hermes.service`.
If it later fails, ask Hermes to diagnose or repair its own bridge, or inspect
`systemctl --user status godsgate-hermes.service` without placing credentials
in the conversation.

## Verify without submitting a workload

```bash
.venv-hosted/bin/python -m bioagent.cli doctor \
  --config configs/system.toml \
  --env-file "$HOME/.config/godsgate/hosted-services.env" \
  --hosted --json
```

Readiness is split into `configured`, `reachable`, `authenticated`,
`contract_verified`, and `workload_verified`. A missing or rejected credential
is reported as a typed blocker; Godsgate does not fall back to a local process.

The exhaustive, dated status table is in `docs/tool-availability-audit.md`.
Externally blocked features cannot be made ready by code alone: obtain the
listed account/license, deploy the required remote worker, update the protected
file, then ask Hermes to recheck.
