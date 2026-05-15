from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from bioagent.config import AlignmentSettings, BlastSettings, DomainSettings, PipelineSettings, RetrievalSettings, Settings
from bioagent.controller import AutonomousBioPipeline
from bioagent.models import BlastHit, FunctionHypothesis, SequenceRecord, SequenceType


class _FakeHomologyEngine:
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
        }


class _FakeDomainAnnotator:
    def annotate(self, record: SequenceRecord, hits: list[BlastHit]) -> list:
        return []


class _FakeInferenceEngine:
    def __init__(self) -> None:
        self.alignment_calls: list[object] = []

    def infer(self, record, hits, domains, consensus_terms, alignment_summary=None):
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
    def run(self, sequences, program=None):
        return ">query\nMKTAYIAKQ\n>P99999\nMKTAYIAKQ\n"


class ControllerWorkflowTests(unittest.TestCase):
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

    def test_homology_search_fails_fast_when_required_blast_db_is_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            workflow = root / "hermes.yaml"
            _write_workflow(workflow, output_root=root / "out", confidence_threshold=0.5)
            settings = Settings(
                pipeline=PipelineSettings(output_root=tempdir, workflow_root=tempdir, default_agent="hermes"),
                retrieval=RetrievalSettings(enabled=False, remote_fallback=False),
                blast=BlastSettings(enabled=True, database_root=str(root / "blast")),
                domains=DomainSettings(enabled=False),
                alignment=AlignmentSettings(enabled=False),
            )
            pipeline = AutonomousBioPipeline(settings)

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
