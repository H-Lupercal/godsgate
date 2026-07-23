from __future__ import annotations

import unittest

from bioagent.config import HostedEndpointSettings, ModalGatewaySettings
from bioagent.integrations.hosted_endpoint import HostedEndpointClient, RemoteOperation
from bioagent.integrations.model_service import ModelServiceAuthError, ModelServiceRequestError


class HostedEndpointTests(unittest.TestCase):
    def test_bearer_execute_sends_idempotency_and_parses_object(self) -> None:
        calls: list[dict[str, object]] = []

        def request_json(**kwargs):
            calls.append(kwargs)
            return {"result": "ok"}

        client = HostedEndpointClient(
            HostedEndpointSettings(enabled=True, base_url="https://provider.test"),
            bearer_token="secret-token",
            request_json=request_json,
        )
        result = client.execute(
            RemoteOperation(name="fold", submit_path="/v1/fold"),
            {"sequence": "MKT"},
            request_id="req-1",
        )

        self.assertEqual(result, {"result": "ok"})
        self.assertEqual(calls[0]["headers"]["Authorization"], "Bearer secret-token")
        self.assertEqual(calls[0]["headers"]["Idempotency-Key"], "req-1")
        self.assertEqual(calls[0]["url"], "https://provider.test/v1/fold")

    def test_modal_execute_uses_proxy_headers(self) -> None:
        calls: list[dict[str, object]] = []
        client = HostedEndpointClient(
            ModalGatewaySettings(
                enabled=True,
                base_url="https://gateway.test",
                proxy_token_id="wk-id",
                proxy_token_secret="ws-secret",
            ),
            request_json=lambda **kwargs: calls.append(kwargs) or {"ok": True},
        )

        client.execute(RemoteOperation(name="health", submit_path="/v1/jobs"), {})

        self.assertEqual(calls[0]["headers"]["Modal-Key"], "wk-id")
        self.assertEqual(calls[0]["headers"]["Modal-Secret"], "ws-secret")
        self.assertNotIn("Authorization", calls[0]["headers"])

    def test_missing_credentials_fail_before_network_io(self) -> None:
        calls: list[dict[str, object]] = []
        client = HostedEndpointClient(
            HostedEndpointSettings(enabled=True, base_url="https://provider.test"),
            request_json=lambda **kwargs: calls.append(kwargs) or {},
        )

        with self.assertRaises(ModelServiceAuthError) as caught:
            client.execute(RemoteOperation(name="fold", submit_path="/v1/fold"), {})

        self.assertEqual(caught.exception.blocker, "credential_missing")
        self.assertEqual(calls, [])

    def test_probe_distinguishes_live_auth_from_configuration(self) -> None:
        client = HostedEndpointClient(
            HostedEndpointSettings(enabled=True, base_url="https://provider.test"),
            bearer_token="token",
            request_json=lambda **kwargs: {"status": "ready"},
        )

        readiness = client.probe()

        self.assertTrue(readiness["configured"])
        self.assertTrue(readiness["reachable"])
        self.assertTrue(readiness["authenticated"])
        self.assertTrue(readiness["contract_verified"])
        self.assertTrue(readiness["ready"])

    def test_non_object_response_is_typed_and_secrets_are_redacted(self) -> None:
        def fail(**kwargs):
            raise RuntimeError("provider exposed secret-token")

        client = HostedEndpointClient(
            HostedEndpointSettings(enabled=True, base_url="https://provider.test"),
            bearer_token="secret-token",
            request_json=fail,
        )

        with self.assertRaises(ModelServiceRequestError) as caught:
            client.execute(RemoteOperation(name="fold", submit_path="/v1/fold"), {})

        self.assertNotIn("secret-token", str(caught.exception))
        self.assertIn("[REDACTED]", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
