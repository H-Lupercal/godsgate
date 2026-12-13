from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from bioagent.cli import _inspect_run, _verify_run
from bioagent.research.post_run_verification import (
    BLOCKER_REMEDIATION,
    build_unblock_plan,
    render_post_run_verification_markdown,
)


class UnblockPlanTests(unittest.TestCase):
    def test_every_known_blocker_has_actionable_remediation(self) -> None:
        for blocker in BLOCKER_REMEDIATION:
            with self.subTest(blocker=blocker):
                plan = {"run_dir": "outputs/run-1", "blocked_checks": [{"check": "fixture", "blocked_by": blocker}]}
                steps = build_unblock_plan(plan, capability_status={})

                self.assertEqual(steps[0]["blocker"], blocker)
                self.assertTrue(steps[0]["category"])
                self.assertTrue(steps[0]["why"])
                self.assertTrue(steps[0]["fix_action"])
                self.assertTrue(steps[0]["rerun_command"])

    def test_no_blockers_yields_empty_unblock_plan(self) -> None:
        self.assertEqual(build_unblock_plan({"blocked_checks": [], "missing_checks": [], "status_reason": []}, {}), [])

    def test_unknown_blocker_gets_generic_review_step(self) -> None:
        steps = build_unblock_plan({"run_dir": "runs/r1", "status_reason": ["custom_new_blocker"]}, {})

        self.assertEqual(steps[0]["blocker"], "custom_new_blocker")
        self.assertEqual(steps[0]["category"], "evidence")
        self.assertIn("Review custom_new_blocker", steps[0]["fix_action"])
        self.assertIn("verify-run runs/r1", steps[0]["rerun_command"])

    def test_capability_matrix_blocker_gets_galaxy_step(self) -> None:
        steps = build_unblock_plan(
            {"run_dir": "runs/r1"},
            {"capability_matrix": {"rows": [{"task": "bulk_rnaseq_count_matrix", "blocker": "live_visible_missing"}]}},
        )

        self.assertEqual(steps[0]["blocker"], "live_visible_missing")
        self.assertEqual(steps[0]["category"], "galaxy")
        self.assertIn("capability-matrix", steps[0]["rerun_command"])

    def test_markdown_renders_shortest_path_section(self) -> None:
        plan = {
            "requested_standard": "preprint_worthy",
            "current_status": "blocked_not_answer_ready",
            "run_kind": "sequence_protein",
            "status_reason": ["sequence_similarity_evidence_missing"],
            "unblock_plan": build_unblock_plan({"run_dir": "runs/r1", "status_reason": ["sequence_similarity_evidence_missing"]}, {}),
            "completed_checks": [],
            "missing_checks": [],
            "feasible_next_checks": [],
            "blocked_checks": [],
            "claim_risk_table": [],
        }

        markdown = render_post_run_verification_markdown(plan)

        self.assertIn("## Shortest path to unblock", markdown)
        self.assertIn("sequence_similarity_evidence_missing", markdown)

    def test_verify_and_inspect_run_surface_unblock_plan(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            run_dir = Path(tempdir)
            _write_blocked_run_fixture(run_dir)

            verified = _verify_run(str(run_dir))
            inspected = _inspect_run(str(run_dir))
            plan_payload = json.loads((run_dir / "analysis" / "post_run_verification_plan.json").read_text(encoding="utf-8"))

        self.assertIn("Shortest path to unblock", verified["summary"])
        self.assertTrue(verified["plan"]["unblock_plan"])
        self.assertTrue(inspected["unblock_plan"])
        self.assertTrue(plan_payload["unblock_plan"])
        self.assertEqual(plan_payload["unblock_plan"][0]["order"], 1)


def _write_blocked_run_fixture(run_dir: Path) -> None:
    (run_dir / "analysis").mkdir(parents=True)
    (run_dir / "quality_checks").mkdir(parents=True)
    (run_dir / "environment").mkdir(parents=True)
    (run_dir / "evidence").mkdir(parents=True)
    (run_dir / "state.json").write_text(json.dumps({"input_value": "ZorA"}), encoding="utf-8")
    (run_dir / "analysis" / "intent_contract.json").write_text(
        json.dumps(
            {
                "paper_type": "novel_synthesis_preprint",
                "novelty_required": True,
                "should_execute_pipeline": True,
                "required_gates": ["claims_supported", "methods_complete", "results_consistent"],
            }
        ),
        encoding="utf-8",
    )
    (run_dir / "analysis" / "pipeline_state.json").write_text(
        json.dumps({"mode": "local_pipeline", "query_input": "ZorA", "top_hits": [], "domains": [], "errors": []}),
        encoding="utf-8",
    )
    (run_dir / "analysis" / "workflow_decisions.json").write_text("{}", encoding="utf-8")
    (run_dir / "analysis" / "execution_summary.json").write_text("{}", encoding="utf-8")
    (run_dir / "environment" / "capability_status.json").write_text(
        json.dumps(
            {
                "blast_nt": {"metadata": {"publication_ready": False, "scientific_quality": "seed"}},
                "blast_nr": {"metadata": {"publication_ready": False, "scientific_quality": "seed"}},
                "remote_blast": {"ready": False},
                "pfam": {"ready": False},
                "alignment": {"ready": False},
            }
        ),
        encoding="utf-8",
    )
    (run_dir / "quality_checks" / "submission_readiness.json").write_text(
        json.dumps(
            {
                "readiness_tiers": {
                    "answer_ready": False,
                    "publication_grade": False,
                    "hard_blocking_checks": ["claims_supported"],
                    "hard_blocking_reasons": ["claims_supported"],
                    "publication_blocking_reasons": [
                        "non_publication_blast_databases",
                        "sequence_similarity_evidence_missing",
                    ],
                }
            }
        ),
        encoding="utf-8",
    )
    (run_dir / "quality_checks" / "evidence_quality.json").write_text("{}", encoding="utf-8")
    (run_dir / "quality_checks" / "novelty_readiness.json").write_text("{}", encoding="utf-8")
    (run_dir / "evidence" / "claims_matrix.json").write_text(
        json.dumps([{"claim_id": "C-001", "claim": "ZorA is a membrane pore-forming antiphage homolog."}]),
        encoding="utf-8",
    )
    (run_dir / "evidence" / "novelty_claims.json").write_text("[]", encoding="utf-8")
    (run_dir / "final_research_paper.md").write_text("# Preprint Readiness Blocked\n", encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
