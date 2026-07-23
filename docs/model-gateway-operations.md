# Hosted model gateway operations

Godsgate never loads model weights or invokes scientific model binaries on the
client host. Models without a stable vendor-hosted API are deployed as isolated
workers behind the authenticated Modal gateway.

The public contract exposes:

- `GET /v1/health/ready`
- `GET /v1/metadata`
- `POST /v1/jobs`
- `GET /v1/jobs/{job_id}/status`
- `GET /v1/jobs/{job_id}/result`

Modal proxy authentication supplies `Modal-Key` and `Modal-Secret`; Godsgate reads
those from `GODSGATE_MODAL_PROXY_TOKEN_ID` and
`GODSGATE_MODAL_PROXY_TOKEN_SECRET`. Deployment credentials are never accepted by
the runtime configuration.

Requests are bounded JSON objects containing `operation`, optional `request_id`,
and `payload`. Status records retain only identifiers, state, operation, and hashes.
Logs use the same allowlist and never contain biological inputs. Result envelopes
include the operation/model contract version, input hash, and SHA-256 artifact
manifest.

Install deployment dependencies with `make setup-modal`. The repository-owned
worker lifecycle is:

```bash
make deploy-model-workers ENV=dev
make bootstrap-model-workers ENV=dev FAMILIES=lookup \
  GATES=alphamissense-dataset-license
make smoke-model-workers ENV=dev FAMILIES=lookup \
  GATES=alphamissense-dataset-license
```

The AlphaMissense gate acknowledges the stricter CC BY-NC-SA 4.0 notice embedded
in the official prediction file. This differs from the repository README's CC
BY 4.0 wording, so Godsgate fails closed and applies the embedded noncommercial,
attribution, and share-alike terms. The 643 MB prediction table is downloaded,
hashed, and indexed inside Modal; it never transits or resides on the client.

The gateway foundation intentionally reports a worker as unavailable until that
worker image, model license, private storage, and smoke test are installed. An API
deployment by itself does not make a model capability ready.

## Hermes onboarding flow

Hermes calls `get_hosted_setup_status` whenever a requested provider is not
configured. The response contains provider signup URLs, environment-variable
names, and the protected file path; it never contains a credential value. The
user stores credentials in `~/.config/godsgate/hosted-services.env`, says
`credentials updated`, and Hermes rechecks the original capability before
resuming it. Keys must never be pasted into a conversation.

For a persistent user service:

```bash
install -D -m 644 deploy/systemd/godsgate-hermes.service \
  "$HOME/.config/systemd/user/godsgate-hermes.service"
systemctl --user daemon-reload
systemctl --user enable --now godsgate-hermes.service
python3 -m bioagent.cli doctor --hosted --json \
  --env-file "$HOME/.config/godsgate/hosted-services.env"
```
