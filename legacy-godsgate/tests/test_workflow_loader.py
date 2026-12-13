from __future__ import annotations

from pathlib import Path
import unittest

from bioagent.workflow import load_workflow
from bioagent.workflow.loader import _fallback_yaml_mapping


class WorkflowLoaderTests(unittest.TestCase):
    def test_fallback_parser_handles_repo_workflow_shapes(self) -> None:
        openclaw = _fallback_yaml_mapping(Path("configs/openclaw_workflow.yaml").read_text(encoding="utf-8"))
        hermes = _fallback_yaml_mapping(Path("configs/hermes_workflow.yaml").read_text(encoding="utf-8"))

        self.assertEqual(openclaw["runtime"], "openclaw")
        self.assertEqual(hermes["runtime"], "hermes")
        self.assertEqual(openclaw["tools"][0]["name"], "fetch_ncbi_data")
        self.assertEqual(openclaw["tools"][0]["callable"], "bioagent.tools.registry:fetch_ncbi_data")
        self.assertEqual(openclaw["branching_rules"][0]["then"]["action"], "use_relaxed_hits")
        self.assertEqual(hermes["branching_rules"][1]["then"]["action"], "run_alignment_followup")

    def test_repo_workflows_load_with_expected_runtime_metadata(self) -> None:
        openclaw = load_workflow(Path("configs/openclaw_workflow.yaml"))
        hermes = load_workflow(Path("configs/hermes_workflow.yaml"))

        self.assertEqual(openclaw.runtime, "openclaw")
        self.assertEqual(hermes.runtime, "hermes")
        self.assertEqual(openclaw.llm.get("provider"), "hermes")
        self.assertEqual(hermes.llm.get("provider"), "hermes")
        self.assertIn("homology_search", openclaw.execution.steps)
        self.assertIn("local_mirror", openclaw.retrieval.sources)
        self.assertIn("ncbi", hermes.retrieval.sources)


if __name__ == "__main__":
    unittest.main()
