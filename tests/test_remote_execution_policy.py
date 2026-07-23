from __future__ import annotations

import unittest

from bioagent.config import Settings, settings_to_toml
from bioagent.execution_policy import RemoteExecutionRequiredError, require_remote_provider
from bioagent.research.execution import decide_execution_mode
from bioagent.research.planning import build_research_plan


class RemoteExecutionPolicyTests(unittest.TestCase):
    def test_default_execution_policy_is_remote_only(self) -> None:
        settings = Settings()

        self.assertEqual(settings.execution_policy.model_execution, "remote_only")
        self.assertEqual(settings.execution_policy.scientific_tool_execution, "remote_only")
        self.assertFalse(settings.dataset_acquisition.local_bulk_rnaseq_fallback)

    def test_remote_only_policy_survives_toml_serialization(self) -> None:
        payload = settings_to_toml(Settings())

        self.assertIn("[execution_policy]", payload)
        self.assertIn('model_execution = "remote_only"', payload)
        self.assertIn('scientific_tool_execution = "remote_only"', payload)

    def test_remote_only_policy_rejects_local_provider(self) -> None:
        for provider in ("local", "process", "binary"):
            with self.subTest(provider=provider):
                with self.assertRaisesRegex(RemoteExecutionRequiredError, "local provider"):
                    require_remote_provider(provider, operation="predict_complex")

    def test_remote_only_policy_allows_hosted_provider(self) -> None:
        require_remote_provider("biohub", operation="embed_protein_sequence")

    def test_remote_only_sequence_route_fails_closed_without_galaxy(self) -> None:
        topic = "Analyze this protein sequence with BLAST: MKKLLPTAAAGLLLLAAQPAMA"
        settings = Settings()
        settings.blast.remote_mode = "always"

        decision = decide_execution_mode(
            topic,
            build_research_plan(topic),
            settings,
            runtime_options={"pipeline_mode": "always"},
        )

        self.assertEqual(decision["execution_mode"], "blocked")
        self.assertNotIn("local", str(decision["route"]))
        self.assertTrue(
            any("hosted" in item.lower() or "galaxy" in item.lower() for item in decision["required_prerequisites"])
        )


if __name__ == "__main__":
    unittest.main()
