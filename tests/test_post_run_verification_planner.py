from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from bioagent.models import PaperValidationReport, SectionDraft
from bioagent.research.post_run_verification import (
    CHECK_ALIGNMENT,
    CHECK_CLAIMVAL,
    CHECK_COILEDCOIL,
    CHECK_DOMAIN,
    CHECK_GALAXY,
    CHECK_PARTNER,
    CHECK_PHYLOGENY,
    CHECK_PROFILEHMM,
    CHECK_SIMILARITY,
    CHECK_SYNTENY,
    CHECK_TOPOLOGY,
    PostRunVerificationInputs,
    build_post_run_verification_plan,
    collect_inputs_from_run_dir,
    render_verification_plan_section,
    write_post_run_verification_outputs,
)
from bioagent.research.intent_contract import ManuscriptIntentContract
from bioagent.pipeline.state import StateStore
from bioagent.workflow.executor import WorkflowContext, WorkflowExecutor


def _seed_blast_status(*, remote_ready: bool = False, pfam_ready: bool = False, alignment_ready: bool = False) -> dict[str, object]:
    seed_metadata = {"publication_ready": False, "scientific_quality": "seed", "is_tiny": True, "looks_like_smoke_test": True}
    return {
        "blast_nt": {"metadata": dict(seed_metadata)},
        "blast_nr": {"metadata": dict(seed_metadata)},
        "remote_blast": {"ready": remote_ready},
        "pfam": {"ready": pfam_ready},
        "alignment": {"ready": alignment_ready},
    }


def _contract(*, paper_type: str = "novel_synthesis_preprint", novelty_required: bool = True) -> dict[str, object]:
    return {
        "paper_type": paper_type,
        "novelty_status": "unknown" if novelty_required else "not_applicable",
        "novelty_required": novelty_required,
        "should_execute_pipeline": True,
        "required_gates": [
            "intent_classification_complete",
            "resolved_evidence_present",
            "claims_supported",
            "citations_valid",
            "methods_complete",
            "results_consistent",
            "limitations_present",
            "reproducibility_complete",
            "style_within_range",
            *(["novelty_supported"] if novelty_required else []),
        ],
    }


def _inputs(**overrides: object) -> PostRunVerificationInputs:
    values: dict[str, object] = {
        "request_text": "Assess whether this protein is a membrane pore-forming antiphage homolog.",
        "intent_contract": _contract(),
        "readiness_tiers": {
            "answer_ready": False,
            "publication_grade": False,
            "hard_blocking_checks": ["claims_supported"],
            "hard_blocking_reasons": ["claims_supported"],
            "publication_blocking_checks": ["methods_complete", "results_consistent"],
            "publication_blocking_reasons": [
                "non_publication_blast_databases",
                "blast_nt",
                "blast_nr",
                "sequence_similarity_evidence_missing",
            ],
            "novelty_blocking_checks": [],
            "novelty_blocking_reasons": [],
            "format_blocking_checks": [],
            "format_blocking_reasons": [],
        },
        "submission_readiness": {},
        "evidence_check": {},
        "novelty_check": {},
        "execution_decision": {},
        "analysis_summary": {"mode": "local_pipeline", "top_hits": [], "domains": [], "errors": []},
        "execution_summary": {},
        "capability_status": _seed_blast_status(),
        "claims": [
            {
                "claim_id": "C-001",
                "claim": "This protein is a membrane pore-forming antiphage homolog in a new protein family.",
            }
        ],
        "novelty_claims": [],
        "manuscript_text": "",
        "run_dir": None,
    }
    values.update(overrides)
    return PostRunVerificationInputs(**values)  # type: ignore[arg-type]


def _checks(items: list[dict[str, object]]) -> set[str]:
    return {str(item.get("check")) for item in items}


def _by_check(items: list[dict[str, object]], check: str) -> dict[str, object]:
    for item in items:
        if item.get("check") == check:
            return item
    raise AssertionError(f"{check} not present in {items!r}")


class PostRunVerificationPlannerTests(unittest.TestCase):
    def test_seed_blast_no_search_yields_missing_similarity(self) -> None:
        plan = build_post_run_verification_plan(_inputs())

        self.assertEqual(plan["current_status"], "exploratory_not_publication_grade")
        self.assertIn(CHECK_SIMILARITY, _checks(plan["missing_checks"]))
        self.assertEqual(_by_check(plan["blocked_checks"], CHECK_SIMILARITY)["blocked_by"], "no_publication_grade_database")
        self.assertIn("local BLAST databases are smoke-test seeds (not publication-grade)", plan["status_reason"])

    def test_membrane_claim_requires_topology_blocked_no_tool(self) -> None:
        plan = build_post_run_verification_plan(_inputs())

        self.assertIn(CHECK_TOPOLOGY, _checks(plan["missing_checks"]))
        self.assertEqual(_by_check(plan["blocked_checks"], CHECK_TOPOLOGY)["blocked_by"], "no_local_tool_integration")
        self.assertIn("TMbed", _by_check(plan["blocked_checks"], CHECK_TOPOLOGY)["candidate_tools"])
        self.assertEqual(plan["claim_risk_table"][0]["risk"], "high")

    def test_coiled_coil_claim_requires_coiled_coil_check(self) -> None:
        plan = build_post_run_verification_plan(
            _inputs(claims=[{"claim_id": "C-002", "claim": "The protein has a coiled-coil structural mechanism."}])
        )

        self.assertIn(CHECK_COILEDCOIL, _checks(plan["missing_checks"]))
        self.assertEqual(_by_check(plan["blocked_checks"], CHECK_COILEDCOIL)["blocked_by"], "no_local_tool_integration")

    def test_pfam_available_makes_domain_feasible(self) -> None:
        plan = build_post_run_verification_plan(_inputs(capability_status=_seed_blast_status(pfam_ready=True)))

        self.assertIn(CHECK_DOMAIN, _checks(plan["feasible_next_checks"]))
        self.assertFalse(_by_check(plan["feasible_next_checks"], CHECK_DOMAIN)["auto_runnable"])

    def test_pfam_unavailable_blocks_domain(self) -> None:
        plan = build_post_run_verification_plan(_inputs(capability_status=_seed_blast_status(pfam_ready=False)))

        self.assertEqual(_by_check(plan["blocked_checks"], CHECK_DOMAIN)["blocked_by"], "pfam_database_unavailable")

    def test_remote_blast_ready_makes_similarity_feasible(self) -> None:
        plan = build_post_run_verification_plan(_inputs(capability_status=_seed_blast_status(remote_ready=True)))

        self.assertIn(CHECK_SIMILARITY, _checks(plan["feasible_next_checks"]))
        self.assertNotIn(CHECK_SIMILARITY, _checks(plan["blocked_checks"]))

    def test_completed_similarity_marks_completed(self) -> None:
        plan = build_post_run_verification_plan(
            _inputs(
                analysis_summary={
                    "mode": "local_pipeline",
                    "top_hits": [{"accession": "WP_1", "description": "real hit", "annotations": {"remote": True}}],
                    "domains": [],
                    "errors": [],
                }
            )
        )

        self.assertIn(CHECK_SIMILARITY, _checks(plan["completed_checks"]))
        self.assertNotIn(CHECK_SIMILARITY, _checks(plan["missing_checks"]))

    def test_alignment_feasible_requires_tool_and_homologs(self) -> None:
        feasible = build_post_run_verification_plan(
            _inputs(
                capability_status=_seed_blast_status(alignment_ready=True),
                analysis_summary={
                    "mode": "local_pipeline",
                    "top_hits": [{"accession": "A"}, {"accession": "B"}],
                    "domains": [],
                    "errors": [],
                },
            )
        )
        blocked = build_post_run_verification_plan(
            _inputs(
                capability_status=_seed_blast_status(alignment_ready=True),
                analysis_summary={"mode": "local_pipeline", "top_hits": [{"accession": "A"}], "domains": [], "errors": []},
            )
        )

        self.assertIn(CHECK_ALIGNMENT, _checks(feasible["feasible_next_checks"]))
        self.assertEqual(_by_check(blocked["blocked_checks"], CHECK_ALIGNMENT)["blocked_by"], "insufficient_homologs")

    def test_publication_grade_run_emits_empty_plan(self) -> None:
        plan = build_post_run_verification_plan(
            _inputs(
                readiness_tiers={"answer_ready": True, "publication_grade": True, "hard_blocking_checks": [], "publication_blocking_reasons": []},
                claims=[],
                request_text="Write a publication-grade evidence report.",
                analysis_summary={},
                capability_status={},
            )
        )

        self.assertEqual(plan["current_status"], "publication_grade")
        self.assertEqual(plan["missing_checks"], [])
        self.assertEqual(plan["feasible_next_checks"], [])
        self.assertEqual(render_verification_plan_section(plan), "")

    def test_planner_never_flips_readiness(self) -> None:
        plan = build_post_run_verification_plan(_inputs())

        for key in ("publication_grade", "preprint_ready", "answer_ready", "submission_ready"):
            self.assertNotIn(key, plan)
        self.assertNotEqual(plan["current_status"], "publication_grade")

    def test_requested_standard_preprint_from_contract(self) -> None:
        preprint = build_post_run_verification_plan(_inputs(intent_contract=_contract(paper_type="novel_synthesis_preprint", novelty_required=True)))
        feasibility = build_post_run_verification_plan(_inputs(intent_contract=_contract(paper_type="feasibility_or_review_plan", novelty_required=False)))

        self.assertEqual(preprint["requested_standard"], "preprint_worthy")
        self.assertEqual(feasibility["requested_standard"], "feasibility_or_review_plan")

    def test_thin_artifacts_degrade_gracefully(self) -> None:
        plan = build_post_run_verification_plan(
            PostRunVerificationInputs(
                request_text="",
                intent_contract=None,
                readiness_tiers={},
                submission_readiness={},
                evidence_check={},
                novelty_check={},
                execution_decision={},
                analysis_summary={},
                execution_summary={},
                capability_status={},
                claims=[],
                novelty_claims=[],
                manuscript_text="",
                run_dir=None,
            )
        )

        self.assertEqual(plan["run_kind"], "unknown")
        self.assertEqual(plan["status_reason"], ["insufficient run artifacts to plan verification"])

    def test_zora_like_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            self._write_fixture(
                run_dir,
                claims=[
                    {
                        "claim_id": "C-001",
                        "claim": "ZorA is a membrane pore-forming antiphage homolog with a coiled-coil region.",
                    },
                    {
                        "claim_id": "C-002",
                        "claim": "ZorA belongs to a defense system operon and may define a new protein family.",
                    },
                ],
            )

            plan = build_post_run_verification_plan(collect_inputs_from_run_dir(run_dir))

        self.assertEqual(plan["current_status"], "exploratory_not_publication_grade")
        self.assertIn("remote similarity search timed out or failed", plan["status_reason"])
        missing = _checks(plan["missing_checks"])
        for check in (
            CHECK_SIMILARITY,
            CHECK_DOMAIN,
            CHECK_TOPOLOGY,
            CHECK_COILEDCOIL,
            CHECK_PROFILEHMM,
            CHECK_PHYLOGENY,
            CHECK_SYNTENY,
            CHECK_PARTNER,
        ):
            self.assertIn(check, missing)
        self.assertEqual(_by_check(plan["blocked_checks"], CHECK_PHYLOGENY)["blocked_by"], "phylogeny_tool_unavailable")
        self.assertEqual(_by_check(plan["blocked_checks"], CHECK_PROFILEHMM)["blocked_by"], "profile_hmm_tool_unavailable")
        self.assertTrue(any(item["risk"] == "high" for item in plan["claim_risk_table"]))

    def test_verify_run_writes_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            self._write_fixture(run_dir)
            plan = build_post_run_verification_plan(collect_inputs_from_run_dir(run_dir))
            paths = write_post_run_verification_outputs(run_dir, plan)

            self.assertTrue(Path(paths["plan_json"]).is_file())
            self.assertTrue(Path(paths["plan_md"]).is_file())
            self.assertTrue(Path(paths["readiness_json"]).is_file())
            reloaded = json.loads(Path(paths["plan_json"]).read_text(encoding="utf-8"))

        self.assertEqual(reloaded["schema_version"], "post_run_verification_plan/v1")

    def test_cli_verify_run_helper_writes_artifacts(self) -> None:
        from bioagent.cli import _verify_run

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            self._write_fixture(run_dir)

            result = _verify_run(str(run_dir))

            self.assertTrue(Path(result["artifacts"]["plan_json"]).is_file())
            self.assertIn("feasible", result["summary"])

    def test_executor_compile_hook_appends_verification_section(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_store = StateStore("ZorA verification test", tmp)
            context = WorkflowContext(
                raw_input="Assess whether ZorA is a membrane pore-forming antiphage homolog.",
                agent_name="hermes",
                workflow=SimpleNamespace(),
                state_store=state_store,
                report_formats=["md"],
            )
            context.intent_contract = ManuscriptIntentContract.from_dict(_contract())
            context.validation_report = PaperValidationReport(
                passed=False,
                checks=[
                    {"name": "claims_supported", "passed": False},
                    {"name": "methods_complete", "passed": False},
                    {"name": "results_consistent", "passed": False},
                ],
                readiness_tiers={
                    "answer_ready": False,
                    "publication_grade": False,
                    "hard_blocking_checks": ["claims_supported"],
                    "hard_blocking_reasons": ["claims_supported"],
                    "publication_blocking_reasons": [
                        "non_publication_blast_databases",
                        "sequence_similarity_evidence_missing",
                    ],
                },
            )
            context.state_store.set_context(
                "evidence_check",
                {
                    "relevant_resolved_source_count": 0,
                    "minimum_relevant_resolved_sources": 3,
                    "placeholder_sources": [],
                    "off_topic_resolved_sources": [],
                    "readiness_blockers": ["placeholder_dominated_evidence"],
                },
            )
            context.analysis = {"mode": "local_pipeline", "top_hits": [], "domains": [], "errors": ["tblastn timed out"]}
            context.capability_status = _seed_blast_status()
            context.execution_decision = {
                "execution_mode": "local_pipeline",
                "branch": "sequence_pipeline_local",
                "pipeline_mode": "always",
                "executable": True,
                "analysis_subtype": "sequence",
            }
            context.claim_check = {"passed": False, "unsupported_claims": [{"claim_id": "C-001"}]}
            context.citation_check = {"passed": False, "unused_citations": [], "incomplete_citations": []}
            context.section_drafts = [SectionDraft(section_name="Limitations", content="Limitations and caution are supported.")]
            executor = WorkflowExecutor(pipeline=SimpleNamespace(), workflow=SimpleNamespace(), agent_name="hermes")

            executor._step_compile_final_paper(context)
            manuscript = Path(context.paper_outputs["markdown"]).read_text(encoding="utf-8")

            self.assertIn("## Verification plan (post-run)", manuscript)
            self.assertTrue((Path(context.state_store.state.output_dir) / "analysis" / "post_run_verification_plan.json").is_file())

    def test_publication_grade_search_completed_path(self) -> None:
        plan = build_post_run_verification_plan(
            _inputs(
                analysis_summary={
                    "mode": "local_pipeline",
                    "top_hits": [],
                    "domains": [],
                    "errors": [],
                    "search_provenance": [
                        {
                            "backend": "ncbi_remote_blast",
                            "completed": True,
                            "database_publication_ready": False,
                        }
                    ],
                }
            )
        )

        self.assertIn(CHECK_SIMILARITY, _checks(plan["completed_checks"]))
        self.assertNotIn(CHECK_SIMILARITY, _checks(plan["missing_checks"]))

    def test_render_verification_plan_section_for_non_empty_plan(self) -> None:
        plan = build_post_run_verification_plan(_inputs())
        section = render_verification_plan_section(plan)

        self.assertTrue(section.startswith("## Verification plan (post-run)"))
        self.assertIn("Blocked checks", section)

    def test_galaxy_reachable_401_is_blocked_not_feasible_or_completed(self) -> None:
        plan = build_post_run_verification_plan(
            _inputs(
                analysis_summary={"mode": "galaxy_pipeline"},
                execution_decision={"route": "galaxy_pipeline", "branch": "nonsequence_pipeline_dynamic_galaxy", "needs_pipeline": True},
                capability_status={
                    "galaxy": {
                        "configured": True,
                        "service_reachable": True,
                        "authenticated": False,
                        "blocker": "auth_required_401",
                        "detail": "Galaxy whoami failed: HTTP 401 Unauthorized",
                    }
                },
                galaxy_jobs=[],
            )
        )

        self.assertIn(CHECK_GALAXY, _checks(plan["missing_checks"]))
        self.assertEqual(_by_check(plan["blocked_checks"], CHECK_GALAXY)["blocked_by"], "auth_required_401")
        self.assertNotIn(CHECK_GALAXY, _checks(plan["completed_checks"]))
        self.assertNotIn(CHECK_GALAXY, _checks(plan["feasible_next_checks"]))
        self.assertIn(
            "Galaxy service was reachable, but no Galaxy work was performed because authentication failed with HTTP 401.",
            plan["status_reason"],
        )

    def test_galaxy_authenticated_without_work_is_feasible(self) -> None:
        plan = build_post_run_verification_plan(
            _inputs(
                analysis_summary={"mode": "galaxy_pipeline"},
                execution_decision={"route": "galaxy_pipeline", "branch": "nonsequence_pipeline_dynamic_galaxy", "needs_pipeline": True},
                capability_status={
                    "galaxy": {
                        "configured": True,
                        "service_reachable": True,
                        "authenticated": True,
                    }
                },
                galaxy_jobs=[],
            )
        )

        self.assertIn(CHECK_GALAXY, _checks(plan["feasible_next_checks"]))
        self.assertFalse(_by_check(plan["feasible_next_checks"], CHECK_GALAXY)["auto_runnable"])

    def test_galaxy_ok_job_with_outputs_is_completed(self) -> None:
        plan = build_post_run_verification_plan(
            _inputs(
                analysis_summary={"mode": "galaxy_pipeline"},
                execution_decision={"route": "galaxy_pipeline", "branch": "nonsequence_pipeline_dynamic_galaxy", "needs_pipeline": True},
                capability_status={
                    "galaxy": {
                        "configured": True,
                        "service_reachable": True,
                        "authenticated": True,
                    }
                },
                galaxy_jobs=[{"state": "ok", "downloaded_outputs": {"result": "/tmp/result.tsv"}}],
            )
        )

        self.assertIn(CHECK_GALAXY, _checks(plan["completed_checks"]))
        self.assertNotIn(CHECK_GALAXY, _checks(plan["missing_checks"]))

    def test_sequence_run_without_galaxy_does_not_require_galaxy_check(self) -> None:
        plan = build_post_run_verification_plan(_inputs())

        self.assertNotIn(CHECK_GALAXY, _checks(plan["completed_checks"]))
        self.assertNotIn(CHECK_GALAXY, _checks(plan["missing_checks"]))
        self.assertNotIn(CHECK_GALAXY, _checks(plan["feasible_next_checks"]))
        self.assertNotIn(CHECK_GALAXY, _checks(plan["blocked_checks"]))

    def _write_fixture(self, run_dir: Path, *, claims: list[dict[str, object]] | None = None) -> None:
        (run_dir / "analysis").mkdir(parents=True)
        (run_dir / "quality_checks").mkdir(parents=True)
        (run_dir / "environment").mkdir(parents=True)
        (run_dir / "evidence").mkdir(parents=True)
        (run_dir / "analysis" / "intent_contract.json").write_text(json.dumps(_contract()), encoding="utf-8")
        (run_dir / "analysis" / "pipeline_state.json").write_text(
            json.dumps(
                {
                    "mode": "local_pipeline",
                    "query_input": "ZorA",
                    "top_hits": [],
                    "domains": [],
                    "errors": ["tblastn returned non-zero exit status 255."],
                }
            ),
            encoding="utf-8",
        )
        (run_dir / "environment" / "capability_status.json").write_text(json.dumps(_seed_blast_status()), encoding="utf-8")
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
        (run_dir / "analysis" / "workflow_decisions.json").write_text("{}", encoding="utf-8")
        (run_dir / "analysis" / "execution_summary.json").write_text("{}", encoding="utf-8")
        (run_dir / "evidence" / "claims_matrix.json").write_text(
            json.dumps(claims or [{"claim_id": "C-001", "claim": "ZorA is a membrane pore-forming antiphage homolog."}]),
            encoding="utf-8",
        )
        (run_dir / "evidence" / "novelty_claims.json").write_text("[]", encoding="utf-8")
        (run_dir / "final_research_paper.md").write_text("# Preprint Readiness Blocked\n", encoding="utf-8")
