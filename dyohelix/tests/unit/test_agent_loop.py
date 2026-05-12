import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from protein_function_agent.models.schemas import RunOptions, ToolResult
from protein_function_agent.services.run_service import ProteinFunctionAgent
from protein_function_agent.tools.sequence_classifier import ClassifySequenceTool


PROTEIN = "MTEYKLVVVGAGGVGKSALTIQLIQNHFVDEYDPTIEDSYRKQVVIDGETCLLDILDTAG"


class FakeRouter:
    def __init__(self) -> None:
        self.classifier = ClassifySequenceTool()
        self.calls: list[str] = []

    def call(self, name: str, arguments: dict):
        self.calls.append(name)
        if name == "classify_sequence":
            return self.classifier.run(**arguments)
        if name == "run_homology_search":
            return ToolResult(
                name=name,
                ok=True,
                content={
                    "hits": [
                        {
                            "rank": 1,
                            "id": "P01116",
                            "accession": "P01116",
                            "name": "GTPase KRas OS=Homo sapiens",
                            "identity_percent": 98.5,
                            "query_coverage": 0.99,
                            "evalue": 1e-80,
                            "bitscore": 420.0,
                        }
                    ],
                    "search_metadata": {"rid": "fake-rid", "url": "https://blast.ncbi.nlm.nih.gov/Blast.cgi"},
                },
            )
        if name == "run_domain_search":
            return ToolResult(
                name=name,
                ok=True,
                content={
                    "domains": [
                        {
                            "id": "IPR027417",
                            "name": "P-loop containing nucleoside triphosphate hydrolase",
                            "description": "NTP hydrolase fold",
                            "pathways": [],
                            "go_terms": [{"term": "F:GTP binding"}],
                        }
                    ],
                    "job": {"job_id": "fake-job", "url": "https://www.ebi.ac.uk/Tools/services/rest/iprscan5"},
                },
            )
        if name == "fetch_annotation_context":
            return ToolResult(
                name=name,
                ok=True,
                content={
                    "annotations": [
                        {
                            "source": "UniProtKB",
                            "primary_id": "P01116",
                            "name": "GTPase KRas",
                            "organism": "Homo sapiens",
                            "function_comments": [
                                "Ras proteins bind GDP/GTP and possess intrinsic GTPase activity."
                            ],
                            "keywords": ["GTP-binding", "Signal transduction"],
                            "go_terms": [
                                {"id": "GO:0005525", "term": "F:GTP binding"},
                                {"id": "GO:0007165", "term": "P:signal transduction"},
                            ],
                        }
                    ]
                },
            )
        if name == "fetch_literature_context":
            return ToolResult(name=name, ok=True, content={"papers": []})
        return ToolResult(name=name, ok=False, content={}, error=f"unexpected tool {name}")


class AgentLoopTests(unittest.TestCase):
    def test_agent_returns_ranked_confident_hypotheses(self) -> None:
        router = FakeRouter()
        agent = ProteinFunctionAgent(router=router)  # type: ignore[arg-type]

        report = agent.analyze(
            raw_input=PROTEIN,
            organism_hint="Homo sapiens",
            options=RunOptions(max_iterations=5, confidence_threshold=0.8),
        )

        self.assertEqual(report.status, "confident_result")
        self.assertIsNotNone(report.best_hypothesis_id)
        self.assertTrue(report.hypotheses)
        self.assertGreaterEqual(report.hypotheses[0].confidence, 0.8)
        self.assertIn("run_homology_search", router.calls)
        self.assertIn("run_domain_search", router.calls)
        self.assertIn("fetch_annotation_context", router.calls)
        self.assertTrue({"family", "mechanistic_function"} <= {item.kind for item in report.hypotheses})

    def test_agent_abstains_when_online_disabled_and_only_raw_sequence_available(self) -> None:
        router = FakeRouter()
        agent = ProteinFunctionAgent(router=router)  # type: ignore[arg-type]

        report = agent.analyze(
            raw_input=PROTEIN,
            options=RunOptions(max_iterations=5, confidence_threshold=0.8, online=False),
        )

        self.assertEqual(report.status, "abstained")
        self.assertIsNotNone(report.abstention_reason)
        self.assertIn("Online evidence gathering was disabled for this run.", report.limitations)

    def test_truncated_input_fails_with_input_validation_category(self) -> None:
        router = FakeRouter()
        agent = ProteinFunctionAgent(router=router)  # type: ignore[arg-type]

        report = agent.analyze(
            raw_input="ATGGCTGCT...",
            options=RunOptions(max_iterations=5, confidence_threshold=0.8),
        )

        self.assertEqual(report.status, "failed")
        self.assertEqual(report.failure_category, "input_validation")
        self.assertIn("appears truncated", report.outcome_explanation or "")
        self.assertFalse(router.calls)

    def test_multiple_sequence_candidates_fail_before_tools_run(self) -> None:
        router = FakeRouter()
        agent = ProteinFunctionAgent(router=router)  # type: ignore[arg-type]

        report = agent.analyze(
            raw_input=">first\nATGGCTGCTTAA\n>second\nATGCCGGAATAA",
            options=RunOptions(max_iterations=5, confidence_threshold=0.8),
        )

        self.assertEqual(report.status, "failed")
        self.assertEqual(report.failure_category, "input_validation")
        self.assertIn("Multiple sequence candidates detected", report.outcome_explanation or "")
        self.assertFalse(router.calls)


if __name__ == "__main__":
    unittest.main()
