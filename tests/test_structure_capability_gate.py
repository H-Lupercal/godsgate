from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bioagent.config import Settings, settings_to_toml
from bioagent.research.execution import build_capability_status
from bioagent.research import post_run_verification as prv
from bioagent.research.post_run_verification import PostRunVerificationInputs


def _inputs(**overrides: object) -> PostRunVerificationInputs:
    values: dict[str, object] = {
        "request_text": "Assess whether this protein is structurally similar to a known kinase fold.",
        "intent_contract": None,
        "readiness_tiers": {},
        "submission_readiness": {},
        "evidence_check": {},
        "novelty_check": {},
        "execution_decision": {},
        "analysis_summary": {"record": {"identifier": "P1"}},
        "execution_summary": {},
        "capability_status": {"structure_search": {"ready": True}},
        "claims": [],
        "novelty_claims": [],
        "manuscript_text": "",
        "run_dir": None,
    }
    values.update(overrides)
    return PostRunVerificationInputs(**values)  # type: ignore[arg-type]


class StructureCapabilityStatusTests(unittest.TestCase):
    def test_build_capability_status_reports_local_structure_search_and_alphafold(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            db_path = Path(tempdir) / "foldseek-db"
            db_path.write_text("db", encoding="utf-8")
            settings = Settings()
            settings.execution_policy.scientific_tool_execution = "allow_local"
            settings.foldseek.target_database = str(db_path)
            settings.foldseek.remote_mode = "never"

            with patch("bioagent.agent.hermes_inference.HermesInferenceClient.readiness_probe", return_value={"ok": False}), patch(
                "bioagent.research.execution.shutil.which", return_value="/usr/bin/foldseek"
            ):
                status = build_capability_status(settings)

        self.assertTrue(status["structure_search"]["configured"])
        self.assertTrue(status["structure_search"]["ready"])
        self.assertEqual(status["structure_search"]["backend"], "local")
        self.assertEqual(status["structure_search"]["tool"], "Foldseek")
        self.assertTrue(status["alphafold_db"]["ready"])

    def test_build_capability_status_reports_unavailable_or_remote_structure_search(self) -> None:
        settings = Settings()
        settings.execution_policy.scientific_tool_execution = "allow_local"
        settings.foldseek.remote_mode = "never"
        with patch("bioagent.agent.hermes_inference.HermesInferenceClient.readiness_probe", return_value={"ok": False}), patch(
            "bioagent.research.execution.shutil.which", return_value=None
        ):
            unavailable = build_capability_status(settings)

        self.assertFalse(unavailable["structure_search"]["ready"])
        self.assertEqual(unavailable["structure_search"]["backend"], "unavailable")

        settings.foldseek.remote_mode = "fallback"
        with patch("bioagent.agent.hermes_inference.HermesInferenceClient.readiness_probe", return_value={"ok": False}), patch(
            "bioagent.research.execution.shutil.which", return_value=None
        ):
            remote = build_capability_status(settings)

        self.assertTrue(remote["structure_search"]["ready"])
        self.assertEqual(remote["structure_search"]["backend"], "remote")

    def test_settings_round_trip_example_includes_structure_sections(self) -> None:
        settings = Settings.load("configs/system.example.toml")
        rendered = settings_to_toml(settings)

        self.assertTrue(settings.alphafold.enabled)
        self.assertTrue(settings.foldseek.enabled)
        self.assertIn("[alphafold]", rendered)
        self.assertIn("[foldseek]", rendered)


class StructurePostRunGateTests(unittest.TestCase):
    def test_structure_check_is_feasible_blocked_or_completed_with_specific_reasons(self) -> None:
        feasible = prv._classify_check(prv.CHECK_STRUCTURE, _inputs(), set())
        self.assertEqual(feasible["state"], "feasible")
        self.assertEqual(feasible["expected_artifacts"], ["analysis/structure_search_summary.json"])
        self.assertTrue(feasible["inputs_available"])

        blocked_tool = prv._classify_check(
            prv.CHECK_STRUCTURE,
            _inputs(capability_status={"structure_search": {"ready": False}}),
            set(),
        )
        self.assertEqual(blocked_tool["state"], "blocked")
        self.assertEqual(blocked_tool["blocked_by"], "structure_search_tool_unavailable")

        blocked_input = prv._classify_check(
            prv.CHECK_STRUCTURE,
            _inputs(analysis_summary={}, capability_status={"structure_search": {"ready": True}}),
            set(),
        )
        self.assertEqual(blocked_input["state"], "blocked")
        self.assertEqual(blocked_input["blocked_by"], "structure_input_unavailable")
        self.assertFalse(blocked_input["inputs_available"])

        with tempfile.TemporaryDirectory() as tempdir:
            analysis = Path(tempdir) / "analysis"
            analysis.mkdir()
            (analysis / "structure_search_summary.json").write_text("{}", encoding="utf-8")
            completed = prv._classify_check(prv.CHECK_STRUCTURE, _inputs(run_dir=tempdir), set())

        self.assertEqual(completed["state"], "completed")
        self.assertEqual(completed["artifact"], "analysis/structure_search_summary.json")

    def test_structural_claim_category_requires_structure_check_and_allowed_wording(self) -> None:
        categories = prv._detect_categories("X is structurally similar to a known kinase fold")

        self.assertIn("structural_homology", categories)
        self.assertEqual(prv._required_checks_for_categories({"structural_homology"}), {prv.CHECK_STRUCTURE})
        self.assertIn("structural-similarity", prv._allowed_wording({"structural_homology"}, "medium"))

    def test_structure_gate_does_not_change_existing_no_tool_and_conditional_checks(self) -> None:
        no_tool_inputs = _inputs(
            capability_status={
                "structure_search": {"ready": False},
                "phylogeny": {"ready": False},
                "profile_hmm": {"ready": False},
                "alignment": {"ready": True},
            },
            analysis_summary={"top_hits": [{"accession": "A"}, {"accession": "B"}]},
        )

        self.assertIn(prv.CHECK_STRUCTURE, prv.CONDITIONAL_TOOL_CHECKS)
        self.assertNotIn(prv.CHECK_STRUCTURE, prv.NO_TOOL_CHECKS)
        self.assertEqual(
            prv._classify_check(prv.CHECK_TOPOLOGY, no_tool_inputs, set())["blocked_by"],
            "no_local_tool_integration",
        )
        self.assertEqual(
            prv._classify_check(prv.CHECK_COILEDCOIL, no_tool_inputs, set())["blocked_by"],
            "no_local_tool_integration",
        )
        self.assertEqual(
            prv._classify_check(prv.CHECK_PHYLOGENY, no_tool_inputs, set())["blocked_by"],
            "phylogeny_tool_unavailable",
        )
        self.assertEqual(
            prv._classify_check(prv.CHECK_PROFILEHMM, no_tool_inputs, set())["blocked_by"],
            "profile_hmm_tool_unavailable",
        )


if __name__ == "__main__":
    unittest.main()
