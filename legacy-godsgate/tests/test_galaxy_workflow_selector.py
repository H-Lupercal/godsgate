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

    def test_selector_uses_top_metadata_candidate_when_hermes_service_is_unavailable(self) -> None:
        hermes = HermesInferenceClient(HermesSettings(enabled=True))
        hermes.readiness_probe = lambda: {"ok": False}  # type: ignore[method-assign]
        hermes.match_workflow_inputs = lambda **kwargs: None  # type: ignore[method-assign]
        hermes.select_workflow = lambda **kwargs: None  # type: ignore[method-assign]
        hermes.interpret_workflow_outputs = lambda **kwargs: None  # type: ignore[method-assign]

        result = select_galaxy_workflow(
            topic="bulk RNA-seq differential expression",
            server_name="base",
            scientific_goal="general_genomics",
            workflow_mapping={"workflow_id": "bulk_rnaseq_count_matrix", "minimum_selection_confidence": 0.7},
            contract={
                "analysis_subtype": "bulk_rnaseq_count_matrix",
                "scientific_goal": "general_genomics",
                "input_files": {"count_matrix": "/tmp/counts.tsv", "sample_sheet": "/tmp/samples.tsv"},
                "expected_output_roles": ["qc_summary", "differential_expression", "enrichment", "contrasts"],
            },
            discovered_candidates=[
                {
                    "id": "real-wf",
                    "name": "Bulk RNA-seq differential expression qc summary enrichment contrasts",
                    "annotation": "DESeq count matrix sample sheet qc summary differential expression enrichment contrasts",
                    "input_labels": ["count matrix", "sample sheet"],
                    "input_steps": [{"id": "0", "label": "count matrix"}, {"id": "1", "label": "sample sheet"}],
                    "step_count": 8,
                    "published": True,
                    "importable": True,
                    "requires_import": True,
                }
            ],
            hermes=hermes,
        )

        self.assertEqual(result["selection_mode"], "metadata_selected")
        self.assertEqual(result["selected_workflow_id"], "real-wf")
        self.assertEqual(result["input_role_mapping"], {"count_matrix": "0", "sample_sheet": "1"})

    def test_selector_prefers_trusted_registry_entry_over_discovered_candidates(self) -> None:
        hermes = HermesInferenceClient(HermesSettings(enabled=True))
        hermes.readiness_probe = lambda: {"ok": True}  # type: ignore[method-assign]
        hermes.select_workflow = lambda **kwargs: {  # type: ignore[method-assign]
            "selected_workflow_id": "discovered-wf",
            "confidence": 0.95,
            "rationale": ["Discovered candidate looks good."],
            "rejected_candidates": [],
        }
        hermes.match_workflow_inputs = lambda **kwargs: None  # type: ignore[method-assign]
        hermes.interpret_workflow_outputs = lambda **kwargs: None  # type: ignore[method-assign]

        result = select_galaxy_workflow(
            topic="bulk RNA-seq differential expression",
            server_name="base",
            scientific_goal="general_genomics",
            workflow_mapping={"workflow_id": "", "minimum_selection_confidence": 0.7},
            contract={
                "analysis_subtype": "bulk_rnaseq_count_matrix",
                "scientific_goal": "general_genomics",
                "input_files": {"count_matrix": "/tmp/counts.tsv", "sample_sheet": "/tmp/samples.tsv"},
                "expected_output_roles": ["qc_summary", "differential_expression"],
            },
            discovered_candidates=[
                {
                    "id": "discovered-wf",
                    "name": "Discovered Bulk RNA-seq",
                    "annotation": "count matrix sample sheet qc summary differential expression",
                    "input_labels": ["count matrix", "sample sheet"],
                    "step_count": 4,
                    "published": True,
                    "importable": True,
                }
            ],
            registry_entries=[
                {
                    "registry_id": "trusted_bulk",
                    "workflow_id": "trusted-wf",
                    "server_name": "base",
                    "status": "trusted",
                    "source_type": "account",
                    "analysis_subtypes": ["bulk_rnaseq_count_matrix"],
                    "input_role_mapping": {"count_matrix": "0", "sample_sheet": "1"},
                    "output_role_mapping": {"qc_summary": "qc_summary", "differential_expression": "de_results"},
                    "inputs_by": "step_id",
                    "selection_keywords": ["bulk rna-seq", "differential expression"],
                }
            ],
            hermes=hermes,
        )

        self.assertEqual(result["selection_mode"], "registry_trusted")
        self.assertEqual(result["selected_workflow_id"], "trusted-wf")
        self.assertEqual(result["selected_candidate"]["registry_id"], "trusted_bulk")
        self.assertEqual(result["inputs_by"], "step_id")

    def test_selector_accepts_tiered_trusted_registry_entry_and_reports_trust_tier(self) -> None:
        hermes = HermesInferenceClient(HermesSettings(enabled=True))
        hermes.readiness_probe = lambda: {"ok": True}  # type: ignore[method-assign]
        hermes.select_workflow = lambda **kwargs: None  # type: ignore[method-assign]
        hermes.match_workflow_inputs = lambda **kwargs: None  # type: ignore[method-assign]
        hermes.interpret_workflow_outputs = lambda **kwargs: None  # type: ignore[method-assign]

        result = select_galaxy_workflow(
            topic="bulk RNA-seq differential expression",
            server_name="base",
            scientific_goal="general_genomics",
            workflow_mapping={"workflow_id": "", "minimum_selection_confidence": 0.7},
            contract={
                "analysis_subtype": "bulk_rnaseq_count_matrix",
                "scientific_goal": "general_genomics",
                "input_files": {"count_matrix": "/tmp/counts.tsv", "sample_sheet": "/tmp/samples.tsv"},
                "expected_output_roles": ["differential_expression"],
            },
            discovered_candidates=[],
            registry_entries=[
                {
                    "registry_id": "trusted_bulk",
                    "workflow_id": "trusted-wf",
                    "server_name": "base",
                    "status": "trusted_provenance",
                    "trust_tier": "provenance",
                    "source_type": "account",
                    "analysis_subtypes": ["bulk_rnaseq_count_matrix"],
                    "input_role_mapping": {"count_matrix": "0", "sample_sheet": "1"},
                    "output_role_mapping": {"differential_expression": "de_results"},
                    "inputs_by": "step_id",
                }
            ],
            hermes=hermes,
        )

        self.assertEqual(result["selection_mode"], "registry_trusted")
        self.assertEqual(result["selected_workflow_id"], "trusted-wf")
        self.assertEqual(result["trust_tier"], "provenance")
        self.assertEqual(result["selected_candidate"]["trust_tier"], "provenance")

    def test_selector_returns_review_required_for_plausible_untrusted_candidate(self) -> None:
        hermes = HermesInferenceClient(HermesSettings(enabled=True))
        hermes.readiness_probe = lambda: {"ok": False}  # type: ignore[method-assign]
        hermes.match_workflow_inputs = lambda **kwargs: None  # type: ignore[method-assign]
        hermes.select_workflow = lambda **kwargs: None  # type: ignore[method-assign]
        hermes.interpret_workflow_outputs = lambda **kwargs: None  # type: ignore[method-assign]

        result = select_galaxy_workflow(
            topic="bulk RNA-seq differential expression",
            server_name="base",
            scientific_goal="general_genomics",
            workflow_mapping={"workflow_id": "", "minimum_selection_confidence": 0.7},
            contract={
                "analysis_subtype": "bulk_rnaseq_count_matrix",
                "scientific_goal": "general_genomics",
                "input_files": {"count_matrix": "/tmp/counts.tsv", "sample_sheet": "/tmp/samples.tsv"},
                "expected_output_roles": ["qc_summary", "differential_expression", "enrichment", "contrasts"],
            },
            discovered_candidates=[
                {
                    "id": "review-wf",
                    "name": "Bulk RNA-seq differential expression qc summary enrichment contrasts",
                    "annotation": "DESeq count matrix sample sheet qc summary differential expression enrichment contrasts",
                    "input_labels": ["count matrix", "sample sheet"],
                    "input_steps": [{"id": "0", "label": "count matrix"}, {"id": "1", "label": "sample sheet"}],
                    "step_count": 8,
                    "published": True,
                    "importable": True,
                    "requires_import": True,
                }
            ],
            registry_entries=[],
            review_required_for_untrusted=True,
            hermes=hermes,
        )

        self.assertEqual(result["selection_mode"], "workflow_review_required")
        self.assertEqual(result["selected_workflow_id"], "")
        self.assertEqual(result["fallback_reason"], "untrusted_candidate_requires_review")
        self.assertEqual(result["selected_candidate"]["candidate_id"], "review-wf")

    def test_selector_uses_review_required_for_untrusted_candidate_with_incomplete_outputs(self) -> None:
        hermes = HermesInferenceClient(HermesSettings(enabled=True))
        hermes.readiness_probe = lambda: {"ok": False}  # type: ignore[method-assign]
        hermes.match_workflow_inputs = lambda **kwargs: None  # type: ignore[method-assign]
        hermes.select_workflow = lambda **kwargs: None  # type: ignore[method-assign]
        hermes.interpret_workflow_outputs = lambda **kwargs: None  # type: ignore[method-assign]

        result = select_galaxy_workflow(
            topic="bulk RNA-seq differential expression",
            server_name="base",
            scientific_goal="general_genomics",
            workflow_mapping={"workflow_id": ""},
            contract={
                "analysis_subtype": "bulk_rnaseq_count_matrix",
                "scientific_goal": "general_genomics",
                "input_files": {"count_matrix": "/tmp/counts.tsv", "sample_sheet": "/tmp/samples.tsv"},
                "expected_output_roles": ["qc_summary", "differential_expression", "enrichment"],
            },
            discovered_candidates=[
                {
                    "id": "needs-review-wf",
                    "name": "Bulk RNA-seq differential expression",
                    "annotation": "DESeq count matrix sample sheet qc summary",
                    "input_labels": ["count matrix", "sample sheet"],
                    "input_steps": [{"id": "0", "label": "count matrix"}, {"id": "1", "label": "sample sheet"}],
                    "step_count": 6,
                    "published": True,
                    "importable": True,
                    "requires_import": True,
                }
            ],
            registry_entries=[],
            review_required_for_untrusted=True,
            hermes=hermes,
        )

        self.assertEqual(result["selection_mode"], "workflow_review_required")
        self.assertIn("enrichment", result["missing_expected_output_roles"])


if __name__ == "__main__":
    unittest.main()
