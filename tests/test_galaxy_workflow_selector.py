from __future__ import annotations

import unittest

from bioagent.agent.hermes_inference import HermesInferenceClient
from bioagent.config import HermesSettings
from bioagent.research.galaxy_workflow_selector import select_galaxy_workflow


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

        hermes.match_workflow_inputs = lambda **kwargs: None  # type: ignore[method-assign]
        hermes.interpret_workflow_outputs = lambda **kwargs: {"output_role_mapping": {"qc_summary": "qc_summary", "differential_expression": "differential_expression", "enrichment": "enrichment", "contrasts": "contrasts"}}  # type: ignore[method-assign]

        result = select_galaxy_workflow(
            topic="tomato root RNA-seq drought stress analysis",
            server_name="base",
            scientific_goal="general_genomics",
            workflow_mapping={"workflow_id": "wf-fallback", "minimum_selection_confidence": 0.7},
            contract={
                "analysis_subtype": "bulk_rnaseq_count_matrix",
                "scientific_goal": "general_genomics",
                "conditions": {"control": ["c1"], "stress": ["s1"]},
                "contrasts": [{"name": "stress_vs_control"}],
                "input_files": {"count_matrix": "/tmp/counts.tsv", "sample_sheet": "/tmp/samples.tsv"},
                "expected_output_roles": ["qc_summary", "differential_expression", "enrichment", "contrasts"],
            },
            discovered_candidates=[
                {"id": "wf-1", "name": "Simple RNA workflow", "annotation": "RNA-seq", "input_labels": ["count matrix", "sample sheet"], "step_count": 4, "published": True, "importable": True},
                {"id": "wf-2", "name": "Bulk RNA-seq differential expression", "annotation": "DESeq count matrix enrichment contrasts qc summary", "input_labels": ["count matrix", "sample sheet"], "step_count": 6, "published": True, "importable": True},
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

        hermes.match_workflow_inputs = lambda **kwargs: None  # type: ignore[method-assign]
        hermes.interpret_workflow_outputs = lambda **kwargs: {"output_role_mapping": {"qc_summary": "qc_summary", "differential_expression": "differential_expression", "enrichment": "enrichment", "contrasts": "contrasts"}}  # type: ignore[method-assign]

        result = select_galaxy_workflow(
            topic="tomato root RNA-seq drought stress analysis",
            server_name="base",
            scientific_goal="general_genomics",
            workflow_mapping={"workflow_id": "wf-fallback", "minimum_selection_confidence": 0.7},
            contract={
                "analysis_subtype": "bulk_rnaseq_count_matrix",
                "scientific_goal": "general_genomics",
                "conditions": {"control": ["c1"], "stress": ["s1"]},
                "contrasts": [{"name": "stress_vs_control"}],
                "input_files": {"count_matrix": "/tmp/counts.tsv", "sample_sheet": "/tmp/samples.tsv"},
                "expected_output_roles": ["qc_summary", "differential_expression", "enrichment", "contrasts"],
            },
            discovered_candidates=[
                {"id": "wf-2", "name": "Bulk RNA-seq differential expression", "annotation": "DESeq count matrix enrichment contrasts qc summary", "input_labels": ["count matrix", "sample sheet"], "step_count": 6, "published": True, "importable": True},
            ],
            hermes=hermes,
        )

        self.assertEqual(result["selection_mode"], "fallback_configured_mapping")
        self.assertEqual(result["selected_workflow_id"], "wf-fallback")
        self.assertEqual(result["fallback_reason"], "low_hermes_confidence")

    def test_selector_handles_singlecell_candidates(self) -> None:
        hermes = HermesInferenceClient(HermesSettings(enabled=True))
        hermes.readiness_probe = lambda: {"ok": True}  # type: ignore[method-assign]
        hermes.match_workflow_inputs = lambda **kwargs: None  # type: ignore[method-assign]
        hermes.interpret_workflow_outputs = lambda **kwargs: {"output_role_mapping": {"qc_summary": "qc_summary", "clusters": "clusters", "marker_genes": "marker_genes"}}  # type: ignore[method-assign]
        hermes.select_workflow = lambda **kwargs: {  # type: ignore[method-assign]
            "selected_workflow_id": "wf-sc",
            "confidence": 0.88,
            "rationale": ["Strong single-cell workflow fit."],
            "rejected_candidates": [],
        }

        result = select_galaxy_workflow(
            topic="single-cell RNA-seq clustering and marker discovery",
            server_name="singlecell",
            scientific_goal="singlecell",
            workflow_mapping={"workflow_id": "", "minimum_selection_confidence": 0.7},
            contract={
                "analysis_subtype": "singlecell_count_matrix",
                "scientific_goal": "singlecell",
                "input_files": {"count_matrix": "/tmp/counts.tsv", "sample_sheet": "/tmp/samples.tsv"},
                "expected_output_roles": ["qc_summary", "clusters", "marker_genes"],
            },
            discovered_candidates=[
                {"id": "wf-sc", "name": "Single cell clustering", "annotation": "scrna clustering marker genes qc summary", "input_labels": ["count matrix", "sample sheet"], "step_count": 8, "published": True, "importable": True},
            ],
            hermes=hermes,
        )

        self.assertEqual(result["selection_mode"], "hermes_selected")
        self.assertEqual(result["selected_workflow_id"], "wf-sc")


if __name__ == "__main__":
    unittest.main()
