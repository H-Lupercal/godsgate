from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from bioagent.onboarding import doctor_report, initialize_workspace, quickstart_guide


class OnboardingTests(unittest.TestCase):
    def test_init_creates_config_and_directories(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            config_path = Path(tempdir) / "configs" / "system.toml"
            result = initialize_workspace(config_path, agent_name="hermes")

            self.assertTrue(result["created"])
            self.assertTrue(config_path.exists())
            self.assertEqual(result["default_agent"], "hermes")
            self.assertTrue(Path(tempdir, "configs").exists())

    def test_doctor_and_quickstart_return_structured_guidance(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            config_path = Path(tempdir) / "configs" / "system.toml"
            initialize_workspace(config_path, agent_name="openclaw")

            doctor = doctor_report(config_path)
            quickstart = quickstart_guide(config_path, agent_name="openclaw")

            self.assertIn("environment", doctor)
            self.assertIn("workflow", doctor)
            self.assertIn("suggested_commands", quickstart)
            self.assertEqual(quickstart["agent"], "openclaw")


if __name__ == "__main__":
    unittest.main()
