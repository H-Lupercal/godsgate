from __future__ import annotations

import unittest

from bioagent.agent.hermes_inference import HermesInferenceClient
from bioagent.config import HermesSettings
from bioagent.research.galaxy_workflow_selector import select_bulk_rnaseq_workflow


class WorkflowSelectorTests(unittest.TestCase):
    def test_selector_uses_hermes_choice_when_confident(self) -> None:
        hermes = HermesInferenceClient(HermesSettings(enabled=True))
        hermes.readiness_probe = lambda: {"ok": True}  # type: ignore[method-assign]
        hermes.select_workflow = lambda **kwargs: {  # type: ignore[method-assign]
            "selected_workflow_id": "wf-2",
            "confidence": 0.91,
            "rationale": ["Best fit for count-matrix differential expression."],
            "rejected_candidates": [],
        }

        result = select_bulk_rnaseq_workflow(
            topic="tomato root RNA-seq drought stress analysis",
            server_name="base",
            workflow_mapping={"workflow_id": "wf-fallback", "minimum_selection_confidence": 0.7},
            contract={"analysis_subtype": "bulk_rnaseq_count_matrix", "conditions": {"control": ["c1"], "stress": ["s1"]}, "contrasts": [{"name": "stress_vs_control"}]},
            discovered_candidates=[
                {"id": "wf-1", "name": "Simple RNA workflow", "annotation": "RNA-seq", "input_labels": ["count matrix", "sample sheet"], "step_count": 4, "published": True, "importable": True},
                {"id": "wf-2", "name": "Bulk RNA-seq differential expression", "annotation": "DESeq count matrix enrichment", "input_labels": ["count matrix", "sample metadata"], "step_count": 6, "published": True, "importable": True},
            ],
            hermes=hermes,
        )

        self.assertEqual(result["selection_mode"], "hermes_selected")
        self.assertEqual(result["selected_workflow_id"], "wf-2")
        self.assertGreater(result["workflow_selection_confidence"], 0.7)

    def test_selector_falls_back_on_low_confidence(self) -> None:
        hermes = HermesInferenceClient(HermesSettings(enabled=True))
        hermes.readiness_probe = lambda: {"ok": True}  # type: ignore[method-assign]
        hermes.select_workflow = lambda **kwargs: {  # type: ignore[method-assign]
            "selected_workflow_id": "wf-2",
            "confidence": 0.31,
            "rationale": ["Unsure."],
            "rejected_candidates": [],
        }

        result = select_bulk_rnaseq_workflow(
            topic="tomato root RNA-seq drought stress analysis",
            server_name="base",
            workflow_mapping={"workflow_id": "wf-fallback", "minimum_selection_confidence": 0.7},
            contract={"analysis_subtype": "bulk_rnaseq_count_matrix", "conditions": {"control": ["c1"], "stress": ["s1"]}, "contrasts": [{"name": "stress_vs_control"}]},
            discovered_candidates=[
                {"id": "wf-2", "name": "Bulk RNA-seq differential expression", "annotation": "DESeq count matrix enrichment", "input_labels": ["count matrix", "sample metadata"], "step_count": 6, "published": True, "importable": True},
            ],
            hermes=hermes,
        )

        self.assertEqual(result["selection_mode"], "fallback_configured_mapping")
        self.assertEqual(result["selected_workflow_id"], "wf-fallback")
        self.assertEqual(result["fallback_reason"], "low_hermes_confidence")


if __name__ == "__main__":
    unittest.main()
