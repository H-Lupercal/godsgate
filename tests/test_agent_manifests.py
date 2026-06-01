from __future__ import annotations

import unittest

from bioagent.controller import AutonomousBioPipeline


class AgentManifestTests(unittest.TestCase):
    def test_openclaw_and_hermes_manifests_are_available(self) -> None:
        pipeline = AutonomousBioPipeline.from_config(None)

        openclaw_manifest = pipeline.agent_manifest("openclaw")
        hermes_manifest = pipeline.agent_manifest("hermes")

        self.assertEqual(openclaw_manifest["runtime"], "openclaw")
        self.assertEqual(openclaw_manifest["prompt_file"], "prompts/openclaw_system_prompt.txt")
        self.assertEqual(hermes_manifest["runtime"], "hermes")
        self.assertEqual(hermes_manifest["prompt_file"], "prompts/hermes_system_prompt.txt")

        tool_names = {tool["name"] for tool in hermes_manifest["tools"]}
        self.assertIn("run_blast", tool_names)
        self.assertIn("annotate_domains", tool_names)
        self.assertIn("discover_galaxy_capabilities", tool_names)
        self.assertIn("plan_galaxy_execution", tool_names)
        self.assertIn("validate_galaxy_capability_plan", tool_names)


if __name__ == "__main__":
    unittest.main()
