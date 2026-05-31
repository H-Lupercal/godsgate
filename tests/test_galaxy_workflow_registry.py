from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from bioagent.config import AlignmentSettings, BlastSettings, DomainSettings, PipelineSettings, RetrievalSettings, Settings
from bioagent.controller import AutonomousBioPipeline
from bioagent.cli import _normalize_argv, build_parser
from bioagent.galaxy_workflows import GalaxyWorkflowRegistry, GalaxyWorkflowRegistryEntry
from bioagent.tools.registry import build_tool_registry


class GalaxyWorkflowRegistryTests(unittest.TestCase):
    def test_registry_loads_trusted_workflow_entries_from_toml(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            registry_path = Path(tempdir) / "galaxy_workflows.toml"
            registry_path.write_text(
                "[workflows.bulk_rnaseq_deseq2]\n"
                "server_name = \"base\"\n"
                "workflow_id = \"wf-real-1\"\n"
                "source_type = \"account\"\n"
                "status = \"trusted\"\n"
                "analysis_subtypes = [\"bulk_rnaseq_count_matrix\"]\n"
                "inputs_by = \"step_id\"\n"
                "input_roles = { count_matrix = \"0\", sample_sheet = \"1\" }\n"
                "output_roles = { qc_summary = \"qc_summary\", differential_expression = \"de_results\" }\n"
                "selection_keywords = [\"bulk rna-seq\", \"deseq\"]\n"
                "description = \"Trusted DESeq2 bulk RNA-seq workflow.\"\n",
                encoding="utf-8",
            )

            registry = GalaxyWorkflowRegistry.load(registry_path)
            entries = registry.entries_for(server_name="base", analysis_subtype="bulk_rnaseq_count_matrix")

        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].registry_id, "bulk_rnaseq_deseq2")
        self.assertEqual(entries[0].workflow_id, "wf-real-1")
        self.assertTrue(entries[0].trusted)
        self.assertEqual(entries[0].input_roles["count_matrix"], "0")

    def test_placeholder_workflow_ids_are_not_valid_registry_entries(self) -> None:
        entry = GalaxyWorkflowRegistryEntry(
            registry_id="placeholder",
            server_name="base",
            workflow_id="bulk_rnaseq_count_matrix",
            source_type="account",
            status="trusted",
            analysis_subtypes=["bulk_rnaseq_count_matrix"],
            input_roles={"count_matrix": "0"},
            output_roles={"qc_summary": "qc_summary"},
        )

        self.assertFalse(entry.has_valid_workflow_id())
        self.assertFalse(entry.trusted)

    def test_promote_candidate_writes_trusted_registry_entry(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            registry_path = Path(tempdir) / "galaxy_workflows.toml"
            registry = GalaxyWorkflowRegistry.load(registry_path)

            promoted = registry.promote_candidate(
                {
                    "id": "published-wf",
                    "name": "Published bulk RNA-seq",
                    "annotation": "count matrix sample sheet qc summary differential expression",
                    "source": "published",
                    "published": True,
                    "importable": True,
                    "input_role_mapping": {"count_matrix": "0", "sample_sheet": "1"},
                    "output_role_mapping": {"qc_summary": "qc_summary", "differential_expression": "de_results"},
                },
                analysis_subtype="bulk_rnaseq_count_matrix",
                server_name="base",
                registry_id="bulk_promoted",
            )
            registry.save()
            reloaded = GalaxyWorkflowRegistry.load(registry_path)
            entries = reloaded.entries_for(server_name="base", analysis_subtype="bulk_rnaseq_count_matrix")

        self.assertEqual(promoted.registry_id, "bulk_promoted")
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].workflow_id, "published-wf")
        self.assertEqual(entries[0].status, "trusted")
        self.assertEqual(entries[0].source_type, "published")
        self.assertEqual(entries[0].inputs_by, "step_id")

    def test_tool_manifest_exposes_workflow_registry_tools(self) -> None:
        settings = Settings(
            pipeline=PipelineSettings(output_root="outputs", workflow_root="configs", default_agent="hermes"),
            retrieval=RetrievalSettings(enabled=False, remote_fallback=False),
            blast=BlastSettings(enabled=False),
            domains=DomainSettings(enabled=False),
            alignment=AlignmentSettings(enabled=False),
        )
        pipeline = AutonomousBioPipeline(settings)

        tool_names = {item["name"] for item in build_tool_registry(pipeline).manifest()}

        self.assertIn("list_galaxy_workflows", tool_names)
        self.assertIn("discover_galaxy_workflows", tool_names)
        self.assertIn("validate_galaxy_workflow_registry", tool_names)

    def test_galaxy_workflows_cli_accepts_runtime_options_after_subcommand(self) -> None:
        args = build_parser().parse_args(
            _normalize_argv(
                [
                    "galaxy-workflows",
                    "list",
                    "--analysis-subtype",
                    "bulk_rnaseq_count_matrix",
                    "--config",
                    "configs/system.example.toml",
                    "--galaxy-server",
                    "base",
                ]
            )
        )

        self.assertEqual(args.command, "galaxy-workflows")
        self.assertEqual(args.galaxy_workflows_command, "list")
        self.assertEqual(args.config, "configs/system.example.toml")
        self.assertEqual(args.galaxy_server, "base")
        self.assertEqual(args.analysis_subtype, "bulk_rnaseq_count_matrix")


if __name__ == "__main__":
    unittest.main()
