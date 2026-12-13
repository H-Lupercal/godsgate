from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from bioagent.config import AlignmentSettings, BlastSettings, DomainSettings, PipelineSettings, RetrievalSettings, Settings
from bioagent.controller import AutonomousBioPipeline
from bioagent.models import BlastHit, FunctionHypothesis, SequenceRecord, SequenceType
from bioagent.pipeline.inference import FunctionInferenceEngine
import bioagent.workflow.executor as workflow_executor


class _FakeBlastController:
    def resolve_backend(self, database_name: str) -> dict[str, object]:
        return {
            "backend": "local_blast",
            "database": database_name,
            "database_publication_ready": False,
            "scientific_quality": "unknown",
        }

    def describe_command(self, program: str, database_name: str, *, sequence: str = "QUERY") -> list[str]:
        return [program, "-db", database_name]


class _FakeHomologyEngine:
    def __init__(self) -> None:
        self.controller = _FakeBlastController()

    def search_plan(self, plan, relaxed_policy) -> dict[str, object]:
        hit = BlastHit(
            accession="P99999",
            description="ATPase membrane protein",
            organism="Testus organismus",
            identity=28.0,
            coverage=42.0,
            evalue=1e-6,
            bitscore=120.0,
            source_program="blastp",
        )
        return {
            "plan": plan,
            "hits_by_program": {"blastp": [hit]},
            "raw_hits": [hit],
            "hits": [],
            "relaxed_hits": [hit],
            "errors": {},
            "error_kinds": {},
            "search_provenance": [],
            "status": "ok",
            "timed_out": False,
        }


class _FakeDomainAnnotator:
    def annotate(self, record: SequenceRecord, hits: list[BlastHit]) -> list:
        return []


class _FakeInferenceEngine:
    def __init__(self) -> None:
        self.alignment_calls: list[object] = []

    def infer(self, record, hits, domains, consensus_terms, entity_evidence=None, alignment_summary=None, evidence_state=None):
        self.alignment_calls.append(alignment_summary)
        if alignment_summary is None:
            return FunctionHypothesis(
                summary="Weak ATPase-like signal.",
                confidence=0.32,
                rationale=["Weak homolog evidence."],
                recommended_next_steps=["Run alignment."],
                source="heuristic",
            )
        return FunctionHypothesis(
            summary="Refined ATPase-like membrane protein hypothesis.",
            confidence=0.68,
            rationale=["Alignment improved confidence."],
            recommended_next_steps=["Inspect motifs."],
            source="heuristic",
        )


class _FakeAlignmentController:
    def __init__(self) -> None:
        self.calls = 0

    def run(self, sequences, program=None):
        self.calls += 1
        return ">query\nMKTAYIAKQ\n>P99999\nMKTAYIAKQ\n"


class _FakeNoHitHomologyEngine:
    def __init__(self) -> None:
        self.controller = _FakeBlastController()

    def search_plan(self, plan, relaxed_policy) -> dict[str, object]:
        return {
            "plan": plan,
            "hits_by_program": {},
            "raw_hits": [],
            "hits": [],
            "relaxed_hits": [],
            "errors": {},
            "error_kinds": {},
            "search_provenance": [],
            "status": "ok",
            "timed_out": False,
        }


class _FakeSmokeTestHomologyEngine:
    def __init__(self) -> None:
        self.controller = _FakeBlastController()

    def search_plan(self, plan, relaxed_policy) -> dict[str, object]:
        hit = BlastHit(
            accession="TEST_NT_001",
            description="TEST_NT_001 smoke_test_nucleotide_hit",
            organism="N/A",
            identity=100.0,
            coverage=76.0,
            evalue=1.5e-19,
            bitscore=73.1,
            source_program="blastn",
        )
        return {
            "plan": plan,
            "hits_by_program": {"blastn": [hit]},
            "raw_hits": [hit],
            "hits": [hit],
            "relaxed_hits": [hit],
            "errors": {},
            "error_kinds": {},
            "search_provenance": [],
            "status": "ok",
            "timed_out": False,
        }


class _FakeWeakInferenceEngine:
    def __init__(self, summary: str = "Function unresolved for this dna sequence.") -> None:
        self.summary = summary
        self.alignment_calls: list[object] = []

    def infer(self, record, hits, domains, consensus_terms, entity_evidence=None, alignment_summary=None, evidence_state=None):
        self.alignment_calls.append(alignment_summary)
        return FunctionHypothesis(
            summary=self.summary,
            confidence=0.22,
            rationale=["Weak homolog evidence."],
            recommended_next_steps=["Run alignment."],
            source="heuristic",
        )


class _StubHermesInferenceClient:
    def __init__(self, result=None) -> None:
        self.result = result

    def infer(self, record, hits, domains, consensus_terms, entity_evidence=None, alignment_summary=None):
        return self.result


class ControllerWorkflowTests(unittest.TestCase):
    def test_alignment_query_accepts_diamond_source_program_for_protein_hits(self) -> None:
        pipeline = AutonomousBioPipeline(Settings())
        record = SequenceRecord("query", "MKTAYIAKQ", SequenceType.PROTEIN)
        hit = BlastHit(
            accession="sp|P0DTC8|NS8_SARS2",
            description="Non-structural protein 8",
            organism="unknown",
            identity=99.1,
            coverage=98.0,
            evalue=2e-70,
            bitscore=240.0,
            source_program="diamond_blastp",
            annotations={"execution_backend": "diamond_local", "program": "diamond_blastp"},
        )

        identifier, sequence, query_mode, hits = pipeline._build_alignment_query(record, {}, [hit])

        self.assertEqual(identifier, "query")
        self.assertEqual(sequence, "MKTAYIAKQ")
        self.assertEqual(query_mode, "protein")
        self.assertEqual(hits, [hit])

    def test_read_source_returns_preview_metadata_for_html(self) -> None:
        pipeline = AutonomousBioPipeline(Settings())

        with patch("bioagent.controller.http_get_text", return_value="<html><head><title>Paper title</title></head><body><p>Alpha beta gamma.</p></body></html>"):
            result = pipeline.read_source("https://example.org/paper")

        self.assertEqual(result["title"], "Paper title")
        self.assertEqual(result["retrieval_mode"], "live_preview")
        self.assertEqual(result["evidence_quality"], "preview_only")
        self.assertIn("Alpha beta gamma", result["summary"])

    def test_read_source_returns_unresolved_result_when_fetch_fails(self) -> None:
        pipeline = AutonomousBioPipeline(Settings())

        with patch("bioagent.controller.http_get_text", return_value=None):
            result = pipeline.read_source("https://example.org/missing")

        self.assertEqual(result["title"], "missing")
        self.assertEqual(result["retrieval_mode"], "unresolved")
        self.assertEqual(result["evidence_quality"], "seed_placeholder")
        self.assertIn("could not be fetched", result["summary"])

    def test_runtime_behavior_changes_with_workflow_rules(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            openclaw_workflow = root / "openclaw.yaml"
            hermes_workflow = root / "hermes.yaml"
            _write_workflow(openclaw_workflow, output_root=root / "openclaw-out", confidence_threshold=0.55)
            _write_workflow(hermes_workflow, output_root=root / "hermes-out", confidence_threshold=0.1)

            settings = Settings(
                pipeline=PipelineSettings(
                    output_root=tempdir,
                    workflow_root=tempdir,
                    default_agent="openclaw",
                ),
                retrieval=RetrievalSettings(enabled=False, remote_fallback=False),
                blast=BlastSettings(enabled=False),
                alignment=AlignmentSettings(enabled=True, preferred_program="mafft"),
            )
            pipeline = AutonomousBioPipeline(settings)
            pipeline.homology = _FakeHomologyEngine()
            pipeline.domains = _FakeDomainAnnotator()
            pipeline.inference = _FakeInferenceEngine()
            pipeline.alignment = _FakeAlignmentController()
            pipeline.retrieval.fetch_accession = lambda accession, strategy=None, sources=None: SequenceRecord(
                identifier=accession,
                sequence="MKTAYIAKQ",
                sequence_type=SequenceType.PROTEIN,
                source="local_mirror",
            )

            openclaw_result = pipeline.run(
                "MKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQ",
                agent_name="openclaw",
                workflow_path=str(openclaw_workflow),
            )
            hermes_result = pipeline.run(
                "MKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQ",
                agent_name="hermes",
                workflow_path=str(hermes_workflow),
            )

            self.assertEqual(openclaw_result["analysis"]["mode"], "relaxed")
            self.assertIsNotNone(openclaw_result["alignment"])
            self.assertEqual(openclaw_result["inference"].confidence, 0.68)

            self.assertEqual(hermes_result["analysis"]["mode"], "relaxed")
            self.assertIsNone(hermes_result["alignment"])
            self.assertEqual(hermes_result["inference"].confidence, 0.32)
            self.assertEqual(openclaw_result["state"].context["agent_runtime"], "openclaw")
            self.assertEqual(hermes_result["state"].context["agent_runtime"], "hermes")

    def test_zero_hit_runs_skip_alignment_and_emit_environment_warnings(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            workflow = root / "hermes.yaml"
            _write_workflow(workflow, output_root=root / "out", confidence_threshold=0.5)

            settings = Settings(
                pipeline=PipelineSettings(output_root=tempdir, workflow_root=tempdir, default_agent="hermes"),
                retrieval=RetrievalSettings(enabled=False, remote_fallback=False),
                blast=BlastSettings(enabled=False),
                domains=DomainSettings(enabled=False),
                alignment=AlignmentSettings(enabled=True, preferred_program="mafft"),
            )
            pipeline = AutonomousBioPipeline(settings)
            pipeline.homology = _FakeNoHitHomologyEngine()
            pipeline.domains = _FakeDomainAnnotator()
            pipeline.inference = _FakeWeakInferenceEngine()
            pipeline.alignment = _FakeAlignmentController()
            pipeline.retrieval.resolve = lambda parsed, strategy=None, sources=None: SequenceRecord(
                identifier="query_dna",
                sequence="ATGGCCATGGCCNNNATGGCCATGGCC",
                sequence_type=SequenceType.DNA,
                source="input",
            )

            original = workflow_executor.build_capability_status
            workflow_executor.build_capability_status = lambda settings: {
                "blast_nt": {"configured": True, "ready": True, "metadata": {"looks_like_smoke_test": True, "is_tiny": True}},
                "blast_nr": {"configured": True, "ready": True, "metadata": {"looks_like_smoke_test": True, "is_tiny": True}},
                "pfam": {"configured": False, "ready": False},
                "alignment": {"configured": True, "ready": True},
                "hermes_inference": {"configured": True, "ready": False},
                "galaxy": {"configured": False, "ready": False},
            }
            try:
                result = pipeline.run("atggccatggccnnn", agent_name="hermes", workflow_path=str(workflow))
            finally:
                workflow_executor.build_capability_status = original

            self.assertIsNone(result["alignment"])
            self.assertEqual(pipeline.alignment.calls, 0)
            self.assertEqual(result["state"].context["alignment_decision"]["reason"], "insufficient_homolog_evidence")
            warning_codes = [item["code"] for item in result["state"].context["environment_warnings"]]
            self.assertIn("smoke_test_blast_databases", warning_codes)
            self.assertIn("hermes_unavailable", warning_codes)
            self.assertIn("weak_biological_support", warning_codes)

            report_json = json.loads(Path(result["report_paths"]["json"]).read_text(encoding="utf-8"))
            self.assertIn("environment_warnings", report_json)
            self.assertIn("evidence_quality", report_json)
            self.assertEqual(report_json["alignment_decision"]["reason"], "insufficient_homolog_evidence")
            self.assertIn("evidence_state", report_json)
            self.assertIn("evidence_passes", report_json)
            self.assertIn("convergence_status", report_json)
            self.assertIn("stop_reason", report_json)

            report_markdown = Path(result["report_paths"]["markdown"]).read_text(encoding="utf-8")
            self.assertIn("## Run Reliability", report_markdown)
            self.assertIn("## Convergence", report_markdown)
            self.assertIn("## Validation", report_markdown)
            self.assertIn("## Contradictions", report_markdown)
            self.assertIn("smoke-test seed databases", report_markdown)
            self.assertIn("heuristic inference only", report_markdown)

    def test_smoke_test_only_hits_do_not_recommend_alignment_first(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            workflow = root / "hermes.yaml"
            _write_workflow(workflow, output_root=root / "out", confidence_threshold=0.5)

            settings = Settings(
                pipeline=PipelineSettings(output_root=tempdir, workflow_root=tempdir, default_agent="hermes"),
                retrieval=RetrievalSettings(enabled=False, remote_fallback=False),
                blast=BlastSettings(enabled=False),
                domains=DomainSettings(enabled=False),
                alignment=AlignmentSettings(enabled=True, preferred_program="mafft"),
            )
            pipeline = AutonomousBioPipeline(settings)
            pipeline.homology = _FakeSmokeTestHomologyEngine()
            pipeline.domains = _FakeDomainAnnotator()
            pipeline.inference = _FakeWeakInferenceEngine(
                summary="Matched smoke-test BLAST seed data; biological function remains unresolved."
            )
            pipeline.alignment = _FakeAlignmentController()
            pipeline.retrieval.resolve = lambda parsed, strategy=None, sources=None: SequenceRecord(
                identifier="query_dna",
                sequence="ATGGCCATGGCCNNNATGGCCATGGCC",
                sequence_type=SequenceType.DNA,
                source="input",
            )

            original = workflow_executor.build_capability_status
            workflow_executor.build_capability_status = lambda settings: {
                "blast_nt": {"configured": True, "ready": True, "metadata": {"looks_like_smoke_test": True, "is_tiny": True}},
                "blast_nr": {"configured": True, "ready": True, "metadata": {"looks_like_smoke_test": True, "is_tiny": True}},
                "pfam": {"configured": False, "ready": False},
                "alignment": {"configured": True, "ready": True},
                "hermes_inference": {"configured": True, "ready": False},
                "galaxy": {"configured": False, "ready": False},
            }
            try:
                result = pipeline.run("atggccatggccnnn", agent_name="hermes", workflow_path=str(workflow))
            finally:
                workflow_executor.build_capability_status = original

            self.assertIsNone(result["alignment"])
            self.assertEqual(result["state"].context["alignment_decision"]["reason"], "smoke_test_environment")
            self.assertTrue(
                result["inference"].recommended_next_steps
                and result["inference"].recommended_next_steps[0].startswith("Use completed remote similarity search")
            )
            self.assertFalse(any("alignment" in step.lower() for step in result["inference"].recommended_next_steps[:1]))
            self.assertEqual(result["state"].context["stop_reason"], "stalled_environment_limited")

    def test_low_information_raw_protein_stays_unresolved_and_reports_downgrade(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            workflow = root / "hermes.yaml"
            _write_workflow(workflow, output_root=root / "out", confidence_threshold=0.5)

            settings = Settings(
                pipeline=PipelineSettings(output_root=tempdir, workflow_root=tempdir, default_agent="hermes"),
                retrieval=RetrievalSettings(enabled=False, remote_fallback=False),
                blast=BlastSettings(enabled=False),
                domains=DomainSettings(enabled=False),
                alignment=AlignmentSettings(enabled=True, preferred_program="mafft"),
            )
            pipeline = AutonomousBioPipeline(settings)
            pipeline.homology = _FakeNoHitHomologyEngine()
            pipeline.domains = _FakeDomainAnnotator()
            pipeline.inference = FunctionInferenceEngine(hermes=_StubHermesInferenceClient(result=None))
            pipeline.alignment = _FakeAlignmentController()
            pipeline.retrieval.resolve = lambda parsed, strategy=None, sources=None: SequenceRecord(
                identifier="RAW_SEQUENCE",
                sequence="MARRKRRQRRRAPQNVGGSSESSSSTKSKKKRKVVVDDDDEE",
                sequence_type=SequenceType.PROTEIN,
                source="user_input",
            )

            result = pipeline.run("MARRKRRQRRRAPQNVGGSSESSSSTKSKKKRKVVVDDDDEE", agent_name="hermes", workflow_path=str(workflow))

            self.assertEqual(result["inference"].summary, "Function unresolved for this protein sequence.")
            self.assertTrue(result["state"].context["inference_quality"]["summary_downgraded"])
            self.assertIn("inference_quality", result["state"].context)
            report_json = json.loads(Path(result["report_paths"]["json"]).read_text(encoding="utf-8"))
            self.assertTrue(report_json["inference_quality"]["summary_downgraded"])
            report_markdown = Path(result["report_paths"]["markdown"]).read_text(encoding="utf-8")
            self.assertIn("Inference specificity was intentionally reduced", report_markdown)

    def test_sequence_run_writes_provenance_and_submission_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            workflow = root / "hermes.yaml"
            _write_workflow(workflow, output_root=root / "out", confidence_threshold=0.5)

            settings = Settings(
                pipeline=PipelineSettings(output_root=tempdir, workflow_root=tempdir, default_agent="hermes"),
                retrieval=RetrievalSettings(enabled=False, remote_fallback=False),
                blast=BlastSettings(enabled=False),
                domains=DomainSettings(enabled=False),
                alignment=AlignmentSettings(enabled=False),
            )
            pipeline = AutonomousBioPipeline(settings)
            pipeline.homology = _FakeNoHitHomologyEngine()
            pipeline.domains = _FakeDomainAnnotator()
            pipeline.inference = _FakeWeakInferenceEngine()
            pipeline.retrieval.resolve = lambda parsed, strategy=None, sources=None: SequenceRecord(
                identifier="RAW_SEQUENCE",
                sequence="MARRKRRQRRRAPQNVGGSSESSSSTKSKKKRKVVVDDDDEE",
                sequence_type=SequenceType.PROTEIN,
                source="user_input",
            )

            result = pipeline.agent_adapter("hermes", workflow_path=str(workflow)).run(
                "MARRKRRQRRRAPQNVGGSSESSSSTKSKKKRKVVVDDDDEE",
                report_formats=["md", "json", "html"],
            )
            output_dir = Path(result["state"].output_dir)

            self.assertTrue((output_dir / "provenance" / "run_manifest.json").is_file())
            self.assertTrue((output_dir / "provenance" / "tool_log.jsonl").is_file())
            self.assertTrue((output_dir / "submission_bundle.zip").is_file())

    def test_species_mismatch_is_preserved_as_contradiction(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            workflow = root / "hermes.yaml"
            _write_workflow(workflow, output_root=root / "out", confidence_threshold=0.5)

            settings = Settings(
                pipeline=PipelineSettings(output_root=tempdir, workflow_root=tempdir, default_agent="hermes"),
                retrieval=RetrievalSettings(enabled=False, remote_fallback=False),
                blast=BlastSettings(enabled=False),
                domains=DomainSettings(enabled=False),
                alignment=AlignmentSettings(enabled=False),
            )
            pipeline = AutonomousBioPipeline(settings)
            pipeline.homology = _FakeNoHitHomologyEngine()
            pipeline.domains = _FakeDomainAnnotator()
            pipeline.inference = _FakeWeakInferenceEngine()
            pipeline.retrieval.resolve = lambda parsed, strategy=None, sources=None: SequenceRecord(
                identifier="NP_000537.3",
                sequence="M" * 80,
                sequence_type=SequenceType.PROTEIN,
                organism="Homo sapiens",
                source="local_mirror",
                metadata={"normalization": {"parsed_kind": "gene_symbol", "selected_organism": "Homo sapiens", "organism_hint": "Mus musculus"}},
            )

            result = pipeline.run("TP53 [Mus musculus]", agent_name="hermes", workflow_path=str(workflow))

            self.assertEqual(result["state"].context["stop_reason"], "stalled_unresolved_contradiction")
            contradictions = result["state"].context["contradictions"]
            self.assertTrue(any(item["code"] == "organism_mismatch" for item in contradictions))

    def test_homology_search_fails_fast_when_required_blast_db_is_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            workflow = root / "hermes.yaml"
            _write_workflow(workflow, output_root=root / "out", confidence_threshold=0.5)
            settings = Settings(
                pipeline=PipelineSettings(output_root=tempdir, workflow_root=tempdir, default_agent="hermes"),
                retrieval=RetrievalSettings(enabled=False, remote_fallback=False),
                blast=BlastSettings(enabled=True, database_root=str(root / "blast"), remote_mode="never"),
                domains=DomainSettings(enabled=False),
                alignment=AlignmentSettings(enabled=False),
            )
            pipeline = AutonomousBioPipeline(settings)
            # Explicitly exercise the legacy local prerequisite branch; the
            # production pipeline now injects the hosted Galaxy executor.
            pipeline.domains.executor = None

            with self.assertRaises(RuntimeError):
                pipeline.run("MKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQ", agent_name="hermes", workflow_path=str(workflow))

    def test_domain_annotation_fails_fast_when_heuristic_fallback_is_disabled(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            workflow = root / "hermes.yaml"
            _write_workflow(workflow, output_root=root / "out", confidence_threshold=0.5)
            settings = Settings(
                pipeline=PipelineSettings(output_root=tempdir, workflow_root=tempdir, default_agent="hermes"),
                retrieval=RetrievalSettings(enabled=False, remote_fallback=False),
                blast=BlastSettings(enabled=False),
                domains=DomainSettings(
                    enabled=True,
                    pfam_database=str(root / "domains" / "Pfam-A.hmm"),
                    heuristic_fallback=False,
                ),
                alignment=AlignmentSettings(enabled=False),
            )
            pipeline = AutonomousBioPipeline(settings)
            # Explicitly exercise the legacy local prerequisite branch; the
            # production pipeline now injects the hosted Galaxy executor.
            pipeline.domains.executor = None

            with self.assertRaises(RuntimeError):
                pipeline.run("MKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQ", agent_name="hermes", workflow_path=str(workflow))


def _write_workflow(path: Path, output_root: Path, confidence_threshold: float) -> None:
    path.write_text(
        "\n".join(
            [
                "name: runtime-test",
                f"runtime: {path.stem}",
                "mode: autonomous",
                "entrypoint: bioagent.cli:main",
                "llm: {}",
                "prompt:",
                "  system_prompt_file: prompts/openclaw_system_prompt.txt",
                "state:",
                f"  run_directory: {output_root}",
                "  persist_intermediate_results: true",
                "execution:",
                "  planner: rule-driven",
                "  max_iterations: 4",
                "  retry_failed_steps: 1",
                "  require_local_tools: false",
                "  steps:",
                "    - parse_input",
                "    - resolve_sequence",
                "    - preprocess",
                "    - homology_search",
                "    - hit_analysis",
                "    - domain_annotation",
                "    - function_inference",
                "    - reporting",
                "retrieval:",
                "  strategy: local_first",
                "  sources: [local_mirror, ncbi, ensembl, uniprot]",
                "homology:",
                "  plan_by_sequence_type:",
                "    PROTEIN: [blastp, tblastn]",
                "  databases:",
                "    blastp: nr",
                "    tblastn: nt",
                "  relaxed_filters:",
                "    enabled: true",
                "    evalue_multiplier: 1000.0",
                "    identity_floor: 15.0",
                "    coverage_floor: 20.0",
                "follow_up:",
                f"  confidence_threshold: {confidence_threshold}",
                "  alignment:",
                "    enabled: true",
                "    top_hits: 3",
                "    preferred_program: mafft",
                "tools: []",
                "branching_rules:",
                "  - when: after:homology_search",
                "    if: strict_hit_count == 0 and relaxed_hit_count > 0",
                "    then:",
                "      action: use_relaxed_hits",
                "  - when: after:function_inference",
                f"    if: confidence < {confidence_threshold}",
                "    then:",
                "      action: run_alignment_followup",
            ]
        )
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    unittest.main()
