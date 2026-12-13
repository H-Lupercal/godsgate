from __future__ import annotations

import json
from pathlib import Path
import stat
import subprocess

from bioagent.modal_setup import setup_modal


class FakeRunner:
    def __init__(self, responses: list[subprocess.CompletedProcess[str]]) -> None:
        self.responses = list(responses)
        self.calls: list[tuple[list[str], bool]] = []

    def __call__(
        self, command: list[str], *, interactive: bool = False
    ) -> subprocess.CompletedProcess[str]:
        self.calls.append((list(command), interactive))
        return self.responses.pop(0)


def completed(
    command: str,
    *,
    returncode: int = 0,
    stdout: str = "",
    stderr: str = "",
) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(
        args=[command],
        returncode=returncode,
        stdout=stdout,
        stderr=stderr,
    )


def test_setup_modal_runs_complete_flow_and_writes_protected_runtime_credentials(
    tmp_path: Path,
) -> None:
    credential_file = tmp_path / "godsgate" / "hosted-services.env"
    credential_file.parent.mkdir()
    credential_file.write_text(
        "# existing credentials\nGODSGATE_NGC_API_KEY=keep-existing\n",
        encoding="utf-8",
    )
    credential_file.chmod(0o600)
    token_secret = "ws-sensitive-runtime-secret"
    runner = FakeRunner(
        [
            completed("token info", stdout="Authenticated\n"),
            completed("environment list", stdout=json.dumps([{"name": "prod"}])),
            completed(
                "deploy",
                stdout=(
                    "Created web function "
                    "https://example--godsgate-model-gateway-api.modal.run\n"
                ),
            ),
            completed(
                "proxy create",
                stdout=json.dumps(
                    {"Modal-Key": "wk-runtime-id", "Modal-Secret": token_secret}
                ),
            ),
            completed("proxy allow"),
        ]
    )

    result = setup_modal(
        credential_file=credential_file,
        modal_bin="/opt/godsgate/modal",
        environment="prod",
        runner=runner,
    )

    assert result == {
        "status": "configured",
        "environment": "prod",
        "gateway_url": "https://example--godsgate-model-gateway-api.modal.run",
        "credential_file": str(credential_file),
        "workers_ready": False,
    }
    assert [call[0][1:] for call in runner.calls] == [
        ["token", "info"],
        ["environment", "list", "--json"],
        [
            "deploy",
            "-m",
            "services.model_gateway.modal_app",
            "--env",
            "prod",
            "--strategy",
            "rolling",
        ],
        ["workspace", "proxy-tokens", "create", "--json"],
        ["workspace", "proxy-tokens", "allow", "wk-runtime-id", "prod"],
    ]
    payload = credential_file.read_text(encoding="utf-8")
    assert "GODSGATE_NGC_API_KEY=keep-existing" in payload
    assert (
        "GODSGATE_MODAL_GATEWAY_URL="
        "https://example--godsgate-model-gateway-api.modal.run"
    ) in payload
    assert "GODSGATE_MODAL_PROXY_TOKEN_ID=wk-runtime-id" in payload
    assert f"GODSGATE_MODAL_PROXY_TOKEN_SECRET={token_secret}" in payload
    assert stat.S_IMODE(credential_file.stat().st_mode) == 0o600
    assert token_secret not in repr(result)


def test_setup_modal_authenticates_interactively_and_creates_missing_environment(
    tmp_path: Path,
) -> None:
    runner = FakeRunner(
        [
            completed("token info", returncode=1, stderr="not authenticated"),
            completed("token new"),
            completed("token info", stdout="Authenticated\n"),
            completed("environment list", stdout="[]"),
            completed("environment create"),
            completed(
                "deploy",
                stdout="https://example--godsgate-model-gateway-api.modal.run\n",
            ),
            completed(
                "proxy create",
                stdout=json.dumps(
                    {"token_id": "wk-new", "token_secret": "ws-new"}
                ),
            ),
            completed("proxy allow"),
        ]
    )

    setup_modal(
        credential_file=tmp_path / "hosted-services.env",
        modal_bin="modal",
        runner=runner,
    )

    assert runner.calls[1] == (["modal", "token", "new", "--verify"], True)
    assert (["modal", "environment", "create", "prod"], False) in runner.calls


def test_setup_modal_replaces_existing_modal_values_without_duplicates(
    tmp_path: Path,
) -> None:
    credential_file = tmp_path / "hosted-services.env"
    credential_file.write_text(
        "GODSGATE_MODAL_GATEWAY_URL=https://old.modal.run\n"
        "GODSGATE_MODAL_PROXY_TOKEN_ID=wk-old\n"
        "GODSGATE_MODAL_PROXY_TOKEN_SECRET=ws-old\n",
        encoding="utf-8",
    )
    credential_file.chmod(0o600)
    runner = FakeRunner(
        [
            completed("token info"),
            completed("environment list", stdout='[{"name":"prod"}]'),
            completed("deploy", stdout="https://new--gateway.modal.run\n"),
            completed(
                "proxy create",
                stdout='{"token_id":"wk-new","token_secret":"ws-new"}',
            ),
            completed("proxy allow"),
        ]
    )

    setup_modal(
        credential_file=credential_file,
        runner=runner,
        rotate_proxy_token=True,
    )

    payload = credential_file.read_text(encoding="utf-8")
    assert payload.count("GODSGATE_MODAL_GATEWAY_URL=") == 1
    assert payload.count("GODSGATE_MODAL_PROXY_TOKEN_ID=") == 1
    assert payload.count("GODSGATE_MODAL_PROXY_TOKEN_SECRET=") == 1
    assert "old.modal.run" not in payload
    assert "wk-old" not in payload
    assert "ws-old" not in payload


def test_setup_modal_accepts_workspace_wide_proxy_tokens(tmp_path: Path) -> None:
    runner = FakeRunner(
        [
            completed("token info"),
            completed("environment list", stdout='[{"name":"prod"}]'),
            completed("deploy", stdout="https://workspace--gateway.modal.run\n"),
            completed(
                "proxy create",
                stdout='{"Modal-Key":"wk-wide","Modal-Secret":"ws-wide"}',
            ),
            completed(
                "proxy allow",
                returncode=1,
                stderr="Token is not environment-scoped",
            ),
        ]
    )

    result = setup_modal(
        credential_file=tmp_path / "hosted-services.env",
        runner=runner,
    )

    assert result["status"] == "configured"


def test_setup_modal_reuses_existing_runtime_token_by_default(tmp_path: Path) -> None:
    credential_file = tmp_path / "hosted-services.env"
    credential_file.write_text(
        "GODSGATE_MODAL_GATEWAY_URL=https://old.modal.run\n"
        "GODSGATE_MODAL_PROXY_TOKEN_ID=wk-existing\n"
        "GODSGATE_MODAL_PROXY_TOKEN_SECRET=ws-existing\n",
        encoding="utf-8",
    )
    credential_file.chmod(0o600)
    runner = FakeRunner(
        [
            completed("token info"),
            completed("environment list", stdout='[{"name":"prod"}]'),
            completed("deploy", stdout="https://current--gateway.modal.run\n"),
        ]
    )

    result = setup_modal(credential_file=credential_file, runner=runner)

    assert result["status"] == "configured"
    assert len(runner.calls) == 3
    payload = credential_file.read_text(encoding="utf-8")
    assert "GODSGATE_MODAL_GATEWAY_URL=https://current--gateway.modal.run" in payload
    assert "GODSGATE_MODAL_PROXY_TOKEN_ID=wk-existing" in payload
    assert "GODSGATE_MODAL_PROXY_TOKEN_SECRET=ws-existing" in payload
