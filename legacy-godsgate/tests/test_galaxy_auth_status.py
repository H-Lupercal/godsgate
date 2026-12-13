from __future__ import annotations

import io
import unittest
import urllib.error
from unittest.mock import patch

from bioagent.config import GalaxyServerSettings
from bioagent.integrations.galaxy import (
    GalaxyClient,
    GalaxyIntegrationError,
    _HttpGalaxyBackend,
    classify_galaxy_execution_status,
    galaxy_status_message,
    galaxy_work_executed,
)


class _FakeBackend:
    def __init__(
        self,
        *,
        version_payload: dict[str, object] | None = None,
        version_exc: Exception | None = None,
        whoami_payload: dict[str, object] | None = None,
        whoami_exc: Exception | None = None,
    ) -> None:
        self.version_payload = version_payload or {"version": "26.1"}
        self.version_exc = version_exc
        self.whoami_payload = whoami_payload or {}
        self.whoami_exc = whoami_exc
        self.version_calls = 0
        self.whoami_calls = 0

    def version(self, timeout: float = 60.0) -> dict[str, object]:
        self.version_calls += 1
        if self.version_exc is not None:
            raise self.version_exc
        return self.version_payload

    def whoami(self, timeout: float = 60.0) -> dict[str, object]:
        self.whoami_calls += 1
        if self.whoami_exc is not None:
            raise self.whoami_exc
        return self.whoami_payload


class GalaxyAuthStatusTests(unittest.TestCase):
    def test_authenticated_probe_blocks_reachable_401(self) -> None:
        client = GalaxyClient(GalaxyServerSettings(enabled=True, api_key="token"), server_name="base")
        client._backend = _FakeBackend(whoami_exc=GalaxyIntegrationError("Galaxy whoami failed: HTTP 401 Unauthorized", status_code=401))

        probe = client.authenticated_probe(timeout=0.1)

        self.assertTrue(probe["service_reachable"])
        self.assertFalse(probe["authenticated"])
        self.assertEqual(probe["status_code"], 401)
        self.assertEqual(probe["blocker"], "auth_required_401")

    def test_authenticated_probe_reports_service_unreachable(self) -> None:
        client = GalaxyClient(GalaxyServerSettings(enabled=True, api_key="token"), server_name="base")
        client._backend = _FakeBackend(version_exc=GalaxyIntegrationError("Galaxy request failed: offline"))

        probe = client.authenticated_probe(timeout=0.1)

        self.assertFalse(probe["service_reachable"])
        self.assertFalse(probe["authenticated"])
        self.assertEqual(probe["blocker"], "service_unreachable")

    def test_authenticated_probe_accepts_identity(self) -> None:
        client = GalaxyClient(GalaxyServerSettings(enabled=True, api_key="token"), server_name="base")
        client._backend = _FakeBackend(whoami_payload={"id": "u1", "username": "x"})

        probe = client.authenticated_probe(timeout=0.1)

        self.assertTrue(probe["service_reachable"])
        self.assertTrue(probe["authenticated"])
        self.assertIsNone(probe["blocker"])
        self.assertIn("x", probe["detail"])

    def test_authenticated_probe_blocks_inactive_account_for_execution(self) -> None:
        client = GalaxyClient(GalaxyServerSettings(enabled=True, api_key="token"), server_name="base")
        client._backend = _FakeBackend(whoami_payload={"id": "u1", "username": "x", "active": False})

        probe = client.authenticated_probe(timeout=0.1)
        status = classify_galaxy_execution_status(probe, [])

        self.assertTrue(probe["service_reachable"])
        self.assertTrue(probe["authenticated"])
        self.assertEqual(probe["blocker"], "account_activation_required_403")
        self.assertEqual(status["status"], "blocked")
        self.assertEqual(status["blocker"], "account_activation_required_403")
        self.assertIn("account must be activated", status["message"])

    def test_authenticated_probe_missing_key_does_not_call_whoami(self) -> None:
        client = GalaxyClient(GalaxyServerSettings(enabled=True, api_key=""), server_name="base")
        backend = _FakeBackend()
        client._backend = backend

        probe = client.authenticated_probe(timeout=0.1)

        self.assertTrue(probe["service_reachable"])
        self.assertFalse(probe["authenticated"])
        self.assertEqual(probe["blocker"], "api_key_missing")
        self.assertEqual(backend.whoami_calls, 0)

    def test_http_backend_preserves_http_status_code(self) -> None:
        backend = _HttpGalaxyBackend(GalaxyServerSettings(enabled=True, api_key="bad"))
        error = urllib.error.HTTPError(
            url="https://usegalaxy.org/api/whoami",
            code=401,
            msg="Unauthorized",
            hdrs={},
            fp=io.BytesIO(b"Unauthorized"),
        )

        with patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaises(GalaxyIntegrationError) as caught:
                backend._request_json("/api/whoami")

        self.assertEqual(caught.exception.status_code, 401)

    def test_galaxy_work_executed_requires_ok_state_and_downloaded_outputs(self) -> None:
        self.assertTrue(galaxy_work_executed([{"state": "ok", "downloaded_outputs": {"result": "/tmp/result.tsv"}}]))
        self.assertFalse(galaxy_work_executed([{"state": "queued", "downloaded_outputs": {"result": "/tmp/result.tsv"}}]))
        self.assertFalse(galaxy_work_executed([{"state": "ok", "downloaded_outputs": {}}]))

    def test_classify_status_blocks_reachable_401_without_work(self) -> None:
        status = classify_galaxy_execution_status(
            {
                "service_reachable": True,
                "authenticated": False,
                "status_code": 401,
                "blocker": "auth_required_401",
                "detail": "Galaxy whoami failed: HTTP 401 Unauthorized",
            },
            [],
        )

        self.assertEqual(
            {
                "service_reachable": True,
                "authenticated": False,
                "work_executed": False,
                "status": "blocked",
                "blocker": "auth_required_401",
            },
            {key: status[key] for key in ("service_reachable", "authenticated", "work_executed", "status", "blocker")},
        )
        self.assertEqual(
            status["message"],
            "Galaxy service was reachable, but no Galaxy work was performed because authentication failed with HTTP 401.",
        )

    def test_classify_status_completed_requires_authenticated_ok_job_outputs(self) -> None:
        status = classify_galaxy_execution_status(
            {"service_reachable": True, "authenticated": True},
            [{"state": "ok", "downloaded_outputs": {"result": "/tmp/result.tsv"}}],
        )

        self.assertEqual(status["status"], "completed")
        self.assertTrue(status["work_executed"])

    def test_classify_status_ready_when_authenticated_without_work(self) -> None:
        status = classify_galaxy_execution_status({"service_reachable": True, "authenticated": True}, [])

        self.assertEqual(status["status"], "ready")
        self.assertFalse(status["work_executed"])

    def test_classify_status_handles_old_artifacts(self) -> None:
        completed = classify_galaxy_execution_status({}, [{"state": "ok", "downloaded_outputs": {"result": "/tmp/result.tsv"}}])
        unknown = classify_galaxy_execution_status({}, [])

        self.assertEqual(completed["status"], "completed")
        self.assertEqual(unknown["status"], "blocked")
        self.assertEqual(unknown["blocker"], "galaxy_status_unknown")

    def test_galaxy_status_message_401_exact_wording(self) -> None:
        message = galaxy_status_message({"status": "blocked", "blocker": "auth_required_401", "detail": "HTTP 401"})

        self.assertEqual(
            message,
            "Galaxy service was reachable, but no Galaxy work was performed because authentication failed with HTTP 401.",
        )


if __name__ == "__main__":
    unittest.main()
