from __future__ import annotations

import unittest

from bioagent.integrations.model_service import (
    ModelServiceAuthError,
    auth_blocker,
    bearer_headers,
    remote_readiness,
    require_credential,
)


class ModelServiceHelperTests(unittest.TestCase):
    def test_auth_blocker_maps_standard_auth_and_http_states(self) -> None:
        self.assertEqual(auth_blocker(401), "auth_required_401")
        self.assertEqual(auth_blocker(403), "auth_required_403")
        self.assertEqual(auth_blocker(None), "service_unreachable")
        self.assertEqual(auth_blocker(500), "http_error_500")

    def test_require_credential_returns_stripped_token_or_auth_blocker(self) -> None:
        self.assertEqual(require_credential("  key  ", service="X", env_var="GODSGATE_X", console_url="https://x"), "key")

        with self.assertRaises(ModelServiceAuthError) as caught:
            require_credential("", service="X", env_var="GODSGATE_X", console_url="https://x")

        self.assertEqual(caught.exception.blocker, "auth_required")
        self.assertIn("GODSGATE_X", str(caught.exception))
        self.assertIn("https://x", str(caught.exception))

    def test_bearer_headers_and_remote_readiness(self) -> None:
        self.assertEqual(bearer_headers("t")["Authorization"], "Bearer t")
        self.assertEqual(remote_readiness(enabled=False, has_credential=True), (False, "disabled"))
        self.assertEqual(remote_readiness(enabled=True, has_credential=False), (False, "auth_required"))
        self.assertEqual(remote_readiness(enabled=True, has_credential=True, extra_ready=False), (False, "service_unconfigured"))
        self.assertEqual(remote_readiness(enabled=True, has_credential=True), (True, None))


if __name__ == "__main__":
    unittest.main()
