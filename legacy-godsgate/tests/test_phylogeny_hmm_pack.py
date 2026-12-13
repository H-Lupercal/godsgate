from __future__ import annotations

import importlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bioagent.config import Settings
from bioagent.research import post_run_verification as prv
from bioagent.research.post_run_verification import PostRunVerificationInputs, build_post_run_verification_plan


ALIGNMENT_FASTA = ">a\nMKTAYIAK\n>b\nMKTAYIAK\n>c\nMKTAYVAK\n>d\nMKTAYVAK\n"


def _inputs(**overrides: object) -> PostRunVerificationInputs:
    values: dict[str, object] = {
        "request_text": "Assess whether this protein belongs to a novel homologous family.",
        "intent_contract": {
            "paper_type": "novel_synthesis_preprint",
            "novelty_required": True,
            "should_execute_pipeline": True,
        },
        "readiness_tiers": {
            "answer_ready": False,
            "publication_grade": False,
            "hard_blocking_checks": ["claims_supported"],
            "hard_blocking_reasons": ["claims_supported"],
            "publication_blocking_checks": ["methods_complete"],
            "publication_blocking_reasons": ["sequence_similarity_evidence_missing"],
        },
        "submission_readiness": {},
        "evidence_check": {},
        "novelty_check": {},
        "execution_decision": {},
        "analysis_summary": {
            "mode": "local_pipeline",
            "top_hits": [{"accession": "A"}, {"accession": "B"}, {"accession": "C"}],
            "alignment": {"sequence_count": 4},
            "domains": [],
            "errors": [],
        },
        "execution_summary": {},
        "capability_status": {
            "blast_nt": {"metadata": {"publication_ready": False}},
            "blast_nr": {"metadata": {"publication_ready": False}},
            "remote_blast": {"ready": False},
            "pfam": {"ready": False},
            "alignment": {"ready": True},
            "phylogeny": {"ready": True},
            "profile_hmm": {"ready": True},
        },
        "claims": [{"claim_id": "C-001", "claim": "This protein is homologous to a novel protein family."}],
        "novelty_claims": [],
        "manuscript_text": "",
        "run_dir": None,
    }
    values.update(overrides)
    return PostRunVerificationInputs(**values)  # type: ignore[arg-type]


def _by_check(items: list[dict[str, object]], check: str) -> dict[str, object]:
    for item in items:
        if item.get("check") == check:
            return item
    raise AssertionError(f"{check} not present in {items!r}")


class PhylogenyHmmControllerTests(unittest.TestCase):
    def test_iqtree_controller_parses_tree_and_model(self) -> None:
        module = importlib.import_module("bioagent.integrations.iqtree")
        settings_module = importlib.import_module("bioagent.config")

        def fake_run(command, check, capture_output, text, timeout):
            prefix = Path(command[command.index("--prefix") + 1])
            prefix.with_suffix(".treefile").write_text("(a,b,(c,d));\n", encoding="utf-8")
            prefix.with_suffix(".iqtree").write_text("Best-fit model according to BIC: LG+G4\n", encoding="utf-8")

        with patch("bioagent.integrations.iqtree.shutil.which", return_value="/usr/bin/iqtree3"), patch(
            "bioagent.integrations.iqtree.subprocess.run", side_effect=fake_run
        ):
            controller = module.IqtreeController(settings_module.IqtreeSettings())
            result = controller.run(ALIGNMENT_FASTA)

        self.assertEqual(result.newick, "(a,b,(c,d));")
        self.assertEqual(result.best_model, "LG+G4")
        self.assertEqual(result.n_taxa, 4)
        self.assertTrue(result.support_values_present)

    def test_iqtree_controller_distinguishes_disabled_from_missing_binary(self) -> None:
        module = importlib.import_module("bioagent.integrations.iqtree")
        settings_module = importlib.import_module("bioagent.config")

        with self.assertRaisesRegex(module.IqtreeUnavailableError, "disabled in settings"):
            module.IqtreeController(settings_module.IqtreeSettings(enabled=False)).run(ALIGNMENT_FASTA)

        with patch("bioagent.integrations.iqtree.shutil.which", return_value=None):
            with self.assertRaisesRegex(module.IqtreeUnavailableError, "binary not found in PATH"):
                module.IqtreeController(settings_module.IqtreeSettings()).run(ALIGNMENT_FASTA)

        with patch("bioagent.integrations.iqtree.shutil.which", return_value="/usr/bin/iqtree3"):
            with self.assertRaises(module.IqtreePrerequisiteError):
                module.IqtreeController(settings_module.IqtreeSettings()).run(">a\nAAAA\n>b\nAAAA\n")

    def test_profile_hmm_controller_builds_and_parses_search_hits_without_dead_hmm_path(self) -> None:
        module = importlib.import_module("bioagent.integrations.hmmer_profile")
        settings_module = importlib.import_module("bioagent.config")

        def fake_run(command, check, capture_output, text, timeout):
            if "--tblout" in command:
                tblout = Path(command[command.index("--tblout") + 1])
                tblout.write_text(
                    "target1 - query - 1e-20 75.5 0.0 1e-20 75.5 0.0 1 1 1 1 1 1 1 1 obvious match\n",
                    encoding="utf-8",
                )

        with patch("bioagent.integrations.hmmer_profile.shutil.which", return_value="/usr/bin/tool"), patch(
            "bioagent.integrations.hmmer_profile.subprocess.run", side_effect=fake_run
        ):
            result = module.ProfileHmmController(settings_module.ProfileHmmSettings()).build_and_search(
                ALIGNMENT_FASTA,
                ">target1\nMKTAYIAK\n",
                profile_name="family",
            )

        self.assertIsNone(result.hmm_path)
        self.assertTrue(result.searched)
        self.assertEqual(result.hits[0].target_name, "target1")
        self.assertAlmostEqual(result.hits[0].evalue, 1e-20)
        self.assertEqual(result.hits[0].description, "obvious match")

    def test_parse_tblout_accepts_descriptionless_rows(self) -> None:
        module = importlib.import_module("bioagent.integrations.hmmer_profile")

        with tempfile.TemporaryDirectory() as tempdir:
            tblout = Path(tempdir) / "hits.tblout"
            tblout.write_text(
                "# comment rows are ignored\n"
                "target_no_desc - query - 2e-08 42.0 0.0 2e-08 42.0 0.0 1.0 1 0 0 1 1 1 1\n",
                encoding="utf-8",
            )
            hits = module.parse_tblout(tblout)

        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].target_name, "target_no_desc")
        self.assertIsNone(hits[0].accession)
        self.assertAlmostEqual(hits[0].evalue, 2e-08)
        self.assertAlmostEqual(hits[0].score, 42.0)
        self.assertEqual(hits[0].description, "")

    def test_generax_controller_requires_species_tree_and_mapping_then_parses_outputs(self) -> None:
        module = importlib.import_module("bioagent.integrations.generax")
        settings_module = importlib.import_module("bioagent.config")
        controller = module.GeneraxController(settings_module.GeneraxSettings())

        with self.assertRaisesRegex(module.GeneraxPrerequisiteError, "species_tree_required"):
            controller.reconcile(ALIGNMENT_FASTA, "", {"a": "A"})
        with self.assertRaisesRegex(module.GeneraxPrerequisiteError, "gene_to_species_mapping_required"):
            controller.reconcile(ALIGNMENT_FASTA, "(A,B);", {})

        def fake_run(command, check, capture_output, text, timeout):
            prefix = Path(command[command.index("--prefix") + 1])
            result_dir = prefix / "results" / "family_1"
            result_dir.mkdir(parents=True)
            (result_dir / "geneTree.newick").write_text("(a,b,c);\n", encoding="utf-8")
            (result_dir / "events_reconciliated.xml").write_text(
                "<duplication/><transferBack/><loss/><loss/>",
                encoding="utf-8",
            )

        with patch("bioagent.integrations.generax.shutil.which", return_value="/usr/bin/generax"), patch(
            "bioagent.integrations.generax.subprocess.run", side_effect=fake_run
        ):
            result = controller.reconcile(ALIGNMENT_FASTA, "(A,B,C);", {"a": "A", "b": "B", "c": "C"})

        self.assertEqual(result.reconciled_gene_tree_newick, "(a,b,c);")
        self.assertEqual(result.duplications, 1)
        self.assertEqual(result.transfers, 1)
        self.assertEqual(result.losses, 2)


class PhylogenyHmmCapabilityGateTests(unittest.TestCase):
    def test_settings_load_and_capability_status_include_local_runners(self) -> None:
        execution = importlib.import_module("bioagent.research.execution")

        with patch("bioagent.agent.hermes_inference.HermesInferenceClient.readiness_probe", return_value={"ok": False}), patch(
            "bioagent.research.execution.shutil.which",
            side_effect=lambda name: f"/usr/bin/{name}" if name in {"iqtree3", "hmmbuild", "hmmsearch", "generax"} else None,
        ):
            settings = Settings()
            settings.execution_policy.scientific_tool_execution = "allow_local"
            status = execution.build_capability_status(settings)

        self.assertTrue(status["phylogeny"]["ready"])
        self.assertTrue(status["profile_hmm"]["ready"])
        self.assertTrue(status["reconciliation"]["ready"])

    def test_post_run_gate_makes_phylogeny_and_profile_hmm_feasible_or_completed(self) -> None:
        plan = build_post_run_verification_plan(_inputs())

        self.assertEqual(_by_check(plan["feasible_next_checks"], prv.CHECK_PHYLOGENY)["expected_artifacts"], ["analysis/phylogeny_summary.json"])
        self.assertEqual(_by_check(plan["feasible_next_checks"], prv.CHECK_PROFILEHMM)["expected_artifacts"], ["analysis/profile_hmm_summary.json"])
        self.assertNotIn(prv.CHECK_PHYLOGENY, prv.NO_TOOL_CHECKS)
        self.assertNotIn(prv.CHECK_PROFILEHMM, prv.NO_TOOL_CHECKS)

        with tempfile.TemporaryDirectory() as tempdir:
            analysis = Path(tempdir) / "analysis"
            analysis.mkdir()
            (analysis / "phylogeny_summary.json").write_text("{}", encoding="utf-8")
            (analysis / "profile_hmm_summary.json").write_text("{}", encoding="utf-8")
            completed = build_post_run_verification_plan(_inputs(run_dir=tempdir))

        completed_checks = {item["check"] for item in completed["completed_checks"]}
        self.assertIn(prv.CHECK_PHYLOGENY, completed_checks)
        self.assertIn(prv.CHECK_PROFILEHMM, completed_checks)

    def test_post_run_gate_keeps_unavailable_tools_and_no_tool_checks_honest(self) -> None:
        unavailable = _inputs(
            request_text="Assess whether this protein is a membrane pore-forming homolog with a coiled-coil mechanism.",
            claims=[
                {
                    "claim_id": "C-001",
                    "claim": "This protein is a membrane pore-forming homolog with a coiled-coil mechanism.",
                }
            ],
            capability_status={"phylogeny": {"ready": False}, "profile_hmm": {"ready": False}, "alignment": {"ready": True}},
        )
        plan = build_post_run_verification_plan(unavailable)

        self.assertEqual(_by_check(plan["blocked_checks"], prv.CHECK_PHYLOGENY)["blocked_by"], "phylogeny_tool_unavailable")
        self.assertEqual(_by_check(plan["blocked_checks"], prv.CHECK_PROFILEHMM)["blocked_by"], "profile_hmm_tool_unavailable")
        self.assertEqual(_by_check(plan["blocked_checks"], prv.CHECK_TOPOLOGY)["blocked_by"], "no_local_tool_integration")
        self.assertEqual(_by_check(plan["blocked_checks"], prv.CHECK_COILEDCOIL)["blocked_by"], "no_local_tool_integration")

    def test_tool_manifest_exposes_runner_pack_tools(self) -> None:
        from bioagent.controller import AutonomousBioPipeline
        from bioagent.tools.registry import build_tool_registry

        names = {item["name"] for item in build_tool_registry(AutonomousBioPipeline(Settings())).manifest()}

        self.assertIn("run_phylogeny", names)
        self.assertIn("build_profile_hmm", names)
        self.assertIn("reconcile_gene_tree", names)


if __name__ == "__main__":
    unittest.main()
