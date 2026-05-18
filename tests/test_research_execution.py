from __future__ import annotations

import unittest

from bioagent.agent.hermes_inference import HermesInferenceClient
from bioagent.config import Settings
from bioagent.research.execution import build_capability_status, decide_execution_mode
from bioagent.research.planning import build_research_plan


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
        self.assertIn("servers", status["galaxy"])

    def test_decide_execution_mode_routes_singlecell_projects_to_singlecell_server(self) -> None:
        topic = "single-cell RNA-seq count matrix marker gene analysis"
        plan = build_research_plan(topic)
        settings = Settings()
        settings.galaxy_servers["singlecell"].enabled = True
        settings.galaxy_servers["singlecell"].api_key = "token"

        decision = decide_execution_mode(
            topic,
            plan,
            settings,
        )

        self.assertEqual(decision["route"], "nonsequence_pipeline")
        self.assertEqual(decision["branch"], "nonsequence_pipeline_singlecell")
        self.assertFalse(decision["executable"])
        self.assertEqual(decision["galaxy_server"], "singlecell")
        self.assertEqual(decision["scientific_goal"], "singlecell")
        self.assertEqual(decision["input_type"], "count_matrix")

    def test_decide_execution_mode_honors_manual_server_override(self) -> None:
        topic = "microbiome taxonomy profiling"
        plan = build_research_plan(topic)
        settings = Settings()
        settings.galaxy_servers["imaging"].enabled = True
        settings.galaxy_servers["imaging"].api_key = "token"

        decision = decide_execution_mode(
            topic,
            plan,
            settings,
            runtime_options={"galaxy_server": "imaging"},
        )

        self.assertEqual(decision["galaxy_server"], "imaging")


if __name__ == "__main__":
    unittest.main()
