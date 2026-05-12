import os
import time
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from protein_function_agent.models.schemas import RunOptions, ToolCall, ToolResult
from protein_function_agent.services.run_service import BatchLifecycleService, ProteinFunctionAgent
from protein_function_agent.storage.repositories import InMemoryRunRepository
from protein_function_agent.tools.sequence_classifier import ClassifySequenceTool


PROTEIN = "MTEYKLVVVGAGGVGKSALTIQLIQNHFVDEYDPTIEDSYRKQV"
TIMEOUT_PROTEIN = "M" + "Q" * 80
DNA = "ATG" + "GCT" * 40 + "TAA"
RNA = "AUG" + "GCU" * 40 + "UAA"


class BatchLifecycleTests(unittest.TestCase):
    def test_multiple_mixed_inputs_are_submitted_as_independent_runs(self) -> None:
        repository = InMemoryRunRepository()
        service = BatchLifecycleService(
            agent=ProteinFunctionAgent(router=_BatchRouter()),  # type: ignore[arg-type]
            repository=repository,
            max_concurrent_runs=3,
        )

        batch_id = service.submit(
            inputs=[
                {"input": "P01116", "metadata": {"label": "accession"}},
                {"input": DNA, "metadata": {"label": "dna"}},
                {"input": RNA, "metadata": {"label": "rna"}},
                {"input": PROTEIN, "metadata": {"label": "protein"}},
            ],
            options=RunOptions(max_iterations=5, confidence_threshold=0.8),
        )
        report = _wait_for_batch(service, batch_id)

        self.assertEqual(report["status"], "completed")
        self.assertEqual(report["total_runs"], 4)
        self.assertEqual(report["accepted_count"], 4)
        self.assertEqual(report["abstained_count"], 0)
        self.assertEqual(report["failed_count"], 0)
        self.assertEqual({item["metadata"]["label"] for item in report["runs"]}, {"accession", "dna", "rna", "protein"})

    def test_invalid_input_and_timeout_do_not_break_other_runs(self) -> None:
        repository = InMemoryRunRepository()
        service = BatchLifecycleService(
            agent=ProteinFunctionAgent(router=_BatchRouter(timeout_sequence=TIMEOUT_PROTEIN)),  # type: ignore[arg-type]
            repository=repository,
            max_concurrent_runs=3,
        )

        batch_id = service.submit(
            inputs=[
                {"input": PROTEIN, "metadata": {"label": "success"}},
                {"input": "ATGGCT...", "metadata": {"label": "invalid"}},
                {"input": TIMEOUT_PROTEIN, "metadata": {"label": "timeout"}},
            ],
            options=RunOptions(max_iterations=4, confidence_threshold=0.8),
        )
        report = _wait_for_batch(service, batch_id)
        by_label = {item["metadata"]["label"]: item for item in report["runs"]}

        self.assertEqual(report["status"], "completed_with_failures")
        self.assertEqual(report["accepted_count"], 1)
        self.assertEqual(report["failed_count"], 1)
        self.assertEqual(report["timeout_count"], 1)
        self.assertEqual(by_label["success"]["status"], "confident_result")
        self.assertEqual(by_label["invalid"]["failure_category"], "input_validation")
        self.assertEqual(by_label["timeout"]["failure_category"], "search_timeout")

    def test_batch_runs_keep_temporary_artifacts_isolated_and_cleaned(self) -> None:
        router = _ArtifactBatchRouter()
        service = BatchLifecycleService(
            agent=ProteinFunctionAgent(router=router, planner=_ArtifactPlanner()),  # type: ignore[arg-type]
            repository=InMemoryRunRepository(),
            max_concurrent_runs=2,
        )

        batch_id = service.submit(
            inputs=[{"input": PROTEIN}, {"input": "M" + "G" * 50}],
            options=RunOptions(max_iterations=2, confidence_threshold=0.8),
        )
        report = _wait_for_batch(service, batch_id)

        self.assertEqual(report["total_runs"], 2)
        self.assertEqual(len(router.seen_paths), 2)
        self.assertEqual(len(set(router.seen_paths)), 2)
        self.assertTrue(all(not os.path.exists(path) for path in router.seen_paths))


def _wait_for_batch(service: BatchLifecycleService, batch_id: str) -> dict:
    deadline = time.time() + 5
    while time.time() < deadline:
        report = service.get(batch_id)
        if report and report["status"] not in {"queued", "running"}:
            return report
        time.sleep(0.02)
    raise AssertionError("batch did not finish in time")


class _BatchRouter:
    def __init__(self, timeout_sequence: str | None = None) -> None:
        self.classifier = ClassifySequenceTool()
        self.timeout_sequence = timeout_sequence

    def call(self, name: str, arguments: dict):
        if name == "classify_sequence":
            return self.classifier.run(**arguments)
        if name == "resolve_identifier":
            return ToolResult(
                name=name,
                ok=True,
                content={
                    "candidate_records": [
                        {
                            "rank": 1,
                            "primary_id": arguments["identifier"],
                            "type": "protein",
                            "source": "UniProtKB",
                            "name": "GTPase KRas",
                            "organism": "Homo sapiens",
                            "protein_sequence": PROTEIN,
                            "reviewed": True,
                        }
                    ]
                },
            )
        if name == "run_homology_search":
            if self.timeout_sequence and arguments.get("sequence") == self.timeout_sequence:
                return ToolResult(
                    name=name,
                    ok=False,
                    content={
                        "failure_category": "search_timeout",
                        "trace_events": [
                            {
                                "event": "search_timeout_reached",
                                "summary": "BLAST timeout reached.",
                                "parameters": {"database": "nr"},
                            }
                        ],
                        "search_metadata": {"final_outcome": "search_timeout", "runs": [{"outcome": "timeout"}]},
                    },
                    error="BLAST did not finish within 90 seconds",
                )
            return ToolResult(
                name=name,
                ok=True,
                content={
                    "hits": [
                        {
                            "rank": 1,
                            "id": "P01116",
                            "accession": "P01116",
                            "name": "GTPase KRas",
                            "organism": "Homo sapiens",
                            "identity_percent": 98.5,
                            "query_coverage": 0.99,
                            "evalue": 1e-80,
                            "bitscore": 420.0,
                        }
                    ],
                    "search_metadata": {"rid": "batch-rid"},
                },
            )
        if name == "run_domain_search":
            if self.timeout_sequence and arguments.get("protein_sequence") == self.timeout_sequence:
                return ToolResult(name=name, ok=True, content={"domains": [], "job": {"job_id": "none"}})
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
                    "job": {"job_id": "batch-job"},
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
                            "function_comments": ["Ras proteins bind GDP/GTP and possess intrinsic GTPase activity."],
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


class _ArtifactPlanner:
    def plan(self, **kwargs):
        if kwargs.get("iteration", 0) > 0:
            return []
        return [
            ToolCall(
                name="run_browser_pipeline",
                arguments={
                    "pipeline_target": "file-needing-step",
                    "input_artifacts": {"sequence_file": {"artifact": "normalized_sequence_file"}},
                    "parameters": {},
                },
                reason="Internal file-based step requested a normalized sequence artifact.",
            )
        ]


class _ArtifactBatchRouter:
    def __init__(self) -> None:
        self.classifier = ClassifySequenceTool()
        self.seen_paths: list[str] = []

    def call(self, name: str, arguments: dict):
        if name == "classify_sequence":
            return self.classifier.run(**arguments)
        if name == "run_browser_pipeline":
            path = arguments["input_artifacts"]["sequence_file"]
            self.seen_paths.append(path)
            with open(path, "r", encoding="utf-8") as handle:
                handle.read()
            return ToolResult(
                name=name,
                ok=True,
                content={"execution_summary": {"accepted": True}, "links": [], "parsed_results": []},
            )
        return ToolResult(name=name, ok=False, content={}, error=f"unexpected tool {name}")


if __name__ == "__main__":
    unittest.main()
