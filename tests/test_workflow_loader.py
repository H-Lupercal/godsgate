from __future__ import annotations

from pathlib import Path
import unittest

from bioagent.workflow import load_workflow


class WorkflowLoaderTests(unittest.TestCase):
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
