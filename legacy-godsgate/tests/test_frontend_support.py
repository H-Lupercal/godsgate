from __future__ import annotations

import tempfile
import unittest
from http import HTTPStatus
from pathlib import Path

from bioagent.app.main import (
    _is_loopback_host,
    _request_authorized,
    _require_safe_bind,
    _runtime_options_from_payload,
)
from bioagent.app.store import ResearchRunStore


class FrontendSupportTests(unittest.TestCase):
    def test_frontend_static_assets_are_present_and_wired(self):
        root = Path(__file__).resolve().parents[1]
        page = (root / "frontend" / "index.html").read_text(encoding="utf-8")
        script = (root / "frontend" / "app.js").read_text(encoding="utf-8")

        self.assertIn("Godsgate Research Paper Agent", page)
        self.assertIn('/frontend/styles.css', page)
        self.assertIn('/frontend/app.js', page)
        self.assertIn("New Research Paper Run", page)
        self.assertIn("Hermes is the primary default runtime", page)
        self.assertIn("hosted providers", page)
        self.assertTrue((root / "frontend" / "styles.css").is_file())
        self.assertTrue((root / "frontend" / "app.js").is_file())
        self.assertIn('id="provider-setup-dialog"', page)
        self.assertIn('id="provider-list"', page)
        self.assertIn('id="continue-provider-setup"', page)
        self.assertIn('id="provider-setup-consent"', page)
        self.assertIn('type="password"', script)
        self.assertIn('X-Godsgate-Setup-Token', script)
        self.assertIn('event.key === "Enter"', script)
        self.assertIn('window.open(provider.acquisition_url', script)
        self.assertIn('loadProviderSetup()', script)
        self.assertNotIn("GODSGATE_", page + script)

    def test_run_store_lists_and_reads_research_runs(self):
        with tempfile.TemporaryDirectory() as directory:
            run_dir = Path(directory) / "run-123"
            (run_dir / "quality_checks").mkdir(parents=True)
            (run_dir / "evidence").mkdir(parents=True)
            (run_dir / "manuscript").mkdir(parents=True)
            (run_dir / "state.json").write_text(
                '{"run_id":"run-123","input_value":"topic","started_at":"2026-01-01T00:00:00Z","output_dir":"%s","context":{"research_plan":{"paper_type":"computational_bioinformatics_research_paper"}}}'
                % run_dir,
                encoding="utf-8",
            )
            (run_dir / "final_research_paper.md").write_text("# paper\n", encoding="utf-8")
            (run_dir / "quality_checks" / "final_validation_report.md").write_text("# ok\n", encoding="utf-8")
            (run_dir / "quality_checks" / "unsupported_claims.json").write_text("[]\n", encoding="utf-8")
            (run_dir / "quality_checks" / "evidence_quality.json").write_text('{"passed":false}\n', encoding="utf-8")
            (run_dir / "evidence" / "evidence_graph.json").write_text('{"nodes":[],"edges":[]}\n', encoding="utf-8")
            (run_dir / "manuscript" / "references.json").write_text("[]\n", encoding="utf-8")
            (run_dir / "events.jsonl").write_text('{"event":"paper_compiled"}\n', encoding="utf-8")

            store = ResearchRunStore(directory)
            runs = store.list_runs()
            detail = store.get_run("run-123")

            self.assertEqual(len(runs), 1)
            self.assertTrue(runs[0]["has_paper"])
            self.assertEqual(detail["state"]["run_id"], "run-123")
            self.assertTrue(detail["artifacts"]["evidence_graph"].endswith("evidence_graph.json"))
            self.assertTrue(detail["artifacts"]["unsupported_claims"].endswith("unsupported_claims.json"))
            self.assertTrue(detail["artifacts"]["evidence_quality"].endswith("evidence_quality.json"))
            self.assertEqual(store.get_events("run-123")[0]["event"], "paper_compiled")

    def test_api_runtime_options_map_organism_hint_to_context(self):
        options = _runtime_options_from_payload(
            {
                "topic": "Build a TP53 paper",
                "organism_hint": "Homo sapiens",
                "pipeline_mode": "always",
                "research_mode": "always",
            }
        )

        self.assertEqual(options["context"], "Homo sapiens")
        self.assertEqual(options["pipeline_mode"], "always")
        self.assertEqual(options["research_mode"], "always")

    def test_api_runtime_options_keep_explicit_context_over_organism_hint(self):
        options = _runtime_options_from_payload(
            {
                "topic": "Build a TP53 paper",
                "context": "Use TP53 [Mus musculus]",
                "organism_hint": "Homo sapiens",
            }
        )

        self.assertEqual(options["context"], "Use TP53 [Mus musculus]")

    def test_api_runtime_options_mark_web_origin_server_side(self):
        options = _runtime_options_from_payload(
            {
                "topic": "Build a TP53 paper",
                "_input_origin": "trusted_cli",
            }
        )

        self.assertEqual(options["_input_origin"], "web_api")

    def test_api_bind_requires_token_outside_loopback(self):
        self.assertTrue(_is_loopback_host("127.0.0.1"))
        self.assertTrue(_is_loopback_host("::1"))
        self.assertTrue(_is_loopback_host("localhost"))
        _require_safe_bind("127.0.0.1", "")

        with self.assertRaisesRegex(ValueError, "GODSGATE_API_TOKEN"):
            _require_safe_bind("0.0.0.0", "")

        _require_safe_bind("0.0.0.0", "secret-token")

    def test_api_bearer_authorization_uses_configured_token(self):
        self.assertTrue(_request_authorized("", ""))
        self.assertTrue(_request_authorized("Bearer secret-token", "secret-token"))
        self.assertFalse(_request_authorized("Bearer wrong-token", "secret-token"))
        self.assertFalse(_request_authorized("secret-token", "secret-token"))

    def test_configured_token_protects_v1_handler_routes(self):
        from bioagent.app.main import _make_handler

        handler_cls = _make_handler("configs/system.toml", "configs/workflow.yaml", "secret-token")
        handler = object.__new__(handler_cls)
        handler.path = "/v1/research/runs"
        handler.headers = {}
        captured: dict[str, object] = {}
        handler._write_json = lambda payload, status: captured.update({"payload": payload, "status": status})  # type: ignore[attr-defined]

        handler.do_GET()

        self.assertEqual(captured["status"], HTTPStatus.UNAUTHORIZED)
        self.assertEqual(captured["payload"], {"error": "missing or invalid authorization token"})

    def test_configured_token_does_not_block_static_frontend(self):
        from bioagent.app.main import _make_handler

        handler_cls = _make_handler("configs/system.toml", "configs/workflow.yaml", "secret-token")
        handler = object.__new__(handler_cls)
        handler.path = "/"
        handler.headers = {}
        captured: dict[str, object] = {}
        handler._serve_static_file = lambda path: captured.update({"path": path})  # type: ignore[attr-defined]

        handler.do_GET()

        self.assertTrue(str(captured["path"]).endswith("frontend/index.html"))

    def test_loopback_provider_catalog_issues_nonce_without_secrets(self):
        from bioagent.app.main import _make_handler

        with tempfile.TemporaryDirectory() as directory:
            credential_file = Path(directory) / "hosted.env"
            credential_file.write_text(
                "GODSGATE_BIOHUB_API_TOKEN=never-render-this\n", encoding="utf-8"
            )
            credential_file.chmod(0o600)
            handler_cls = _make_handler(
                "configs/system.toml",
                "configs/workflow.yaml",
                setup_allowed=True,
                credential_file=credential_file,
            )
            handler = object.__new__(handler_cls)
            handler.path = "/v1/setup/providers"
            handler.headers = {}
            captured: dict[str, object] = {}
            handler._write_json = lambda payload, status: captured.update(  # type: ignore[attr-defined]
                {"payload": payload, "status": status}
            )

            handler.do_GET()

        self.assertEqual(captured["status"], HTTPStatus.OK)
        payload = captured["payload"]
        self.assertTrue(payload["setup_token"])  # type: ignore[index]
        self.assertNotIn("never-render-this", repr(payload))

    def test_provider_credential_post_requires_nonce_and_never_echoes_secret(self):
        from bioagent.app.main import _make_handler

        with tempfile.TemporaryDirectory() as directory:
            credential_file = Path(directory) / "hosted.env"
            handler_cls = _make_handler(
                "configs/system.toml",
                "configs/workflow.yaml",
                setup_allowed=True,
                credential_file=credential_file,
            )
            secret = "galaxy-browser-secret"

            denied = object.__new__(handler_cls)
            denied.path = "/v1/setup/providers/galaxy/credential"
            denied.headers = {"content-type": "application/json"}
            denied._read_json = lambda: {"credential": secret}  # type: ignore[attr-defined]
            denied_result: dict[str, object] = {}
            denied._write_json = lambda payload, status: denied_result.update(  # type: ignore[attr-defined]
                {"payload": payload, "status": status}
            )
            denied.do_POST()
            self.assertEqual(denied_result["status"], HTTPStatus.FORBIDDEN)
            self.assertFalse(credential_file.exists())

            allowed = object.__new__(handler_cls)
            allowed.path = "/v1/setup/providers/galaxy/credential"
            allowed.headers = {
                "content-type": "application/json",
                "X-Godsgate-Setup-Token": handler_cls.setup_token,
            }
            allowed._read_json = lambda: {"credential": secret}  # type: ignore[attr-defined]
            allowed_result: dict[str, object] = {}
            allowed._write_json = lambda payload, status: allowed_result.update(  # type: ignore[attr-defined]
                {"payload": payload, "status": status}
            )
            allowed.do_POST()

            self.assertEqual(allowed_result["status"], HTTPStatus.OK)
            self.assertIn(secret, credential_file.read_text(encoding="utf-8"))
            self.assertNotIn(secret, repr(allowed_result["payload"]))

    def test_automatic_setup_endpoint_requires_consent_and_calls_bounded_action(self):
        from bioagent.app.main import _make_handler

        with tempfile.TemporaryDirectory() as directory:
            calls: list[tuple[str, bool]] = []

            def begin(provider: str, *, approved: bool, **_kwargs: object) -> dict[str, str]:
                calls.append((provider, approved))
                return {"provider": provider, "state": "configured"}

            handler_cls = _make_handler(
                "configs/system.toml",
                "configs/workflow.yaml",
                setup_allowed=True,
                credential_file=Path(directory) / "hosted.env",
                provider_setup_action=begin,
            )
            handler = object.__new__(handler_cls)
            handler.path = "/v1/setup/providers/modal/begin"
            handler.headers = {
                "content-type": "application/json",
                "X-Godsgate-Setup-Token": handler_cls.setup_token,
            }
            handler._read_json = lambda: {"approved": True}  # type: ignore[attr-defined]
            captured: dict[str, object] = {}
            handler._write_json = lambda payload, status: captured.update(  # type: ignore[attr-defined]
                {"payload": payload, "status": status}
            )

            handler.do_POST()

        self.assertEqual(calls, [("modal", True)])
        self.assertEqual(captured["status"], HTTPStatus.OK)

    def test_provider_setup_routes_are_disabled_for_non_loopback_bind(self):
        from bioagent.app.main import _make_handler

        handler_cls = _make_handler(
            "configs/system.toml",
            "configs/workflow.yaml",
            setup_allowed=False,
        )
        handler = object.__new__(handler_cls)
        handler.path = "/v1/setup/providers"
        handler.headers = {}
        captured: dict[str, object] = {}
        handler._write_json = lambda payload, status: captured.update(  # type: ignore[attr-defined]
            {"payload": payload, "status": status}
        )

        handler.do_GET()

        self.assertEqual(captured["status"], HTTPStatus.FORBIDDEN)


if __name__ == "__main__":
    unittest.main()
