from __future__ import annotations

import unittest

from bioagent.agent.hermes_inference import HermesInferenceClient
from bioagent.config import Settings
from bioagent.research.execution import build_capability_status


class ResearchExecutionTests(unittest.TestCase):
    def test_build_capability_status_uses_hermes_readiness_probe(self) -> None:
        original = HermesInferenceClient.readiness_probe
        try:
            HermesInferenceClient.readiness_probe = lambda self: {"ok": False, "detail": "offline"}
            status = build_capability_status(Settings())
        finally:
            HermesInferenceClient.readiness_probe = original
        self.assertTrue(status["hermes_inference"]["configured"])
        self.assertFalse(status["hermes_inference"]["ready"])


if __name__ == "__main__":
    unittest.main()
