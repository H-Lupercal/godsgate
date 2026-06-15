from __future__ import annotations

from io import BytesIO
import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from bioagent.agent.hermes_bridge import _build_prompt, _make_handler, serve_hermes_main
from bioagent.config import HermesSettings, Settings
from bioagent.research.intent_contract import ManuscriptIntentContract


class _BridgeServer:
    def __init__(self, raw_request: bytes):
        self.input = BytesIO(raw_request)
        self.output = BytesIO()

    def makefile(self, mode: str, buffering: int | None = None):
        if "r" in mode:
            return self.input
        return self.output

    def sendall(self, data: bytes) -> None:
        self.output.write(data)

    def close(self) -> None:
        return


def _request(
    settings: HermesSettings,
    method: str,
    path: str,
    payload: dict[str, object] | bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, object]]:
    body = b""
    if isinstance(payload, bytes):
        body = payload
    elif payload is not None:
        body = json.dumps(payload).encode("utf-8")
    header_lines = "".join(f"{key}: {value}\r\n" for key, value in dict(headers or {}).items())
    raw = (
        f"{method} {path} HTTP/1.1\r\n"
        "Host: 127.0.0.1\r\n"
        "Content-Type: application/json\r\n"
        f"{header_lines}"
        f"Content-Length: {len(body)}\r\n"
        "\r\n"
    ).encode("utf-8") + body
    socket = _BridgeServer(raw)
    handler = _make_handler(settings)
    handler(socket, ("127.0.0.1", 0), SimpleNamespace(server_name="test", server_port=0))
    response = socket.output.getvalue()
    head, _, response_body = response.partition(b"\r\n\r\n")
    status = int(head.splitlines()[0].split()[1])
    returned = json.loads(response_body.decode("utf-8")) if response_body else {}
    return status, returned


class HermesBridgeTests(unittest.TestCase):
    def test_health_returns_ok(self) -> None:
        status, payload = _request(HermesSettings(), "GET", "/health")

        self.assertEqual(status, 200)
        self.assertEqual(payload, {"status": "ok", "provider": "hermes"})

    def test_function_inference_invokes_hermes_cli_and_returns_json(self) -> None:
        stdout = (
            'session_id: abc123\n{"hypothesis":"ATPase","confidence":0.72,'
            '"rationale":["hit"],"supporting_terms":["ATPase"],"recommended_next_steps":["validate"]}'
        )

        with patch("bioagent.agent.hermes_bridge.subprocess.run") as run:
            run.return_value = SimpleNamespace(returncode=0, stdout=stdout, stderr="")
            status, payload = _request(
                HermesSettings(hermes_cli_bin="hermes", max_turns=1, command_timeout_seconds=7),
                "POST",
                "/v1/inference/function",
                {
                    "task": "function_inference",
                    "system_prompt": "You are Hermes.",
                    "consensus_terms": ["ATPase"],
                },
            )

        self.assertEqual(status, 200)
        self.assertEqual(payload["hypothesis"], "ATPase")
        command = run.call_args.args[0]
        self.assertEqual(command[:5], ["hermes", "chat", "-Q", "--max-turns", "1"])
        self.assertIn("--accept-hooks", command)
        self.assertNotIn("--yolo", command)
        self.assertNotIn("-m", command)
        self.assertIn("-q", command)
        self.assertEqual(run.call_args.kwargs["timeout"], 7)

    def test_protected_post_requires_bearer_token_when_configured(self) -> None:
        settings = HermesSettings(auth_token="secret-token")

        status, payload = _request(
            settings,
            "POST",
            "/v1/inference/function",
            {"task": "function_inference", "system_prompt": "You are Hermes."},
        )

        self.assertEqual(status, 401)
        self.assertEqual(payload["error"], "missing or invalid authorization token")

    def test_protected_post_rejects_wrong_bearer_token(self) -> None:
        settings = HermesSettings(auth_token="secret-token")

        status, payload = _request(
            settings,
            "POST",
            "/v1/inference/function",
            {"task": "function_inference", "system_prompt": "You are Hermes."},
            headers={"Authorization": "Bearer wrong-token"},
        )

        self.assertEqual(status, 401)
        self.assertEqual(payload["error"], "missing or invalid authorization token")

    def test_protected_post_accepts_configured_bearer_token(self) -> None:
        with patch("bioagent.agent.hermes_bridge.subprocess.run") as run:
            run.return_value = SimpleNamespace(
                returncode=0,
                stdout='{"hypothesis":"ATPase","confidence":0.72,"rationale":[],"supporting_terms":[],"recommended_next_steps":[]}',
                stderr="",
            )
            status, payload = _request(
                HermesSettings(auth_token="secret-token"),
                "POST",
                "/v1/inference/function",
                {"task": "function_inference", "system_prompt": "You are Hermes."},
                headers={"Authorization": "Bearer secret-token"},
            )

        self.assertEqual(status, 200)
        self.assertEqual(payload["hypothesis"], "ATPase")

    def test_hermes_bridge_token_loads_from_environment(self) -> None:
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tempdir:
            config_path = Path(tempdir) / "system.toml"
            config_path.write_text(
                "[hermes]\n"
                "enabled = true\n"
                "base_url = \"http://127.0.0.1:8000\"\n"
                "auth_token = \"\"\n",
                encoding="utf-8",
            )
            original = os.environ.get("GODSGATE_HERMES_BRIDGE_TOKEN")
            os.environ["GODSGATE_HERMES_BRIDGE_TOKEN"] = "env-bridge-token"
            try:
                settings = Settings.load(config_path)
            finally:
                if original is None:
                    os.environ.pop("GODSGATE_HERMES_BRIDGE_TOKEN", None)
                else:
                    os.environ["GODSGATE_HERMES_BRIDGE_TOKEN"] = original

        self.assertEqual(settings.hermes.auth_token, "env-bridge-token")

    def test_non_loopback_serve_requires_auth_token(self) -> None:
        with patch("bioagent.agent.hermes_bridge.Settings.load") as load:
            load.return_value = SimpleNamespace(hermes=HermesSettings(base_url="http://0.0.0.0:8000", auth_token=""))
            with self.assertRaises(SystemExit) as raised:
                serve_hermes_main(["--host", "0.0.0.0", "--config", "configs/system.toml"])

        self.assertEqual(raised.exception.code, "Refusing to expose Hermes bridge without GODSGATE_HERMES_BRIDGE_TOKEN or [hermes].auth_token.")

    def test_non_empty_model_is_passed_to_hermes_cli(self) -> None:
        with patch("bioagent.agent.hermes_bridge.subprocess.run") as run:
            run.return_value = SimpleNamespace(
                returncode=0,
                stdout='{"hypothesis":"ATPase","confidence":0.72,"rationale":[],"supporting_terms":[],"recommended_next_steps":[]}',
                stderr="",
            )
            _request(
                HermesSettings(model="gpt-5.5"),
                "POST",
                "/v1/inference/function",
                {"task": "function_inference", "system_prompt": "You are Hermes."},
            )

        command = run.call_args.args[0]
        self.assertEqual(command[command.index("-m") + 1], "gpt-5.5")

    def test_fenced_output_with_session_prefix_still_parses(self) -> None:
        stdout = (
            'session_id: abc123\n```json\n{"selected_workflow_id":"wf1","confidence":0.8,'
            '"rationale":["match"],"rejected_candidates":[]}\n```'
        )

        with patch("bioagent.agent.hermes_bridge.subprocess.run") as run:
            run.return_value = SimpleNamespace(returncode=0, stdout=stdout, stderr="")
            status, payload = _request(
                HermesSettings(),
                "POST",
                "/v1/inference/function",
                {"task": "workflow_selection", "system_prompt": "You are Hermes."},
            )

        self.assertEqual(status, 200)
        self.assertEqual(payload["selected_workflow_id"], "wf1")

    def test_manuscript_intent_payload_validates_against_contract(self) -> None:
        stdout = json.dumps(
            {
                "paper_type": "literature_review",
                "novelty_status": "established_known_topic",
                "novelty_required": False,
                "should_execute_pipeline": False,
                "required_gates": ["resolved_evidence_present", "claims_supported", "citations_valid"],
                "classification_queries": [],
                "rationale": "Known topic.",
            }
        )

        with patch("bioagent.agent.hermes_bridge.subprocess.run") as run:
            run.return_value = SimpleNamespace(returncode=0, stdout=stdout, stderr="")
            status, payload = _request(
                HermesSettings(),
                "POST",
                "/v1/inference/function",
                {"task": "manuscript_intent_classification", "system_prompt": "You are Hermes."},
            )

        self.assertEqual(status, 200)
        contract = ManuscriptIntentContract.from_payload(payload)
        self.assertEqual(contract.classifier, "hermes")
        self.assertFalse(contract.novelty_required)

    def test_manuscript_intent_bridge_prompt_describes_novelty_opt_in_default(self) -> None:
        prompt = _build_prompt(
            "manuscript_intent_classification",
            {
                "task": "manuscript_intent_classification",
                "system_prompt": "You are Hermes.",
                "topic": "Build a preprint-level synthesis around TP53.",
            },
        )

        self.assertIn("novelty_required defaults false", prompt)
        self.assertIn("Preprint, paper, manuscript, or research-paper format requests are not novelty opt-ins", prompt)

    def test_hermes_nonzero_exit_returns_502(self) -> None:
        with patch("bioagent.agent.hermes_bridge.subprocess.run") as run:
            run.return_value = SimpleNamespace(returncode=1, stdout="", stderr="failed")
            status, payload = _request(
                HermesSettings(),
                "POST",
                "/v1/inference/function",
                {"task": "function_inference", "system_prompt": "You are Hermes."},
            )

        self.assertEqual(status, 502)
        self.assertIn("error", payload)

    def test_garbage_stdout_returns_502(self) -> None:
        with patch("bioagent.agent.hermes_bridge.subprocess.run") as run:
            run.return_value = SimpleNamespace(returncode=0, stdout="not json", stderr="")
            status, payload = _request(
                HermesSettings(),
                "POST",
                "/v1/inference/function",
                {"task": "function_inference", "system_prompt": "You are Hermes."},
            )

        self.assertEqual(status, 502)
        self.assertIn("error", payload)

    def test_unknown_task_returns_400(self) -> None:
        status, payload = _request(
            HermesSettings(),
            "POST",
            "/v1/inference/function",
            {"task": "unknown", "system_prompt": "You are Hermes."},
        )

        self.assertEqual(status, 400)
        self.assertIn("error", payload)

    def test_malformed_body_returns_400(self) -> None:
        status, payload = _request(HermesSettings(), "POST", "/v1/inference/function", b"{")

        self.assertEqual(status, 400)
        self.assertIn("error", payload)

    def test_serve_hermes_cli_is_registered(self) -> None:
        from bioagent.cli import build_parser

        args = build_parser().parse_args(
            ["serve-hermes", "--config", "configs/system.toml", "--host", "127.0.0.1", "--port", "8001"]
        )

        self.assertEqual(args.command, "serve-hermes")
        self.assertEqual(args.config, "configs/system.toml")
        self.assertEqual(args.host, "127.0.0.1")
        self.assertEqual(args.port, 8001)


if __name__ == "__main__":
    unittest.main()
