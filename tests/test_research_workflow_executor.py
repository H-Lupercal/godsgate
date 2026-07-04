from __future__ import annotations

from pathlib import Path
import json
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from bioagent.config import AlignmentSettings, BlastSettings, DomainSettings, PipelineSettings, RetrievalSettings, Settings
from bioagent.controller import AutonomousBioPipeline
from bioagent.databases.schemas import EvidenceBundle
from bioagent.integrations.galaxy import GalaxyIntegrationError, GalaxyWorkflowReviewRequired
from bioagent.models import BlastHit, PaperValidationReport, SequenceRecord, SequenceType, SourceRecord
from bioagent.provenance import build_api_launch_context, build_cli_launch_context
from bioagent.research.intent_contract import ManuscriptIntentContract
from bioagent.workflow.executor import WorkflowContext, WorkflowExecutor, _readiness_and_novelty_section, _update_execution_summary_with_validation


class ResearchWorkflowExecutorTests(unittest.TestCase):
    def _install_online_intent_contract(
        self,
        pipeline: AutonomousBioPipeline,
        *,
        should_execute_pipeline: bool = False,
        novelty_required: bool = False,
    ) -> ManuscriptIntentContract:
        required_gates = [
            "resolved_evidence_present",
            "claims_supported",
            "citations_valid",
            "methods_complete",
            "limitations_present",
            "reproducibility_complete",
            "style_within_range",
        ]
        if should_execute_pipeline:
            required_gates.insert(4, "results_consistent")
        if novelty_required:
            required_gates.append("novelty_supported")
        contract = ManuscriptIntentContract.from_payload(
            {
                "paper_type": "novel_synthesis_preprint" if novelty_required else ("analysis_report" if should_execute_pipeline else "literature_review"),
                "novelty_status": "unknown" if novelty_required else "established_known_topic",
                "novelty_required": novelty_required,
                "should_execute_pipeline": should_execute_pipeline,
                "required_gates": required_gates,
                "classification_queries": [],
                "rationale": "Test fixture representing an online Hermes intent classification.",
            }
        )
        pipeline.inference.hermes.classify_manuscript_intent = lambda **kwargs: contract
        return contract

    def _resolved_source(self, source_id: str, *, source_type: str, provider: str) -> SourceRecord:
        return SourceRecord(
            source_id=source_id,
            url=f"https://example.org/{source_id}",
            title=f"{provider} evidence for APOE epsilon 4 Alzheimer disease risk",
            authors=[provider],
            year=2026,
            source_type=source_type,
            trust_score=0.95,
            citation=f"{provider} evidence record.",
            notes="Resolved evidence record for workflow testing.",
            source_tier="Tier 1",
            provider=provider,
            database_name=provider,
            evidence_level="curated" if source_type == "database" else "metadata",
            normalized_query="APOE epsilon 4 Alzheimer disease risk",
            retrieved_at="2026-01-01T00:00:00Z",
            version="current",
            metadata={"evidence_quality": "resolved", "resolution_status": "resolved", "abstract": "APOE epsilon 4 is associated with Alzheimer disease risk."},
        )

    def _assert_readiness_artifacts_are_consistent(self, output_dir: Path) -> None:
        execution_summary = json.loads((output_dir / "analysis" / "execution_summary.json").read_text(encoding="utf-8"))
        submission_readiness = json.loads((output_dir / "quality_checks" / "submission_readiness.json").read_text(encoding="utf-8"))
        manuscript = (output_dir / "final_research_paper.md").read_text(encoding="utf-8")

        blocked_paper = manuscript.startswith("# Preprint Readiness Blocked")
        submission_ready = bool(submission_readiness["submission_ready"])
        answer_ready = bool(execution_summary.get("answer_ready", submission_ready))
        publication_grade = bool(execution_summary.get("publication_grade", execution_summary["preprint_ready"]))
        preprint_ready = bool(execution_summary["preprint_ready"])

        self.assertEqual(blocked_paper, not submission_ready)
        self.assertEqual(preprint_ready, publication_grade)
        if submission_ready:
            self.assertTrue(answer_ready)
        if preprint_ready:
            self.assertEqual(execution_summary.get("blocking_issues", []), [])
            self.assertFalse(blocked_paper)

    def test_deterministic_contract_treats_preprint_as_answer_format_not_novelty(self) -> None:
        executor = WorkflowExecutor(pipeline=SimpleNamespace(), workflow=SimpleNamespace(), agent_name="hermes")
        context = WorkflowContext(
            raw_input="Build a preprint-level synthesis around TP53, metabolic stress, ferroptosis, and tumor suppression.",
            agent_name="hermes",
            workflow=SimpleNamespace(),
            state_store=SimpleNamespace(),
            runtime_options={"pipeline_mode": "always"},
            intent_profile={"work_mode": "research_and_pipeline", "pipeline_mode": "always"},
        )

        contract = executor._deterministic_intent_contract(context)

        self.assertEqual(contract.paper_type, "analysis_report")
        self.assertFalse(contract.novelty_required)
        self.assertEqual(contract.novelty_status, "not_applicable")
        self.assertTrue(contract.should_execute_pipeline)
        self.assertIn("results_consistent", contract.required_gates)
        self.assertNotIn("novelty_supported", contract.required_gates)

    def test_hermes_contract_without_explicit_novelty_is_answer_first_normalized(self) -> None:
        hermes_contract = ManuscriptIntentContract.from_payload(
            {
                "paper_type": "novel_synthesis_preprint",
                "novelty_status": "unknown",
                "novelty_required": True,
                "should_execute_pipeline": True,
                "required_gates": [
                    "resolved_evidence_present",
                    "claims_supported",
                    "citations_valid",
                    "methods_complete",
                    "results_consistent",
                    "limitations_present",
                    "reproducibility_complete",
                    "style_within_range",
                    "novelty_supported",
                ],
                "classification_queries": [],
                "rationale": "Hermes over-read preprint format as a novelty request.",
            }
        )
        hermes = SimpleNamespace(classify_manuscript_intent=lambda **kwargs: hermes_contract)
        executor = WorkflowExecutor(
            pipeline=SimpleNamespace(inference=SimpleNamespace(hermes=hermes)),
            workflow=SimpleNamespace(),
            agent_name="hermes",
        )
        context = WorkflowContext(
            raw_input="Build a preprint-level synthesis around TP53, metabolic stress, ferroptosis, and tumor suppression.",
            agent_name="hermes",
            workflow=SimpleNamespace(),
            state_store=SimpleNamespace(),
            runtime_options={"pipeline_mode": "always"},
            intent_profile={"primary_output": "paper", "work_mode": "research_and_pipeline", "pipeline_mode": "always"},
        )

        contract = executor._resolve_manuscript_intent_contract(context)

        self.assertEqual(contract.classifier, "hermes")
        self.assertEqual(contract.paper_type, "analysis_report")
        self.assertFalse(contract.novelty_required)
        self.assertEqual(contract.novelty_status, "not_applicable")
        self.assertIn("results_consistent", contract.required_gates)
        self.assertNotIn("novelty_supported", contract.required_gates)

    def test_remote_blast_hits_do_not_inherit_local_seed_database_warning(self) -> None:
        executor = WorkflowExecutor(pipeline=SimpleNamespace(), workflow=SimpleNamespace(), agent_name="hermes")
        remote_hit = BlastHit(
            accession="REMOTE1",
            description="remote NCBI BLAST hit",
            organism="Example organism",
            identity=92.0,
            coverage=88.0,
            evalue=1e-40,
            bitscore=220.0,
            source_program="blastp",
            annotations={"execution_backend": "ncbi_remote_blast", "remote": True},
        )
        context = WorkflowContext(
            raw_input="MKTAYIAKQ",
            agent_name="hermes",
            workflow=SimpleNamespace(),
            state_store=SimpleNamespace(),
            analysis={"ranked_hits": [remote_hit]},
            homology={"hits": [remote_hit], "relaxed_hits": []},
            capability_status={
                "remote_blast": {"configured": True, "ready": True, "mode": "fallback"},
                "blast_nt": {"configured": True, "ready": True, "metadata": {"scientific_quality": "seed", "looks_like_smoke_test": True}},
                "blast_nr": {"configured": True, "ready": True, "metadata": {"scientific_quality": "seed", "looks_like_smoke_test": True}},
            },
        )

        quality = executor._blast_environment_quality(context)

        self.assertFalse(quality["smoke_test_environment"])
        self.assertFalse(quality["tiny_blast_databases"])

    def test_hit_analysis_preserves_search_provenance_in_analysis_state(self) -> None:
        executor = WorkflowExecutor(pipeline=SimpleNamespace(), workflow=SimpleNamespace(), agent_name="hermes")
        stored_context: dict[str, object] = {}
        provenance = [
            {
                "program": "blastp",
                "database": "nr",
                "backend": "ncbi_remote_blast",
                "database_publication_ready": False,
                "completed": True,
                "hit_count": 0,
                "error": None,
            }
        ]
        context = WorkflowContext(
            raw_input="MKTAYIAKQ",
            agent_name="hermes",
            workflow=SimpleNamespace(),
            state_store=SimpleNamespace(set_context=lambda key, value: stored_context.update({key: value})),
            homology={"hits": [], "relaxed_hits": [], "search_provenance": provenance},
        )

        result = executor._step_hit_analysis(context)

        self.assertEqual(result["top_hits"], 0)
        self.assertEqual(context.analysis["search_provenance"], provenance)
        self.assertEqual(stored_context["analysis"]["search_provenance"], provenance)

    def test_identity_environment_warning_is_settings_level_not_sequence_only(self) -> None:
        settings = Settings()
        settings.retrieval.email = "you@example.com"
        executor = WorkflowExecutor(pipeline=SimpleNamespace(settings=settings), workflow=SimpleNamespace(), agent_name="hermes")
        context = WorkflowContext(
            raw_input="APOE literature review",
            agent_name="hermes",
            workflow=SimpleNamespace(),
            state_store=SimpleNamespace(),
            evidence_quality={},
        )

        warnings = executor._build_environment_warnings(context)

        self.assertEqual([item["code"] for item in warnings], ["ncbi_contact_missing"])

    def test_cli_launch_context_sanitizes_sensitive_argv(self) -> None:
        context = build_cli_launch_context(
            argv=[
                "python3",
                "-m",
                "bioagent.cli",
                "research-paper",
                "APOE literature",
                "--config",
                "configs/system.toml",
                "--galaxy-api-key",
                "SECRET_TOKEN",
                "--password=SECRET_PASSWORD",
            ],
            cwd="/repo",
            command_name="research-paper",
            config_path="configs/system.toml",
            workflow_path="configs/hermes_research_paper_workflow.yaml",
            agent="hermes",
        )

        self.assertEqual(context["source"], "cli")
        self.assertEqual(context["argv"][8], "***")
        self.assertIn("--password=***", context["argv"])
        self.assertNotIn("SECRET_TOKEN", context["command"])
        self.assertNotIn("SECRET_PASSWORD", context["command"])
        self.assertEqual(context["config_path"], "configs/system.toml")

    def test_api_launch_context_records_endpoint_without_shell_argv(self) -> None:
        context = build_api_launch_context(
            endpoint="/v1/research/runs",
            runtime_options={"pipeline_mode": "always", "galaxy_api_key": "SECRET_TOKEN"},
            config_path="configs/system.toml",
            workflow_path="configs/hermes_research_paper_workflow.yaml",
            agent="hermes",
        )

        self.assertEqual(context["source"], "api")
        self.assertEqual(context["endpoint"], "/v1/research/runs")
        self.assertNotIn("argv", context)
        self.assertEqual(context["runtime_options"]["pipeline_mode"], "always")
        self.assertEqual(context["runtime_options"]["galaxy_api_key"], "***")

    def test_readiness_section_renders_publication_and_scoped_novelty_labels(self) -> None:
        context = SimpleNamespace(
            validation_report=PaperValidationReport(
                passed=True,
                checks=[],
                score={},
                summary="answer ready; publication grade not established",
                readiness_tiers={
                    "answer_ready": True,
                    "publication_grade": False,
                    "preprint_ready": False,
                    "novelty_assessed": "not_established_publication_grade",
                    "publication_blocking_checks": ["resolved_evidence_present"],
                    "publication_blocking_reasons": ["minimum_relevant_resolved_sources"],
                    "novelty_blocking_checks": ["novelty_supported"],
                    "novelty_blocking_reasons": ["synthesis_novelty_claim_missing"],
                    "novelty_requirements_to_establish": [
                        "Attach a synthesis_novelty claim whose supporting_sources are all resolved evidence records."
                    ],
                },
            ),
            state_store=SimpleNamespace(
                state=SimpleNamespace(
                    context={
                        "evidence_check": {
                            "relevant_resolved_source_count": 1,
                            "minimum_relevant_resolved_sources": 3,
                            "readiness_blockers": ["minimum_relevant_resolved_sources"],
                        }
                    }
                )
            ),
            evidence_state={
                "search_space_limited": True,
                "database_scope": {
                    "scientific_quality": "curated_panel",
                    "record_count": 3,
                    "publication_ready": False,
                    "label": "curated_panel (3 records, not publication-ready)",
                },
            },
            execution_decision={"execution_mode": "literature_only", "branch": "literature_only"},
            novelty_check={"readiness_blockers": ["synthesis_novelty_claim_missing"]},
        )

        section = _readiness_and_novelty_section(context, "LITERATURE_ONLY")

        self.assertEqual(section.section_name, "Readiness")
        self.assertIn("## Readiness & novelty", section.content)
        self.assertIn("- Answer ready: `true`", section.content)
        self.assertIn("- Publication grade: `false`", section.content)
        self.assertIn("- Preprint ready: `false`", section.content)
        self.assertIn("- Novelty: `not_established_publication_grade`", section.content)
        self.assertIn("minimum_relevant_resolved_sources", section.content)
        self.assertIn("synthesis_novelty_claim_missing", section.content)
        self.assertIn("To establish publication-grade novelty:", section.content)
        self.assertIn("Attach a synthesis_novelty claim whose supporting_sources are all resolved evidence records.", section.content)
        self.assertIn("curated_panel (3 records, not publication-ready)", section.content)
        self.assertIn("not a publication-grade novelty claim", section.content)

    def test_research_paper_workflow_generates_core_artifacts_without_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            settings = Settings(
                pipeline=PipelineSettings(output_root=tempdir, workflow_root="configs", default_agent="hermes"),
                retrieval=RetrievalSettings(enabled=False, remote_fallback=False),
                blast=BlastSettings(enabled=False),
                domains=DomainSettings(enabled=False),
                alignment=AlignmentSettings(enabled=False),
            )
            pipeline = AutonomousBioPipeline(settings)
            self._install_online_intent_contract(pipeline, should_execute_pipeline=True)
            launch_context = {
                "source": "cli",
                "argv": ["python3", "-m", "bioagent.cli", "research-paper", "Tomato root RNA-seq evidence synthesis"],
                "command": "python3 -m bioagent.cli research-paper 'Tomato root RNA-seq evidence synthesis'",
                "cwd": tempdir,
                "command_name": "research-paper",
                "config_path": "configs/system.toml",
                "workflow_path": "configs/hermes_research_paper_workflow.yaml",
                "agent": "hermes",
                "timestamp": "2026-06-13T00:00:00Z",
            }

            result = pipeline.run(
                "Tomato root RNA-seq evidence synthesis",
                agent_name="hermes",
                workflow_path="configs/hermes_research_paper_workflow.yaml",
                runtime_options={"include_repo_export": False, "target_length": "short", "pipeline_mode": "always", "research_mode": "always"},
                launch_context=launch_context,
            )

            output_dir = Path(result["state"].output_dir)
            state = json.loads((output_dir / "state.json").read_text(encoding="utf-8"))
            memory_snapshot = json.loads((output_dir / "memory_snapshot.json").read_text(encoding="utf-8"))
            run_manifest = json.loads((output_dir / "provenance" / "run_manifest.json").read_text(encoding="utf-8"))

            self.assertEqual(state["context"]["launch_context"], launch_context)
            self.assertEqual(memory_snapshot["launch_context"], launch_context)
            self.assertEqual(run_manifest["launch_context"], launch_context)
            self.assertTrue((output_dir / "final_research_paper.md").is_file())
            self.assertTrue((output_dir / "evidence" / "sources.json").is_file())
            self.assertTrue((output_dir / "evidence" / "query_plan.json").is_file())
            self.assertTrue((output_dir / "evidence" / "database_raw_results.json").is_file())
            self.assertTrue((output_dir / "evidence" / "claims_matrix.json").is_file())
            self.assertTrue((output_dir / "evidence" / "citation_map.json").is_file())
            self.assertTrue((output_dir / "evidence" / "evidence_graph.json").is_file())
            self.assertTrue((output_dir / "evidence" / "contradictions.json").is_file())
            self.assertTrue((output_dir / "evidence" / "novelty_claims.json").is_file())
            self.assertTrue((output_dir / "quality_checks" / "final_validation_report.md").is_file())
            self.assertTrue((output_dir / "quality_checks" / "unsupported_claims.json").is_file())
            self.assertTrue((output_dir / "quality_checks" / "citation_errors.json").is_file())
            self.assertTrue((output_dir / "quality_checks" / "evidence_quality.json").is_file())
            self.assertTrue((output_dir / "quality_checks" / "novelty_readiness.json").is_file())
            self.assertTrue((output_dir / "quality_checks" / "reproducibility_check.json").is_file())
            self.assertTrue((output_dir / "quality_checks" / "submission_readiness.json").is_file())
            self.assertTrue((output_dir / "analysis" / "workflow_decisions.json").is_file())
            self.assertTrue((output_dir / "analysis" / "evidence_contract.json").is_file())
            self.assertTrue((output_dir / "analysis" / "execution_summary.json").is_file())
            self.assertTrue((output_dir / "environment" / "capability_status.json").is_file())
            execution_summary = json.loads((output_dir / "analysis" / "execution_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(execution_summary["pipeline_mode"], "always")
            self.assertEqual(execution_summary["research_mode"], "always")
            self.assertTrue(execution_summary["user_controlled"])
            self.assertEqual(execution_summary["pipeline_run_status"], "PIPELINE_BLOCKED")
            events = (output_dir / "events.jsonl").read_text(encoding="utf-8")
            self.assertIn("research_plan_created", events)
            self.assertIn("paper_compiled", events)
            evidence_quality = json.loads((output_dir / "quality_checks" / "evidence_quality.json").read_text(encoding="utf-8"))
            submission_readiness = json.loads((output_dir / "quality_checks" / "submission_readiness.json").read_text(encoding="utf-8"))
            manuscript = (output_dir / "final_research_paper.md").read_text(encoding="utf-8")
            evidence_passed = bool(evidence_quality["passed"])
            publication_blocking_checks = set(submission_readiness["publication_blocking_checks"])
            if evidence_passed:
                self.assertNotIn("resolved_evidence_present", publication_blocking_checks)
            else:
                evidence_blockers = set(evidence_quality.get("readiness_blockers", []))
                self.assertIn("resolved_evidence_present", publication_blocking_checks)
                self.assertTrue(
                    evidence_blockers - {"source_topic_facets_missing"},
                    "Evidence may still fail for honest guards, but not solely because placeholder sources carry facet-missing diagnostics.",
                )
                if "source_topic_facets_missing" in evidence_blockers:
                    self.assertFalse(evidence_quality.get("covered_evidence_roles", []))
            execution_summary = json.loads((output_dir / "analysis" / "execution_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(execution_summary["result_mode"], "validation_blocked")
            self.assertIn("pipeline_blocked_missing_prerequisites", execution_summary["blocking_issues"])
            self.assertIn("validation_blocking_reasons", execution_summary)
            self.assertFalse(submission_readiness["submission_ready"])
            self.assertIn("Preprint readiness blocked", manuscript)
            self.assertIn("Run status: PIPELINE_BLOCKED", manuscript)
            self._assert_readiness_artifacts_are_consistent(output_dir)
            self.assertNotIn("Required evidence:", manuscript)
            self.assertNotIn("Citations routed to this section:", manuscript)
            self.assertNotIn("supports a structured manuscript output", manuscript)

    def test_research_paper_workflow_uses_hermes_literature_review_contract_without_novelty_block(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            settings = Settings(
                pipeline=PipelineSettings(output_root=tempdir, workflow_root="configs", default_agent="hermes"),
                retrieval=RetrievalSettings(enabled=False, remote_fallback=False),
                blast=BlastSettings(enabled=False),
                domains=DomainSettings(enabled=False),
                alignment=AlignmentSettings(enabled=False),
            )
            pipeline = AutonomousBioPipeline(settings)
            contract = ManuscriptIntentContract.from_payload(
                {
                    "paper_type": "literature_review",
                    "novelty_status": "established_known_topic",
                    "novelty_required": False,
                    "should_execute_pipeline": False,
                    "required_gates": [
                        "resolved_evidence_present",
                        "claims_supported",
                        "citations_valid",
                        "methods_complete",
                        "limitations_present",
                        "reproducibility_complete",
                        "style_within_range",
                    ],
                    "rationale": "APOE epsilon 4 Alzheimer disease risk is an established literature/database review topic.",
                }
            )
            pipeline.inference.hermes.classify_manuscript_intent = lambda **kwargs: contract
            literature_sources = [
                self._resolved_source("L-pubmed-1", source_type="paper", provider="PubMed"),
                self._resolved_source("L-europepmc-1", source_type="paper", provider="Europe PMC"),
            ]
            database_sources = [
                self._resolved_source("D-clinvar-1", source_type="database", provider="ClinVar"),
                self._resolved_source("D-clingen-1", source_type="database", provider="ClinGen"),
            ]

            def _verified_citations(citations, **kwargs):
                return [
                    {
                        "source_id": citation.source_id,
                        "doi": citation.doi or f"fixture:{citation.source_id}",
                        "status": "verified",
                        "resolved_title": None,
                        "title_similarity": 1.0,
                        "detail": "test_fixture_verified",
                    }
                    for citation in citations
                ]

            with patch("bioagent.workflow.executor.build_literature_sources", return_value=literature_sources), patch(
                "bioagent.workflow.executor.build_database_evidence_bundle",
                return_value=EvidenceBundle(task_context={}, source_records=database_sources, raw_results=[{"provider": "ClinVar"}]),
            ), patch(
                "bioagent.workflow.executor.verify_citations",
                side_effect=_verified_citations,
            ):
                result = pipeline.run(
                    "Find resolved literature and database evidence for whether APOE epsilon 4 genotype modifies Alzheimer disease risk, and generate a cited computational research paper.",
                    agent_name="hermes",
                    workflow_path="configs/hermes_research_paper_workflow.yaml",
                    runtime_options={"include_repo_export": False, "target_length": "short", "pipeline_mode": "never", "research_mode": "always", "paper_format": "md"},
                )

            output_dir = Path(result["state"].output_dir)
            intent_contract = json.loads((output_dir / "analysis" / "intent_contract.json").read_text(encoding="utf-8"))
            evidence_contract = json.loads((output_dir / "analysis" / "evidence_contract.json").read_text(encoding="utf-8"))
            submission_readiness = json.loads((output_dir / "quality_checks" / "submission_readiness.json").read_text(encoding="utf-8"))
            citation_errors = json.loads((output_dir / "quality_checks" / "citation_errors.json").read_text(encoding="utf-8"))
            manuscript = (output_dir / "final_research_paper.md").read_text(encoding="utf-8")

            self.assertEqual(intent_contract["paper_type"], "literature_review")
            self.assertFalse(intent_contract["novelty_required"])
            self.assertIn("apoe", evidence_contract["required_terms"])
            self.assertIn("alzheimer", evidence_contract["required_terms"])
            self.assertTrue((output_dir / "analysis" / "intent_classification_evidence.json").is_file())
            self.assertTrue(citation_errors)
            self.assertTrue(all(item["status"] == "verified" for item in citation_errors))
            self.assertTrue(submission_readiness["submission_ready"])
            self.assertNotIn("novelty_supported", submission_readiness.get("blocking_checks", []))
            self.assertFalse(manuscript.startswith("# Preprint Readiness Blocked"))
            self.assertIn("## Readiness & novelty", manuscript)
            self.assertIn("- Answer ready: `true`", manuscript)
            self.assertIn("- Publication grade:", manuscript)
            self._assert_readiness_artifacts_are_consistent(output_dir)

    def test_paper_workflow_blocks_with_hermes_required_reason_when_intent_classification_unavailable(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            settings = Settings(
                pipeline=PipelineSettings(output_root=tempdir, workflow_root="configs", default_agent="hermes"),
                retrieval=RetrievalSettings(enabled=False, remote_fallback=False),
                blast=BlastSettings(enabled=False),
                domains=DomainSettings(enabled=False),
                alignment=AlignmentSettings(enabled=False),
            )
            pipeline = AutonomousBioPipeline(settings)
            pipeline.inference.hermes.classify_manuscript_intent = lambda **kwargs: None

            result = pipeline.run(
                "Find resolved literature and database evidence for whether APOE epsilon 4 genotype modifies Alzheimer disease risk, and generate a cited computational research paper.",
                agent_name="hermes",
                workflow_path="configs/hermes_research_paper_workflow.yaml",
                runtime_options={"include_repo_export": False, "target_length": "short", "pipeline_mode": "never", "research_mode": "always", "paper_format": "md"},
            )

            output_dir = Path(result["state"].output_dir)
            intent_contract = json.loads((output_dir / "analysis" / "intent_contract.json").read_text(encoding="utf-8"))
            submission_readiness = json.loads((output_dir / "quality_checks" / "submission_readiness.json").read_text(encoding="utf-8"))
            execution_summary = json.loads((output_dir / "analysis" / "execution_summary.json").read_text(encoding="utf-8"))

            self.assertEqual(intent_contract["classification_status"], "unavailable")
            self.assertEqual(intent_contract["required_gates"], ["intent_classification_complete"])
            self.assertIn("hermes_required_unavailable", intent_contract["blocking_issues"])
            self.assertFalse(submission_readiness["submission_ready"])
            self.assertEqual(submission_readiness.get("blocking_checks"), ["intent_classification_complete"])
            self.assertIn("hermes_required_unavailable", execution_summary.get("blocking_issues", []))
            self.assertNotIn("methods_complete", submission_readiness.get("blocking_checks", []))
            self.assertNotIn("pipeline_blocked_missing_prerequisites", execution_summary.get("blocking_issues", []))

    def test_paper_workflow_blocks_with_invalid_hermes_intent_contract_reason(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            settings = Settings(
                pipeline=PipelineSettings(output_root=tempdir, workflow_root="configs", default_agent="hermes"),
                retrieval=RetrievalSettings(enabled=False, remote_fallback=False),
                blast=BlastSettings(enabled=False),
                domains=DomainSettings(enabled=False),
                alignment=AlignmentSettings(enabled=False),
            )
            pipeline = AutonomousBioPipeline(settings)
            pipeline.inference.hermes.classify_manuscript_intent = lambda **kwargs: ManuscriptIntentContract.invalid(
                ["paper_type is required"],
                raw_payload={"novelty_required": False},
            )

            result = pipeline.run(
                "Find resolved literature and database evidence for whether APOE epsilon 4 genotype modifies Alzheimer disease risk, and generate a cited computational research paper.",
                agent_name="hermes",
                workflow_path="configs/hermes_research_paper_workflow.yaml",
                runtime_options={"include_repo_export": False, "target_length": "short", "pipeline_mode": "never", "research_mode": "always", "paper_format": "md"},
            )

            output_dir = Path(result["state"].output_dir)
            intent_contract = json.loads((output_dir / "analysis" / "intent_contract.json").read_text(encoding="utf-8"))
            submission_readiness = json.loads((output_dir / "quality_checks" / "submission_readiness.json").read_text(encoding="utf-8"))

            self.assertEqual(intent_contract["classification_status"], "invalid")
            self.assertEqual(intent_contract["required_gates"], ["intent_classification_complete"])
            self.assertIn("hermes_intent_classification_invalid", intent_contract["blocking_issues"])
            self.assertFalse(submission_readiness["submission_ready"])
            self.assertEqual(submission_readiness.get("blocking_checks"), ["intent_classification_complete"])
            self.assertIn("hermes_intent_classification_invalid", submission_readiness.get("blocking_reasons", []))

    def test_sequence_paper_workflow_does_not_use_deterministic_intent_when_hermes_unavailable(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            settings = Settings(
                pipeline=PipelineSettings(output_root=tempdir, workflow_root="configs", default_agent="hermes"),
                retrieval=RetrievalSettings(enabled=False, remote_fallback=False),
                blast=BlastSettings(enabled=False),
                domains=DomainSettings(enabled=False),
                alignment=AlignmentSettings(enabled=False),
            )
            pipeline = AutonomousBioPipeline(settings)
            pipeline.inference.hermes.classify_manuscript_intent = lambda **kwargs: None

            result = pipeline.run(
                "MKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQ generate a cited research paper.",
                agent_name="hermes",
                workflow_path="configs/hermes_research_paper_workflow.yaml",
                runtime_options={"include_repo_export": False, "target_length": "short", "pipeline_mode": "always", "research_mode": "always", "paper_format": "md"},
            )

            output_dir = Path(result["state"].output_dir)
            intent_contract = json.loads((output_dir / "analysis" / "intent_contract.json").read_text(encoding="utf-8"))
            submission_readiness = json.loads((output_dir / "quality_checks" / "submission_readiness.json").read_text(encoding="utf-8"))

            self.assertEqual(intent_contract["classification_status"], "unavailable")
            self.assertNotEqual(intent_contract["classifier"], "godsgate_deterministic")
            self.assertEqual(submission_readiness.get("blocking_checks"), ["intent_classification_complete"])

    def test_research_paper_workflow_invokes_pipeline_for_sequence_like_input(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            settings = Settings(
                pipeline=PipelineSettings(output_root=tempdir, workflow_root="configs", default_agent="hermes"),
                retrieval=RetrievalSettings(enabled=False, remote_fallback=False),
                blast=BlastSettings(enabled=False),
                domains=DomainSettings(enabled=False),
                alignment=AlignmentSettings(enabled=False),
            )
            pipeline = AutonomousBioPipeline(settings)
            self._install_online_intent_contract(pipeline, should_execute_pipeline=True)
            pipeline.retrieval.resolve = lambda parsed, strategy=None, sources=None: SequenceRecord(
                identifier="TESTSEQ",
                sequence="MKTAYIAKQ",
                sequence_type=SequenceType.PROTEIN,
                organism="unknown",
                source="input",
                annotations={},
                metadata={},
            )
            pipeline.run_blast = lambda sequence, sequence_type=None, program=None: []
            pipeline.annotate_domains = lambda sequence, descriptions=None: []

            result = pipeline.run(
                "MKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQ",
                agent_name="hermes",
                workflow_path="configs/hermes_research_paper_workflow.yaml",
            )

            output_dir = Path(result["state"].output_dir)
            pipeline_state = json.loads((output_dir / "analysis" / "pipeline_state.json").read_text(encoding="utf-8"))
            submission_readiness = json.loads((output_dir / "quality_checks" / "submission_readiness.json").read_text(encoding="utf-8"))
            self.assertFalse(pipeline_state.get("skipped", False))
            self.assertEqual(pipeline_state.get("mode"), "local_pipeline")
            self.assertIn("results_consistent", submission_readiness.get("publication_blocking_checks", []))
            self.assertIn("sequence_similarity_evidence_missing", submission_readiness.get("publication_blocking_reasons", []))

    def test_research_paper_missing_organism_hint_blocks_instead_of_crashing(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            settings = Settings(
                pipeline=PipelineSettings(output_root=tempdir, workflow_root="configs", default_agent="hermes"),
                retrieval=RetrievalSettings(enabled=False, remote_fallback=False),
                blast=BlastSettings(enabled=False),
                domains=DomainSettings(enabled=False),
                alignment=AlignmentSettings(enabled=False),
            )
            pipeline = AutonomousBioPipeline(settings)
            self._install_online_intent_contract(pipeline, should_execute_pipeline=True, novelty_required=True)

            result = pipeline.run(
                "Build a preprint-level synthesis around TP53, metabolic stress, ferroptosis, and p53-dependent tumor suppression.",
                agent_name="hermes",
                workflow_path="configs/hermes_research_paper_workflow.yaml",
                runtime_options={"work_mode": "research_and_pipeline", "pipeline_mode": "always", "research_mode": "always", "paper_format": "md"},
            )

            output_dir = Path(result["state"].output_dir)
            pipeline_state = json.loads((output_dir / "analysis" / "pipeline_state.json").read_text(encoding="utf-8"))
            submission_readiness = json.loads((output_dir / "quality_checks" / "submission_readiness.json").read_text(encoding="utf-8"))
            manuscript = (output_dir / "final_research_paper.md").read_text(encoding="utf-8")

            self.assertEqual(pipeline_state.get("mode"), "blocked_missing_prerequisites")
            self.assertIn("TP53", " ".join(pipeline_state.get("required_prerequisites", [])))
            self.assertFalse(submission_readiness["submission_ready"])
            self.assertTrue(manuscript.startswith("# Preprint Readiness Blocked"))

    def test_research_paper_uses_context_accession_for_sequence_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            settings = Settings(
                pipeline=PipelineSettings(output_root=tempdir, workflow_root="configs", default_agent="hermes"),
                retrieval=RetrievalSettings(enabled=False, remote_fallback=False),
                blast=BlastSettings(enabled=False),
                domains=DomainSettings(enabled=False),
                alignment=AlignmentSettings(enabled=False),
            )
            pipeline = AutonomousBioPipeline(settings)
            self._install_online_intent_contract(pipeline, should_execute_pipeline=True)
            parsed_queries: list[str] = []

            def resolve(parsed, strategy=None, sources=None):
                parsed_queries.append(parsed.query)
                return SequenceRecord(
                    identifier=parsed.query,
                    sequence="MFVFLVLLPLVSSQCVNLTTRTQLPPAYTNSFTRGVYYPD",
                    sequence_type=SequenceType.PROTEIN,
                    organism="SARS-CoV-2",
                    source="context accession",
                    annotations={},
                    metadata={},
                )

            pipeline.retrieval.resolve = resolve
            pipeline.run_blast = lambda sequence, sequence_type=None, program=None: []
            pipeline.annotate_domains = lambda sequence, descriptions=None: []

            result = pipeline.run(
                "Given the SARS-CoV-2 spike protein sequence, identify related coronavirus spike proteins using BLAST, align the top homologs, annotate domains, and summarize functional conservation.",
                agent_name="hermes",
                workflow_path="configs/hermes_research_paper_workflow.yaml",
                runtime_options={
                    "work_mode": "research_and_pipeline",
                    "pipeline_mode": "always",
                    "research_mode": "always",
                    "context": "Use SARS-CoV-2 spike RefSeq accession YP_009724390.1 as the query sequence.",
                    "paper_format": "md",
                },
            )

            output_dir = Path(result["state"].output_dir)
            decisions = json.loads((output_dir / "analysis" / "workflow_decisions.json").read_text(encoding="utf-8"))
            pipeline_state = json.loads((output_dir / "analysis" / "pipeline_state.json").read_text(encoding="utf-8"))
            self.assertEqual(parsed_queries, ["YP_009724390.1"])
            self.assertEqual(decisions["query_override"], "YP_009724390.1")
            self.assertEqual(pipeline_state["record"]["identifier"], "YP_009724390.1")
            self.assertTrue((output_dir / "final_research_paper.md").is_file())

    def test_passing_validation_update_clears_stale_blocking_issues(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            analysis_dir = root / "analysis"
            analysis_dir.mkdir()
            summary_path = analysis_dir / "execution_summary.json"
            summary_path.write_text(
                json.dumps(
                    {
                        "execution_mode": "literature_only",
                        "result_mode": "validation_blocked",
                        "blocking_issues": ["reproducibility_complete"],
                    }
                ),
                encoding="utf-8",
            )
            report = PaperValidationReport(
                passed=True,
                checks=[{"name": "resolved_evidence_present", "passed": True}],
                score={},
                summary="ready",
            )

            _update_execution_summary_with_validation(
                root,
                report=report,
                evidence_check={"passed": True},
                methods_check={"passed": True},
                results_check={"passed": True},
                novelty_check={"passed": True},
            )

            updated = json.loads(summary_path.read_text(encoding="utf-8"))
            self.assertTrue(updated["preprint_ready"])
            self.assertEqual(updated["validation_blocking_reasons"], [])
            self.assertEqual(updated["blocking_issues"], [])

    def test_validation_update_keeps_preprint_ready_as_publication_grade_alias(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            analysis_dir = root / "analysis"
            analysis_dir.mkdir()
            summary_path = analysis_dir / "execution_summary.json"
            summary_path.write_text(
                json.dumps({"execution_mode": "literature_only", "result_mode": "completed"}),
                encoding="utf-8",
            )
            report = PaperValidationReport(
                passed=True,
                checks=[
                    {"name": "claims_supported", "passed": True},
                    {"name": "resolved_evidence_present", "passed": False},
                ],
                score={},
                summary="answer ready; publication grade not established",
                readiness_tiers={
                    "answer_ready": True,
                    "publication_grade": False,
                    "novelty_assessed": "not_requested",
                    "publication_blocking_checks": ["resolved_evidence_present"],
                    "publication_blocking_reasons": ["minimum_relevant_resolved_sources"],
                    "hard_blocking_reasons": [],
                },
            )

            _update_execution_summary_with_validation(
                root,
                report=report,
                evidence_check={"passed": False, "readiness_blockers": ["minimum_relevant_resolved_sources"]},
                methods_check={"passed": True},
                results_check={"passed": True},
                novelty_check={"passed": True},
                required_gates=["claims_supported", "resolved_evidence_present"],
            )

            updated = json.loads(summary_path.read_text(encoding="utf-8"))
            self.assertTrue(updated["answer_ready"])
            self.assertFalse(updated["publication_grade"])
            self.assertFalse(updated["preprint_ready"])
            self.assertEqual(updated["novelty_assessed"], "not_requested")
            self.assertEqual(updated["publication_blocking_checks"], ["resolved_evidence_present"])
            self.assertEqual(updated["publication_blocking_reasons"], ["minimum_relevant_resolved_sources"])
            self.assertEqual(updated["validation_blocking_reasons"], [])
            self.assertEqual(updated["blocking_issues"], [])

    def test_validation_update_surfaces_pipeline_execution_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            analysis_dir = root / "analysis"
            analysis_dir.mkdir()
            summary_path = analysis_dir / "execution_summary.json"
            summary_path.write_text(
                json.dumps({"execution_mode": "blocked", "result_mode": "blocked"}),
                encoding="utf-8",
            )
            report = PaperValidationReport(
                passed=False,
                checks=[
                    {"name": "claims_supported", "passed": True},
                    {"name": "methods_complete", "passed": False},
                ],
                score={},
                summary="answer ready; requested pipeline could not execute",
                readiness_tiers={
                    "answer_ready": True,
                    "publication_grade": False,
                    "novelty_assessed": "blocked",
                    "pipeline_execution_blocked": True,
                    "hard_blocking_checks": ["pipeline_execution_blocked"],
                    "hard_blocking_reasons": ["pipeline_blocked_missing_prerequisites"],
                    "publication_blocking_checks": ["methods_complete"],
                    "publication_blocking_reasons": ["pipeline_blocked_missing_prerequisites"],
                },
            )

            _update_execution_summary_with_validation(
                root,
                report=report,
                evidence_check={"passed": True},
                methods_check={"passed": False, "readiness_blockers": ["pipeline_blocked_missing_prerequisites"]},
                results_check={"passed": True},
                novelty_check={"passed": True},
                required_gates=["claims_supported", "methods_complete"],
            )

            updated = json.loads(summary_path.read_text(encoding="utf-8"))
            self.assertTrue(updated["answer_ready"])
            self.assertTrue(updated["pipeline_execution_blocked"])
            self.assertEqual(updated["blocking_issues"], ["pipeline_blocked_missing_prerequisites"])

    def test_research_paper_workflow_marks_blocked_when_pipeline_is_required_but_local_dbs_are_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            settings = Settings(
                pipeline=PipelineSettings(output_root=tempdir, workflow_root="configs", default_agent="hermes"),
                retrieval=RetrievalSettings(enabled=False, remote_fallback=False),
                blast=BlastSettings(enabled=True, database_root=str(Path(tempdir) / "blast")),
                domains=DomainSettings(enabled=True, pfam_database=str(Path(tempdir) / "domains" / "Pfam-A.hmm")),
                alignment=AlignmentSettings(enabled=True),
            )
            pipeline = AutonomousBioPipeline(settings)
            self._install_online_intent_contract(pipeline, should_execute_pipeline=True)

            with self.assertRaises(RuntimeError):
                pipeline.run(
                    "MKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQ",
                    agent_name="hermes",
                    workflow_path="configs/hermes_research_paper_workflow.yaml",
                )

    def test_research_paper_workflow_records_nonsequence_branch_without_fake_blast_execution(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            settings = Settings(
                pipeline=PipelineSettings(output_root=tempdir, workflow_root="configs", default_agent="hermes"),
                retrieval=RetrievalSettings(enabled=False, remote_fallback=False),
                blast=BlastSettings(enabled=False),
                domains=DomainSettings(enabled=False),
                alignment=AlignmentSettings(enabled=False),
            )
            settings.dataset_acquisition.enabled = False
            settings.galaxy_servers["base"].enabled = True
            settings.galaxy_servers["base"].api_key = "token"
            pipeline = AutonomousBioPipeline(settings)
            self._install_online_intent_contract(pipeline, should_execute_pipeline=True)

            result = pipeline.run(
                "single-cell RNA-seq count matrix marker gene analysis",
                agent_name="hermes",
                workflow_path="configs/hermes_research_paper_workflow.yaml",
            )

            output_dir = Path(result["state"].output_dir)
            pipeline_state = json.loads((output_dir / "analysis" / "pipeline_state.json").read_text(encoding="utf-8"))
            execution_summary = json.loads((output_dir / "analysis" / "execution_summary.json").read_text(encoding="utf-8"))

            self.assertEqual(pipeline_state.get("mode"), "planned_not_executed")
            self.assertEqual(pipeline_state.get("branch"), "nonsequence_pipeline_singlecell")
            self.assertEqual(execution_summary.get("branch"), "nonsequence_pipeline_singlecell")
            self.assertFalse(execution_summary.get("executable"))

    def test_research_paper_workflow_records_forced_pipeline_missing_target_without_crashing(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            settings = Settings(
                pipeline=PipelineSettings(output_root=tempdir, workflow_root="configs", default_agent="hermes"),
                retrieval=RetrievalSettings(enabled=False, remote_fallback=False),
                blast=BlastSettings(enabled=False),
                domains=DomainSettings(enabled=False),
                alignment=AlignmentSettings(enabled=False),
            )
            pipeline = AutonomousBioPipeline(settings)
            self._install_online_intent_contract(pipeline, should_execute_pipeline=True)

            result = pipeline.run(
                "Can conserved coronavirus accessory proteins be distinguished from lineage-specific ones by combining NCBI sequence retrieval, BLAST similarity, multiple alignment, domain annotation, and functional summarization?",
                agent_name="hermes",
                workflow_path="configs/hermes_research_paper_workflow.yaml",
                runtime_options={"work_mode": "research_and_pipeline", "pipeline_mode": "always", "research_mode": "always", "paper_format": "md"},
            )

            output_dir = Path(result["state"].output_dir)
            pipeline_state = json.loads((output_dir / "analysis" / "pipeline_state.json").read_text(encoding="utf-8"))
            execution_summary = json.loads((output_dir / "analysis" / "execution_summary.json").read_text(encoding="utf-8"))
            submission_readiness = json.loads((output_dir / "quality_checks" / "submission_readiness.json").read_text(encoding="utf-8"))

            self.assertEqual(pipeline_state.get("mode"), "blocked_missing_prerequisites")
            self.assertEqual(execution_summary.get("branch"), "blocked_missing_pipeline_target")
            self.assertEqual(execution_summary.get("pipeline_run_status"), "PIPELINE_BLOCKED")
            self.assertIn("pipeline_blocked_missing_prerequisites", execution_summary.get("blocking_issues", []))
            self.assertIn("pipeline_execution_blocked", submission_readiness.get("blocking_checks", []))
            self.assertIn("methods_complete", submission_readiness.get("publication_blocking_checks", []))
            self.assertIn("Run status: PIPELINE_BLOCKED", (output_dir / "final_research_paper.md").read_text(encoding="utf-8"))

    def test_research_paper_workflow_executes_bulk_rnaseq_branch_and_writes_analysis_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            count_matrix = Path(tempdir) / "counts.tsv"
            sample_sheet = Path(tempdir) / "samples.tsv"
            count_matrix.write_text("gene_id\tcontrol_1\tcontrol_2\tstress_1\tstress_2\nGeneA\t10\t12\t30\t28\nGeneB\t40\t42\t8\t10\n", encoding="utf-8")
            sample_sheet.write_text(
                "sample_id\tcondition\ncontrol_1\tcontrol\ncontrol_2\tcontrol\nstress_1\tstress\nstress_2\tstress\n",
                encoding="utf-8",
            )
            settings = Settings(
                pipeline=PipelineSettings(output_root=tempdir, workflow_root="configs", default_agent="hermes"),
                retrieval=RetrievalSettings(enabled=False, remote_fallback=False),
                blast=BlastSettings(enabled=False),
                domains=DomainSettings(enabled=False),
                alignment=AlignmentSettings(enabled=False),
            )
            settings.galaxy_servers["base"].enabled = True
            settings.galaxy_servers["base"].api_key = "token"
            pipeline = AutonomousBioPipeline(settings)
            self._install_online_intent_contract(pipeline, should_execute_pipeline=True)

            def _fake_bulk_runner(*, contract, output_dir, galaxy_server=None, runtime_options=None, history_name=None, topic=""):
                analysis_dir = Path(output_dir).parent
                artifact_dir = analysis_dir
                figure_dir = analysis_dir / "figures"
                table_dir = analysis_dir / "tables"
                figure_dir.mkdir(parents=True, exist_ok=True)
                table_dir.mkdir(parents=True, exist_ok=True)
                qc_path = artifact_dir / "qc_summary.json"
                de_path = artifact_dir / "differential_expression.json"
                enrichment_path = artifact_dir / "enrichment.json"
                contrasts_path = artifact_dir / "contrasts.json"
                methods_path = artifact_dir / "methods_provenance.json"
                qc_path.write_text(json.dumps({"sample_count": 4, "gene_count": 2}, indent=2), encoding="utf-8")
                de_path.write_text(
                    json.dumps(
                        {
                            "contrasts": [
                                {
                                    "contrast_name": "stress_vs_control",
                                    "upregulated_gene_count": 1,
                                    "downregulated_gene_count": 1,
                                    "top_genes": [{"gene_id": "GeneA"}, {"gene_id": "GeneB"}],
                                }
                            ]
                        },
                        indent=2,
                    ),
                    encoding="utf-8",
                )
                enrichment_path.write_text(
                    json.dumps({"contrasts": [{"contrast_name": "stress_vs_control", "themes": [{"theme": "Stress response"}]}]}, indent=2),
                    encoding="utf-8",
                )
                contrasts_path.write_text(json.dumps({"contrasts": contract["contrasts"]}, indent=2), encoding="utf-8")
                methods_path.write_text(
                    json.dumps(
                        {
                            "input_files": {"count_matrix_path": contract["count_matrix_path"], "sample_sheet_path": contract["sample_sheet_path"]},
                            "selected_server": "base",
                            "workflow_id": "wf-1",
                            "contrasts": contract["contrasts"],
                            "analysis_origin": "downloaded_galaxy_outputs",
                            "downloaded_outputs": {"qc_summary": str(qc_path)},
                        },
                        indent=2,
                    ),
                    encoding="utf-8",
                )
                qc_figure = figure_dir / "figure_3_bulk_rnaseq_qc.json"
                qc_figure.write_text(qc_path.read_text(encoding="utf-8"), encoding="utf-8")
                de_figure = figure_dir / "figure_4_bulk_rnaseq_differential_expression.json"
                de_figure.write_text(de_path.read_text(encoding="utf-8"), encoding="utf-8")
                de_table = table_dir / "table_3_bulk_rnaseq_differential_expression.csv"
                de_table.write_text("contrast_name,gene_id\nstress_vs_control,GeneA\n", encoding="utf-8")
                enrichment_table = table_dir / "table_4_bulk_rnaseq_enrichment.csv"
                enrichment_table.write_text("contrast_name,theme\nstress_vs_control,Stress response\n", encoding="utf-8")
                analysis_summary = {
                    "analysis_subtype": "bulk_rnaseq_count_matrix",
                    "artifacts": {
                        "qc_summary": str(qc_path),
                        "differential_expression": str(de_path),
                        "enrichment": str(enrichment_path),
                        "contrasts": str(contrasts_path),
                        "methods_provenance": str(methods_path),
                    },
                    "methods_provenance": {
                        **json.loads(methods_path.read_text(encoding="utf-8")),
                        "workflow_selection_mode": "hermes_selected",
                        "workflow_selection_confidence": 0.91,
                        "workflow_selection_reason": "Best fit for count-matrix differential expression.",
                        "workflow_candidates_considered": [{"candidate_id": "wf-1"}, {"candidate_id": "wf-2"}],
                        "fallback_reason": None,
                    },
                    "differential_expression": json.loads(de_path.read_text(encoding="utf-8")),
                    "enrichment": json.loads(enrichment_path.read_text(encoding="utf-8")),
                    "figures": [str(qc_figure), str(de_figure)],
                    "tables": [str(de_table), str(enrichment_table)],
                }
                return {
                    "server_name": "base",
                    "history_id": "hist-1",
                    "job_id": "job-1",
                    "invocation_id": "inv-1",
                    "workflow_id": "wf-1",
                    "state": "ok",
                    "host": "https://usegalaxy.org",
                    "output_path": str(artifact_dir / "bulk_rnaseq.json"),
                    "metadata": {},
                    "downloaded_outputs": {"qc_summary": str(qc_path)},
                    "workflow_resolution": {
                        "selection_mode": "hermes_selected",
                        "selected_workflow_id": "wf-1",
                        "workflow_selection_confidence": 0.91,
                        "workflow_selection_reason": "Best fit for count-matrix differential expression.",
                        "fallback_reason": None,
                        "workflow_candidates_considered": [{"candidate_id": "wf-1"}, {"candidate_id": "wf-2"}],
                    },
                    "analysis_summary": analysis_summary,
                }

            with patch.object(pipeline, "run_dynamic_galaxy_analysis", side_effect=_fake_bulk_runner):
                result = pipeline.run(
                    "tomato root RNA-seq count matrix drought stress analysis",
                    agent_name="hermes",
                    workflow_path="configs/hermes_research_paper_workflow.yaml",
                    runtime_options={
                        "count_matrix_path": str(count_matrix),
                        "sample_sheet_path": str(sample_sheet),
                        "paper_format": "md",
                    },
                )

            output_dir = Path(result["state"].output_dir)
            pipeline_state = json.loads((output_dir / "analysis" / "pipeline_state.json").read_text(encoding="utf-8"))
            execution_summary = json.loads((output_dir / "analysis" / "execution_summary.json").read_text(encoding="utf-8"))
            submission_readiness = json.loads((output_dir / "quality_checks" / "submission_readiness.json").read_text(encoding="utf-8"))
            evidence_quality = json.loads((output_dir / "quality_checks" / "evidence_quality.json").read_text(encoding="utf-8"))

            self.assertEqual(pipeline_state.get("mode"), "galaxy_pipeline")
            self.assertEqual(pipeline_state.get("branch"), "nonsequence_pipeline_bulk_rnaseq")
            self.assertEqual(execution_summary.get("analysis_subtype"), "bulk_rnaseq_count_matrix")
            self.assertEqual(execution_summary.get("workflow_selection_mode"), "hermes_selected")
            self.assertEqual(execution_summary.get("pipeline_run_status"), "PIPELINE_EXECUTED")
            self.assertIn("Run status: PIPELINE_EXECUTED", (output_dir / "final_research_paper.md").read_text(encoding="utf-8"))
            self.assertTrue((output_dir / "analysis" / "qc_summary.json").is_file())
            self.assertTrue((output_dir / "analysis" / "differential_expression.json").is_file())
            self.assertTrue((output_dir / "analysis" / "enrichment.json").is_file())
            self.assertTrue(evidence_quality["passed"])
            self.assertNotIn("methods_complete", submission_readiness.get("blocking_checks", []))
            self.assertNotIn("resolved_evidence_present", submission_readiness.get("blocking_checks", []))

    def test_research_paper_workflow_acquires_public_matrix_before_bulk_galaxy_run(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            public_matrix = root / "public_counts.tsv"
            public_matrix.write_text(
                "gene_id\tcontrol_1\tcontrol_2\tstress_1\tstress_2\n"
                "GeneA\t10\t12\t30\t28\n"
                "GeneB\t40\t42\t8\t10\n",
                encoding="utf-8",
            )
            settings = Settings(
                pipeline=PipelineSettings(output_root=tempdir, workflow_root="configs", default_agent="hermes"),
                retrieval=RetrievalSettings(enabled=False, remote_fallback=False),
                blast=BlastSettings(enabled=False),
                domains=DomainSettings(enabled=False),
                alignment=AlignmentSettings(enabled=False),
            )
            settings.dataset_acquisition.cache_dir = str(root / "cache")
            settings.galaxy_servers["base"].enabled = True
            settings.galaxy_servers["base"].api_key = "token"
            pipeline = AutonomousBioPipeline(settings)
            self._install_online_intent_contract(pipeline, should_execute_pipeline=True)
            captured: dict[str, object] = {}

            def _fake_bulk_runner(*, contract, output_dir, galaxy_server=None, runtime_options=None, history_name=None, topic=""):
                captured["contract"] = contract
                captured["runtime_options"] = dict(runtime_options or {})
                analysis_dir = Path(output_dir).parent
                figure_dir = analysis_dir / "figures"
                table_dir = analysis_dir / "tables"
                figure_dir.mkdir(parents=True, exist_ok=True)
                table_dir.mkdir(parents=True, exist_ok=True)
                qc_path = analysis_dir / "qc_summary.json"
                de_path = analysis_dir / "differential_expression.json"
                enrichment_path = analysis_dir / "enrichment.json"
                contrasts_path = analysis_dir / "contrasts.json"
                methods_path = analysis_dir / "methods_provenance.json"
                qc_path.write_text(json.dumps({"sample_count": 4, "gene_count": 2}, indent=2), encoding="utf-8")
                de_path.write_text(
                    json.dumps({"contrasts": [{"contrast_name": "stress_vs_control", "top_genes": [{"gene_id": "GeneA"}]}]}, indent=2),
                    encoding="utf-8",
                )
                enrichment_path.write_text(json.dumps({"contrasts": [{"contrast_name": "stress_vs_control", "themes": []}]}, indent=2), encoding="utf-8")
                contrasts_path.write_text(json.dumps({"contrasts": contract["contrasts"]}, indent=2), encoding="utf-8")
                methods = {
                    "input_files": {"count_matrix_path": contract["count_matrix_path"], "sample_sheet_path": contract["sample_sheet_path"]},
                    "selected_server": "base",
                    "workflow_id": "wf-1",
                    "contrasts": contract["contrasts"],
                    "analysis_origin": "downloaded_galaxy_outputs",
                    "downloaded_outputs": {"qc_summary": str(qc_path)},
                    "data_acquisition": dict((runtime_options or {}).get("data_acquisition", {}) or {}),
                }
                methods_path.write_text(json.dumps(methods, indent=2), encoding="utf-8")
                analysis_summary = {
                    "analysis_subtype": "bulk_rnaseq_count_matrix",
                    "artifacts": {
                        "qc_summary": str(qc_path),
                        "differential_expression": str(de_path),
                        "enrichment": str(enrichment_path),
                        "contrasts": str(contrasts_path),
                        "methods_provenance": str(methods_path),
                    },
                    "methods_provenance": methods,
                    "differential_expression": json.loads(de_path.read_text(encoding="utf-8")),
                    "enrichment": json.loads(enrichment_path.read_text(encoding="utf-8")),
                    "figures": [],
                    "tables": [],
                }
                return {
                    "server_name": "base",
                    "history_id": "hist-1",
                    "job_id": "job-1",
                    "invocation_id": "inv-1",
                    "workflow_id": "wf-1",
                    "state": "ok",
                    "host": "https://usegalaxy.org",
                    "output_path": str(analysis_dir / "bulk_rnaseq.json"),
                    "metadata": {},
                    "downloaded_outputs": {"qc_summary": str(qc_path)},
                    "workflow_resolution": {"selection_mode": "metadata_selected", "workflow_selection_confidence": 0.82},
                    "analysis_summary": analysis_summary,
                }

            with patch.object(pipeline, "run_dynamic_galaxy_analysis", side_effect=_fake_bulk_runner):
                result = pipeline.run(
                    "Use public tomato root RNA-seq count matrix data to run differential expression for drought stress.",
                    agent_name="hermes",
                    workflow_path="configs/hermes_research_paper_workflow.yaml",
                    runtime_options={
                        "pipeline_mode": "always",
                        "research_mode": "always",
                        "data_url": public_matrix.as_uri(),
                        "paper_format": "md",
                    },
                )

            output_dir = Path(result["state"].output_dir)
            pipeline_state = json.loads((output_dir / "analysis" / "pipeline_state.json").read_text(encoding="utf-8"))
            acquisition_dir = output_dir / "analysis" / "data_acquisition"
            runtime_options = dict(captured["runtime_options"])

            self.assertEqual(pipeline_state.get("mode"), "galaxy_pipeline")
            self.assertTrue(Path(runtime_options["count_matrix_path"]).is_file())
            self.assertTrue(Path(runtime_options["sample_sheet_path"]).is_file())
            self.assertTrue((acquisition_dir / "candidates.json").is_file())
            self.assertTrue((acquisition_dir / "staged_contract.json").is_file())
            self.assertEqual(runtime_options["data_acquisition"]["selected_candidate"]["source"], "direct_url")

    def test_research_paper_workflow_records_dynamic_galaxy_failure_without_crashing(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            count_matrix = Path(tempdir) / "counts.tsv"
            sample_sheet = Path(tempdir) / "samples.tsv"
            count_matrix.write_text("gene_id\tcontrol_1\tstress_1\nGeneA\t10\t20\n", encoding="utf-8")
            sample_sheet.write_text("sample_id\tcondition\ncontrol_1\tcontrol\nstress_1\tstress\n", encoding="utf-8")
            settings = Settings(
                pipeline=PipelineSettings(output_root=tempdir, workflow_root="configs", default_agent="hermes"),
                retrieval=RetrievalSettings(enabled=False, remote_fallback=False),
                blast=BlastSettings(enabled=False),
                domains=DomainSettings(enabled=False),
                alignment=AlignmentSettings(enabled=False),
            )
            settings.galaxy_servers["base"].enabled = True
            settings.galaxy_servers["base"].api_key = "token"
            pipeline = AutonomousBioPipeline(settings)
            self._install_online_intent_contract(pipeline, should_execute_pipeline=True)

            with patch.object(pipeline, "run_dynamic_galaxy_analysis", side_effect=GalaxyIntegrationError("Galaxy API unavailable")):
                result = pipeline.run(
                    "tomato root RNA-seq count matrix drought stress analysis",
                    agent_name="hermes",
                    workflow_path="configs/hermes_research_paper_workflow.yaml",
                    runtime_options={"count_matrix_path": str(count_matrix), "sample_sheet_path": str(sample_sheet), "paper_format": "md"},
                )

            output_dir = Path(result["state"].output_dir)
            pipeline_state = json.loads((output_dir / "analysis" / "pipeline_state.json").read_text(encoding="utf-8"))
            execution_summary = json.loads((output_dir / "analysis" / "execution_summary.json").read_text(encoding="utf-8"))

            self.assertEqual(pipeline_state.get("mode"), "local_fallback_executed")
            self.assertEqual(pipeline_state.get("branch"), "nonsequence_pipeline_bulk_rnaseq")
            self.assertEqual(pipeline_state.get("scientific_quality"), "exploratory_local")
            self.assertIn("Galaxy API unavailable", str(pipeline_state.get("fallback_reason", "")))
            self.assertEqual(execution_summary.get("pipeline_run_status"), "PIPELINE_EXECUTED")
            self.assertEqual(execution_summary.get("execution_mode"), "local_pipeline")
            self.assertEqual(execution_summary.get("scientific_quality"), "exploratory_local")
            self.assertTrue((output_dir / "analysis" / "differential_expression.json").is_file())
            self.assertIn("Run status: PIPELINE_EXECUTED (LOCAL EXPLORATORY)", (output_dir / "final_research_paper.md").read_text(encoding="utf-8"))

    def test_research_paper_workflow_writes_review_required_artifacts_for_untrusted_workflow(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            count_matrix = Path(tempdir) / "counts.tsv"
            sample_sheet = Path(tempdir) / "samples.tsv"
            count_matrix.write_text("gene_id\tcontrol_1\tstress_1\nGeneA\t10\t20\n", encoding="utf-8")
            sample_sheet.write_text("sample_id\tcondition\ncontrol_1\tcontrol\nstress_1\tstress\n", encoding="utf-8")
            settings = Settings(
                pipeline=PipelineSettings(output_root=tempdir, workflow_root="configs", default_agent="hermes"),
                retrieval=RetrievalSettings(enabled=False, remote_fallback=False),
                blast=BlastSettings(enabled=False),
                domains=DomainSettings(enabled=False),
                alignment=AlignmentSettings(enabled=False),
            )
            settings.galaxy_servers["base"].enabled = True
            settings.galaxy_servers["base"].api_key = "token"
            pipeline = AutonomousBioPipeline(settings)
            self._install_online_intent_contract(pipeline, should_execute_pipeline=True)
            review_payload = {
                "analysis_subtype": "bulk_rnaseq_count_matrix",
                "server_name": "base",
                "selected_candidate": {"candidate_id": "review-wf", "name": "Bulk RNA-seq review candidate"},
                "promotion_command": "python3 -m bioagent.cli galaxy-workflows promote --candidate-id review-wf --analysis-subtype bulk_rnaseq_count_matrix",
                "workflow_candidates_considered": [{"candidate_id": "review-wf"}],
            }

            with patch.object(pipeline, "run_dynamic_galaxy_analysis", side_effect=GalaxyWorkflowReviewRequired(review_payload)):
                result = pipeline.run(
                    "tomato root RNA-seq count matrix drought stress analysis",
                    agent_name="hermes",
                    workflow_path="configs/hermes_research_paper_workflow.yaml",
                    runtime_options={"count_matrix_path": str(count_matrix), "sample_sheet_path": str(sample_sheet), "paper_format": "md"},
                )

            output_dir = Path(result["state"].output_dir)
            pipeline_state = json.loads((output_dir / "analysis" / "pipeline_state.json").read_text(encoding="utf-8"))
            review_artifact = output_dir / "analysis" / "galaxy_workflows" / "workflow_review_required.json"
            execution_summary = json.loads((output_dir / "analysis" / "execution_summary.json").read_text(encoding="utf-8"))

            self.assertEqual(pipeline_state.get("mode"), "local_fallback_executed")
            self.assertEqual(pipeline_state.get("scientific_quality"), "exploratory_local")
            self.assertEqual(pipeline_state.get("fallback_reason"), "workflow_review_required")
            self.assertFalse(review_artifact.is_file())
            self.assertEqual(execution_summary.get("pipeline_run_status"), "PIPELINE_EXECUTED")
            self.assertEqual(execution_summary.get("scientific_quality"), "exploratory_local")


if __name__ == "__main__":
    unittest.main()
