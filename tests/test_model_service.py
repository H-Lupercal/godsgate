from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from bioagent.integrations.model_service import (
    CapabilityReadiness,
    ModelBlocker,
    ModelLifecycleState,
    ModelServiceAuthError,
    auth_blocker,
    bearer_headers,
    normalize_model_blocker,
    redact_text,
    remote_readiness,
    resolve_credential,
    require_credential,
)


class ModelServiceHelperTests(unittest.TestCase):
    def test_auth_blocker_maps_standard_auth_and_http_states(self) -> None:
        self.assertEqual(auth_blocker(401), "credential_rejected")
        self.assertEqual(auth_blocker(403), "credential_rejected")
        self.assertEqual(auth_blocker(429), "provider_rate_limited")
        self.assertEqual(auth_blocker(None), "provider_unavailable")
        self.assertEqual(auth_blocker(500), "provider_unavailable")
        self.assertEqual(auth_blocker(400), "response_schema_changed")

    def test_historical_blockers_normalize_to_stable_values(self) -> None:
        self.assertEqual(normalize_model_blocker("auth_required"), "credential_missing")
        self.assertEqual(normalize_model_blocker("auth_required_401"), "credential_rejected")
        self.assertEqual(normalize_model_blocker("service_unreachable"), "provider_unavailable")
        self.assertEqual(normalize_model_blocker("http_error_429"), "provider_rate_limited")
        self.assertEqual(normalize_model_blocker("output_invalid"), "output_invalid")

    def test_require_credential_returns_stripped_token_or_auth_blocker(self) -> None:
        self.assertEqual(require_credential("  key  ", service="X", env_var="GODSGATE_X", console_url="https://x"), "key")

        with self.assertRaises(ModelServiceAuthError) as caught:
            require_credential("", service="X", env_var="GODSGATE_X", console_url="https://x")

        self.assertEqual(caught.exception.blocker, "credential_missing")
        self.assertIn("GODSGATE_X", str(caught.exception))
        self.assertIn("https://x", str(caught.exception))

    def test_bearer_headers_and_remote_readiness(self) -> None:
        self.assertEqual(bearer_headers("t")["Authorization"], "Bearer t")
        self.assertEqual(remote_readiness(enabled=False, has_credential=True), (False, "disabled"))
        self.assertEqual(remote_readiness(enabled=True, has_credential=False), (False, "credential_missing"))
        self.assertEqual(remote_readiness(enabled=True, has_credential=True, extra_ready=False), (False, "provider_unavailable"))
        self.assertEqual(remote_readiness(enabled=True, has_credential=True), (True, None))


class ModelServiceContractTests(unittest.TestCase):
    def test_readiness_distinguishes_local_and_live_verification(self) -> None:
        value = CapabilityReadiness.configured_ready(provider="biohub")

        self.assertEqual(value.state, ModelLifecycleState.READY)
        self.assertTrue(value.ready_local)
        self.assertFalse(value.live_verified)
        self.assertTrue(value.configured)
        self.assertFalse(value.reachable)
        self.assertFalse(value.authenticated)
        self.assertFalse(value.contract_verified)
        self.assertFalse(value.to_dict()["ready"])
        self.assertEqual(value.to_dict()["provider"], "biohub")

    def test_live_ready_requires_authenticated_contract_probe(self) -> None:
        value = CapabilityReadiness.live_ready(provider="biohub", backend="esmc")

        self.assertTrue(value.reachable)
        self.assertTrue(value.authenticated)
        self.assertTrue(value.contract_verified)
        self.assertTrue(value.live_verified)
        self.assertTrue(value.to_dict()["ready"])

    def test_credential_precedence_is_godsgate_then_native_then_setting(self) -> None:
        with patch.dict(
            os.environ,
            {"GODSGATE_X": "preferred", "X_TOKEN": "native"},
            clear=False,
        ):
            self.assertEqual(
                resolve_credential("setting", ("GODSGATE_X", "X_TOKEN")),
                "preferred",
            )
        with patch.dict(os.environ, {"X_TOKEN": "native"}, clear=True):
            self.assertEqual(
                resolve_credential("setting", ("GODSGATE_X", "X_TOKEN")),
                "native",
            )
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(
                resolve_credential("setting", ("GODSGATE_X", "X_TOKEN")),
                "setting",
            )

    def test_credential_resolution_accepts_an_explicit_environment(self) -> None:
        self.assertEqual(
            resolve_credential(
                "setting",
                ("GODSGATE_X", "X_TOKEN"),
                environ={"GODSGATE_X": " explicit "},
            ),
            "explicit",
        )

    def test_redaction_removes_each_registered_secret(self) -> None:
        self.assertEqual(
            redact_text(
                "Bearer secret-a and secret-b",
                ("secret-a", "secret-b"),
            ),
            "Bearer [REDACTED] and [REDACTED]",
        )

    def test_blocked_payload_uses_stable_blocker(self) -> None:
        value = CapabilityReadiness.blocked(
            ModelBlocker.SDK_MISSING,
            detail="Install esm.",
            provider="biohub",
        )

        self.assertEqual(value.to_dict()["blocker"], "sdk_missing")


if __name__ == "__main__":
    unittest.main()
