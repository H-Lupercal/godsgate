import os
import tempfile
import unittest

from protein_function_agent.app.main import _read_input
from protein_function_agent.models.schemas import RunOptions, ToolCall, ToolResult
from protein_function_agent.services.run_service import ProteinFunctionAgent
from protein_function_agent.tools.sequence_classifier import ClassifySequenceTool


RAW_PROTEIN = "MTEYKLVVVGAGGVGKSALTIQLIQNHFVDEYDPTIEDSYRKQVVIDGETCLLDILDTAG"


class SequenceArtifactTests(unittest.TestCase):
    def test_raw_sequence_can_drive_file_based_internal_step_without_user_file(self) -> None:
        router = _ArtifactRouter()
        planner = _ArtifactPlanner()
        report = ProteinFunctionAgent(router=router, planner=planner).analyze(  # type: ignore[arg-type]
            raw_input=RAW_PROTEIN,
            options=RunOptions(max_iterations=2, confidence_threshold=0.8),
        )

        self.assertIsNotNone(router.seen_path)
        self.assertFalse(os.path.exists(router.seen_path or ""))
        self.assertTrue((router.seen_text or "").startswith(">pfa_protein_"))
        self.assertIn("MTEYKLVVVGAGG", router.seen_text or "")
        self.assertTrue(any(item.event == "temporary_sequence_artifact_created" for item in report.trace))
        self.assertTrue(any(item.event == "temporary_sequence_artifact_cleaned" for item in report.trace))

    def test_temporary_artifact_is_cleaned_after_failure(self) -> None:
        router = _FailingArtifactRouter()
        planner = _ArtifactPlanner()
        report = ProteinFunctionAgent(router=router, planner=planner).analyze(  # type: ignore[arg-type]
            raw_input=RAW_PROTEIN,
            options=RunOptions(max_iterations=2, confidence_threshold=0.8),
        )

        self.assertEqual(report.status, "failed")
        self.assertIsNotNone(router.seen_path)
        self.assertFalse(os.path.exists(router.seen_path or ""))
        self.assertTrue(any(item.event == "temporary_sequence_artifact_cleaned" for item in report.trace))

    def test_input_file_behavior_is_unchanged(self) -> None:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as handle:
            handle.write(RAW_PROTEIN)
            path = handle.name
        try:
            self.assertEqual(_read_input(None, path), RAW_PROTEIN)
        finally:
            os.unlink(path)


class _ArtifactPlanner:
    def plan(self, **kwargs):
        iteration = kwargs.get("iteration", 0)
        if iteration > 0:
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


class _ArtifactRouter:
    def __init__(self) -> None:
        self.classifier = ClassifySequenceTool()
        self.seen_path: str | None = None
        self.seen_text: str | None = None

    def call(self, name: str, arguments: dict):
        if name == "classify_sequence":
            return self.classifier.run(**arguments)
        if name == "run_browser_pipeline":
            path = arguments["input_artifacts"]["sequence_file"]
            self.seen_path = path
            with open(path, "r", encoding="utf-8") as handle:
                self.seen_text = handle.read()
            return ToolResult(
                name=name,
                ok=True,
                content={"execution_summary": {"accepted": True}, "links": [], "parsed_results": []},
            )
        return ToolResult(name=name, ok=False, content={}, error=f"unexpected tool {name}")


class _FailingArtifactRouter(_ArtifactRouter):
    def call(self, name: str, arguments: dict):
        if name != "run_browser_pipeline":
            return super().call(name, arguments)
        path = arguments["input_artifacts"]["sequence_file"]
        self.seen_path = path
        with open(path, "r", encoding="utf-8") as handle:
            self.seen_text = handle.read()
        raise RuntimeError("simulated file-based step failure")


if __name__ == "__main__":
    unittest.main()
