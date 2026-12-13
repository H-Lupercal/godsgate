from __future__ import annotations

import unittest

from bioagent.galaxy_capabilities import (
    GalaxyCapabilityCandidate,
    discover_galaxy_capabilities,
    plan_galaxy_execution,
)


class _FakeGalaxyClient:
    def discover_workflow_candidates(self, analysis_type: str) -> list[dict[str, object]]:
        return [
            {
                "id": "wf-1",
                "name": "Bulk RNA-seq differential expression",
                "source": "published",
                "owner": "iwc",
                "published": True,
                "importable": True,
                "requires_import": True,
                "input_steps": [{"id": "0", "label": "count matrix"}, {"id": "1", "label": "sample sheet"}],
            }
        ]

    def discover_tool_candidates(self, analysis_type: str) -> list[dict[str, object]]:
        return [
            {
                "id": "toolshed.g2.bx.psu.edu/repos/iuc/deseq2/deseq2/2.11.40.8",
                "name": "DESeq2",
                "section": "RNA Analysis",
                "description": "Differential expression from count matrix",
                "inputs": {"count_matrix": {"type": "data"}, "sample_sheet": {"type": "data"}},
            },
            {
                "id": "proteomics_expression",
                "name": "Protein expression profiler",
                "section": "Proteomics",
                "description": "Expression is a shared word but this is not RNA-seq.",
                "inputs": {"mzml": {"type": "data"}},
            },
        ]


class GalaxyCapabilityTests(unittest.TestCase):
    def test_workflow_and_tool_candidates_share_execution_fields(self) -> None:
        workflow = GalaxyCapabilityCandidate.from_workflow(
            workflow_id="wf-1",
            name="RNA-seq workflow",
            source="published",
            owner="iwc",
            input_steps=[{"id": "0", "label": "count matrix"}],
            missing_tools=[],
            published=True,
            importable=True,
            requires_import=True,
        )
        tool = GalaxyCapabilityCandidate.from_tool(
            tool_id="toolshed.g2.bx.psu.edu/repos/iuc/deseq2/deseq2/2.11.40.8",
            name="DESeq2",
            section="RNA Analysis",
            description="Differential expression from count matrix",
            inputs={"count_matrix": {"type": "data"}, "factor": {"type": "text"}},
        )

        self.assertEqual(workflow.capability_type, "workflow")
        self.assertEqual(workflow.capability_id, "wf-1")
        self.assertTrue(workflow.runnable)
        self.assertEqual(tool.capability_type, "tool")
        self.assertTrue(tool.capability_id.endswith("/deseq2/2.11.40.8"))
        self.assertTrue(tool.runnable)

    def test_discovery_combines_workflows_and_filters_false_positive_tools(self) -> None:
        candidates = discover_galaxy_capabilities(_FakeGalaxyClient(), "bulk_rnaseq_count_matrix")

        ids = {candidate.capability_id for candidate in candidates}
        types = {candidate.capability_type for candidate in candidates}

        self.assertEqual(types, {"workflow", "tool"})
        self.assertIn("wf-1", ids)
        self.assertIn("toolshed.g2.bx.psu.edu/repos/iuc/deseq2/deseq2/2.11.40.8", ids)
        self.assertNotIn("proteomics_expression", ids)

    def test_discovery_includes_prokaryotic_annotation_tools(self) -> None:
        class _AnnotationClient:
            def discover_workflow_candidates(self, analysis_type: str) -> list[dict[str, object]]:
                return []

            def discover_tool_candidates(self, analysis_type: str) -> list[dict[str, object]]:
                return [
                    {
                        "id": "toolshed.g2.bx.psu.edu/repos/iuc/bakta/bakta/1.9.4+galaxy0",
                        "name": "Bakta",
                        "section": "Genome annotation",
                        "description": "Rapid prokaryotic genome annotation from FASTA",
                        "inputs": {"input_fasta": {"type": "data"}},
                    },
                    {
                        "id": "maker",
                        "name": "MAKER eukaryotic annotation",
                        "section": "Genome annotation",
                        "description": "Eukaryotic genome annotation",
                        "inputs": {"genome": {"type": "data"}},
                    },
                ]

        candidates = discover_galaxy_capabilities(_AnnotationClient(), "genome_annotation_prokaryotic")

        self.assertEqual([candidate.name for candidate in candidates], ["Bakta"])

    def test_discovery_normalizes_bioblend_list_inputs(self) -> None:
        class _ListInputGalaxyClient(_FakeGalaxyClient):
            def discover_tool_candidates(self, analysis_type: str) -> list[dict[str, object]]:
                return [
                    {
                        "id": "toolshed.g2.bx.psu.edu/repos/iuc/deseq2/deseq2/2.11.40.8",
                        "name": "DESeq2",
                        "section": "RNA Analysis",
                        "description": "Differential expression from count matrix",
                        "inputs": [
                            {
                                "name": "select_data",
                                "type": "conditional",
                                "cases": [
                                    {
                                        "value": "single_table",
                                        "inputs": [
                                            {"name": "count_matrix", "type": "data"},
                                            {"name": "sample_sheet", "type": "data"},
                                        ],
                                    }
                                ],
                            }
                        ],
                    }
                ]

        candidates = discover_galaxy_capabilities(_ListInputGalaxyClient(), "bulk_rnaseq_count_matrix")
        tool = next(candidate for candidate in candidates if candidate.capability_type == "tool")

        self.assertIn("select_data", tool.tool_inputs)
        self.assertIn("count_matrix", tool.tool_inputs)
        self.assertIn("sample_sheet", tool.tool_inputs)

    def test_planner_prefers_trusted_workflow_over_supported_tool(self) -> None:
        plan = plan_galaxy_execution(
            analysis_subtype="bulk_rnaseq_count_matrix",
            contract={"input_files": {"count_matrix": "/tmp/counts.tsv", "sample_sheet": "/tmp/samples.tsv"}},
            candidates=[
                GalaxyCapabilityCandidate.from_workflow(
                    workflow_id="trusted-wf",
                    name="Trusted bulk RNA-seq workflow",
                    source="registry",
                    input_steps=[{"id": "0", "label": "count matrix"}, {"id": "1", "label": "sample sheet"}],
                    metadata={
                        "selection_mode": "registry_trusted",
                        "input_role_mapping": {"count_matrix": "0", "sample_sheet": "1"},
                        "output_role_mapping": {"differential_expression": "de_results"},
                        "inputs_by": "step_id",
                    },
                ),
                GalaxyCapabilityCandidate.from_tool(
                    tool_id="deseq2",
                    name="DESeq2",
                    section="RNA Analysis",
                    description="Differential expression from count matrix",
                    inputs={"count_matrix": {"type": "data"}, "sample_sheet": {"type": "data"}},
                ),
            ],
            policy={"allow_high_confidence_tools": True},
        )

        self.assertEqual(plan.execution_kind, "workflow")
        self.assertEqual(plan.capability_id, "trusted-wf")
        self.assertTrue(plan.auto_run_eligible)
        self.assertEqual(plan.input_bindings, {"count_matrix": "0", "sample_sheet": "1"})

    def test_planner_blocks_provenance_workflow_when_validation_required_for_result_roles(self) -> None:
        candidate = GalaxyCapabilityCandidate.from_workflow(
            workflow_id="trusted-wf",
            name="Trusted bulk RNA-seq workflow",
            source="registry",
            input_steps=[{"id": "0", "label": "count matrix"}, {"id": "1", "label": "sample sheet"}],
            metadata={
                "selection_mode": "registry_trusted",
                "trust_tier": "provenance",
                "input_role_mapping": {"count_matrix": "0", "sample_sheet": "1"},
                "output_role_mapping": {"differential_expression": "de_results"},
                "inputs_by": "step_id",
            },
        )

        default_plan = plan_galaxy_execution(
            analysis_subtype="bulk_rnaseq_count_matrix",
            contract={"input_files": {"count_matrix": "/tmp/counts.tsv", "sample_sheet": "/tmp/samples.tsv"}},
            candidates=[candidate],
            policy={"allow_high_confidence_tools": True},
        )
        gated_plan = plan_galaxy_execution(
            analysis_subtype="bulk_rnaseq_count_matrix",
            contract={"input_files": {"count_matrix": "/tmp/counts.tsv", "sample_sheet": "/tmp/samples.tsv"}},
            candidates=[candidate],
            policy={
                "allow_high_confidence_tools": True,
                "require_validation_for_result_roles": True,
                "result_bearing_output_roles": ["differential_expression"],
            },
        )

        self.assertEqual(default_plan.execution_kind, "workflow")
        self.assertTrue(default_plan.auto_run_eligible)
        self.assertEqual(gated_plan.execution_kind, "workflow_review_required")
        self.assertEqual(gated_plan.blocking_issues, ["workflow_validation_required"])
        self.assertTrue(gated_plan.review_required)

    def test_planner_requires_review_for_discovered_untrusted_tool(self) -> None:
        plan = plan_galaxy_execution(
            analysis_subtype="bulk_rnaseq_count_matrix",
            contract={
                "input_files": {"count_matrix": "/tmp/counts.tsv", "sample_sheet": "/tmp/samples.tsv"},
                "contrasts": [{"condition_a": "control", "condition_b": "stress", "name": "stress_vs_control"}],
            },
            candidates=[
                GalaxyCapabilityCandidate.from_workflow(
                    workflow_id="vague-wf",
                    name="Expression workflow",
                    source="published",
                    input_steps=[{"id": "0", "label": "expression data"}],
                    published=True,
                    importable=True,
                    requires_import=True,
                    metadata={"selection_mode": "workflow_review_required"},
                ),
                GalaxyCapabilityCandidate.from_tool(
                    tool_id="toolshed.g2.bx.psu.edu/repos/iuc/deseq2/deseq2/2.11.40.8",
                    name="DESeq2",
                    section="RNA Analysis",
                    description="Differential expression from count matrix",
                    inputs={"count_matrix": {"type": "data"}, "sample_sheet": {"type": "data"}},
                ),
            ],
            policy={"allow_high_confidence_tools": True},
        )

        self.assertEqual(plan.execution_kind, "tool_review_required")
        self.assertEqual(plan.capability_id, "toolshed.g2.bx.psu.edu/repos/iuc/deseq2/deseq2/2.11.40.8")
        self.assertTrue(plan.review_required)
        self.assertFalse(plan.auto_run_eligible)
        self.assertIn("tool_review_required", plan.blocking_issues)

    def test_planner_auto_runs_trusted_registry_tool_from_registry_bindings(self) -> None:
        plan = plan_galaxy_execution(
            analysis_subtype="bulk_rnaseq_count_matrix",
            contract={
                "input_files": {"count_matrix": "/tmp/counts.tsv", "sample_sheet": "/tmp/samples.tsv"},
                "contrasts": [{"condition_a": "control", "condition_b": "stress", "name": "stress_vs_control"}],
            },
            candidates=[
                GalaxyCapabilityCandidate.from_tool(
                    tool_id="toolshed.g2.bx.psu.edu/repos/iuc/deseq2/deseq2/2.11.40.8",
                    name="DESeq2",
                    section="RNA Analysis",
                    description="Differential expression from count matrix",
                    inputs={},
                    source="tool_registry",
                    metadata={
                        "trust_tier": "provenance",
                        "registry_id": "iuc_deseq2",
                        "source_id": "iuc_deseq2",
                        "input_role_mapping": {"count_matrix": "count_matrix", "sample_sheet": "sample_sheet"},
                        "output_role_mapping": {"differential_expression": "differential_expression"},
                    },
                ),
            ],
            policy={"allow_high_confidence_tools": True},
        )

        self.assertEqual(plan.execution_kind, "tool")
        self.assertEqual(plan.capability_id, "toolshed.g2.bx.psu.edu/repos/iuc/deseq2/deseq2/2.11.40.8")
        self.assertTrue(plan.auto_run_eligible)
        self.assertEqual(plan.input_bindings, {"count_matrix": "count_matrix", "sample_sheet": "sample_sheet"})
        self.assertEqual(plan.parameter_bindings["contrast"], "stress_vs_control")
        self.assertEqual(plan.metadata["trust_tier"], "provenance")
        self.assertEqual(plan.metadata["binding_drift"], [])

    def test_planner_auto_runs_trusted_bakta_for_prokaryotic_annotation(self) -> None:
        plan = plan_galaxy_execution(
            analysis_subtype="genome_annotation_prokaryotic",
            contract={"input_files": {"genome_fasta": "/tmp/genome.fna"}},
            candidates=[
                GalaxyCapabilityCandidate.from_tool(
                    tool_id="toolshed.g2.bx.psu.edu/repos/iuc/bakta/bakta/1.9.4+galaxy0",
                    name="Bakta",
                    section="Genome annotation",
                    description="Rapid prokaryotic genome annotation from FASTA",
                    inputs={"input_fasta": {"type": "data"}},
                    source="tool_registry",
                    metadata={
                        "trust_tier": "validated",
                        "registry_id": "iuc_bakta",
                        "input_role_mapping": {"genome_fasta": "input_fasta"},
                        "output_role_mapping": {
                            "annotation_gff": "gff3_output",
                            "proteins_fasta": "protein_output",
                            "summary": "txt_output",
                        },
                    },
                )
            ],
            policy={"allow_high_confidence_tools": True},
        )

        self.assertEqual(plan.execution_kind, "tool")
        self.assertEqual(plan.metadata["tool_template"], "bakta")
        self.assertTrue(plan.auto_run_eligible)
        self.assertEqual(plan.input_bindings, {"genome_fasta": "input_fasta"})
        self.assertEqual(plan.output_expectations["annotation_gff"], "gff3_output")

    def test_planner_blocks_annotation_candidate_without_trusted_registry(self) -> None:
        plan = plan_galaxy_execution(
            analysis_subtype="genome_annotation_prokaryotic",
            contract={"input_files": {"genome_fasta": "/tmp/genome.fna"}},
            candidates=[
                GalaxyCapabilityCandidate.from_tool(
                    tool_id="toolshed.g2.bx.psu.edu/repos/iuc/bakta/bakta/1.9.4+galaxy0",
                    name="Bakta",
                    description="Rapid prokaryotic genome annotation from FASTA",
                    inputs={"input_fasta": {"type": "data"}},
                    source="galaxy_tool",
                )
            ],
            policy={"allow_high_confidence_tools": True},
        )

        self.assertEqual(plan.execution_kind, "tool_review_required")
        self.assertIn("tool_review_required", plan.blocking_issues)

    def test_planner_records_binding_drift_without_blocking_trusted_tool(self) -> None:
        plan = plan_galaxy_execution(
            analysis_subtype="bulk_rnaseq_count_matrix",
            contract={"input_files": {"count_matrix": "/tmp/counts.tsv", "sample_sheet": "/tmp/samples.tsv"}},
            candidates=[
                GalaxyCapabilityCandidate.from_tool(
                    tool_id="deseq2",
                    name="DESeq2",
                    inputs={"other_input": {"type": "data"}},
                    source="tool_registry",
                    metadata={
                        "trust_tier": "provenance",
                        "registry_id": "iuc_deseq2",
                        "input_role_mapping": {"count_matrix": "count_matrix", "sample_sheet": "sample_sheet"},
                    },
                )
            ],
            policy={"allow_high_confidence_tools": True},
        )

        self.assertEqual(plan.execution_kind, "tool")
        self.assertEqual(plan.metadata["binding_drift"], ["count_matrix", "sample_sheet"])

    def test_planner_validation_gate_blocks_provenance_when_required(self) -> None:
        common = {
            "analysis_subtype": "bulk_rnaseq_count_matrix",
            "contract": {"input_files": {"count_matrix": "/tmp/counts.tsv", "sample_sheet": "/tmp/samples.tsv"}},
            "policy": {
                "allow_high_confidence_tools": True,
                "require_validation_for_result_roles": True,
                "result_bearing_output_roles": ["differential_expression"],
            },
        }
        provenance = GalaxyCapabilityCandidate.from_tool(
            tool_id="deseq2",
            name="DESeq2",
            inputs={},
            source="tool_registry",
            metadata={
                "trust_tier": "provenance",
                "input_role_mapping": {"count_matrix": "count_matrix", "sample_sheet": "sample_sheet"},
                "output_role_mapping": {"differential_expression": "differential_expression"},
            },
        )
        validated = GalaxyCapabilityCandidate.from_tool(
            tool_id="deseq2",
            name="DESeq2",
            inputs={},
            source="tool_registry",
            metadata={
                "trust_tier": "validated",
                "input_role_mapping": {"count_matrix": "count_matrix", "sample_sheet": "sample_sheet"},
                "output_role_mapping": {"differential_expression": "differential_expression"},
            },
        )

        blocked = plan_galaxy_execution(candidates=[provenance], **common)
        allowed = plan_galaxy_execution(candidates=[validated], **common)

        self.assertEqual(blocked.execution_kind, "tool_review_required")
        self.assertIn("tool_validation_required", blocked.blocking_issues)
        self.assertEqual(allowed.execution_kind, "tool")

    def test_planner_blocks_false_positive_tool_without_supported_template(self) -> None:
        plan = plan_galaxy_execution(
            analysis_subtype="bulk_rnaseq_count_matrix",
            contract={"input_files": {"count_matrix": "/tmp/counts.tsv", "sample_sheet": "/tmp/samples.tsv"}},
            candidates=[
                GalaxyCapabilityCandidate.from_tool(
                    tool_id="generic_rna_tool",
                    name="Generic RNA tools",
                    section="RNA Analysis",
                    description="Mentions RNA but has no count-matrix binding template",
                    inputs={"rna_file": {"type": "data"}},
                )
            ],
            policy={"allow_high_confidence_tools": True},
        )

        self.assertEqual(plan.execution_kind, "blocked")
        self.assertFalse(plan.auto_run_eligible)
        self.assertIn("no_viable_capability", plan.blocking_issues)

    def test_planner_blocks_unsupported_analysis_subtype_even_with_similar_tool(self) -> None:
        plan = plan_galaxy_execution(
            analysis_subtype="singlecell_count_matrix",
            contract={"input_files": {"count_matrix": "/tmp/counts.tsv", "sample_sheet": "/tmp/samples.tsv"}},
            candidates=[
                GalaxyCapabilityCandidate.from_tool(
                    tool_id="deseq2",
                    name="DESeq2",
                    section="RNA Analysis",
                    description="Differential expression from count matrix",
                    inputs={"count_matrix": {"type": "data"}, "sample_sheet": {"type": "data"}},
                )
            ],
            policy={"allow_high_confidence_tools": True},
        )

        self.assertEqual(plan.execution_kind, "blocked")
        self.assertIn("unsupported_analysis_subtype", plan.blocking_issues)


if __name__ == "__main__":
    unittest.main()
