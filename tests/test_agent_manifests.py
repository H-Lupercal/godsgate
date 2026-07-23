from __future__ import annotations

import unittest
from pathlib import Path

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
        hermes_prompt = hermes_manifest["system_prompt"]
        prompt_file = Path("prompts/hermes_system_prompt.txt").read_text(encoding="utf-8")
        for prompt_text in (hermes_prompt, prompt_file):
            self.assertIn("Before anything else, when Godsgate is run", prompt_text)
            self.assertIn("make Hermes available at http://127.0.0.1:8765", prompt_text)
            self.assertIn("/v1/inference/function", prompt_text)
            self.assertIn("novelty_required defaults false", prompt_text)
            self.assertIn("Preprint, paper, manuscript, or research-paper format requests are not novelty opt-ins", prompt_text)
            self.assertIn("local Provider Setup dialog", prompt_text)
        self.assertLess(hermes_prompt.index("Before anything else"), hermes_prompt.index("Available capabilities"))
        self.assertIn("get_hosted_setup_status", hermes_prompt)
        self.assertIn("repair_hosted_setup", hermes_prompt)
        self.assertIn("Never ask the user to paste", hermes_prompt)
        self.assertNotIn("fully local autonomous", hermes_prompt)
        self.assertNotIn("run local BLAST", hermes_prompt)

        tool_names = {tool["name"] for tool in hermes_manifest["tools"]}
        self.assertIn("run_blast", tool_names)
        self.assertIn("annotate_domains", tool_names)
        self.assertIn("discover_galaxy_capabilities", tool_names)
        self.assertIn("plan_galaxy_execution", tool_names)
        self.assertIn("validate_galaxy_capability_plan", tool_names)
        self.assertIn("list_galaxy_tools", tool_names)
        self.assertIn("validate_galaxy_tool_registry", tool_names)
        self.assertIn("predict_variant_effect", tool_names)
        self.assertIn("repair_hosted_setup", tool_names)

        agents = Path("AGENTS.md").read_text(encoding="utf-8")
        self.assertIn(
            "When adding a credentialed tool or provider, check whether its official auth flow can be automated here",
            agents,
        )


if __name__ == "__main__":
    unittest.main()
