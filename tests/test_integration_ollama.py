from __future__ import annotations

import unittest

from bioagent.agent.hermes_inference import HermesInferenceClient
from bioagent.config import HermesSettings


class HermesInferenceIntegrationTests(unittest.TestCase):
    def test_hermes_service_readiness_probe_reports_status(self) -> None:
        probe = HermesInferenceClient(HermesSettings()).readiness_probe()
        self.assertIn("ok", probe)
        self.assertEqual(probe["provider"], "hermes")
        self.assertIn("detail", probe)

    def test_hermes_readiness_probe_reports_provider(self) -> None:
        probe = HermesInferenceClient(HermesSettings()).readiness_probe()
        self.assertIn("provider", probe)
        self.assertIn("detail", probe)


if __name__ == "__main__":
    unittest.main()
