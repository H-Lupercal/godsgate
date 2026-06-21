from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from bioagent.cli import _normalize_argv, build_parser
from bioagent.config import Settings
from bioagent.controller import AutonomousBioPipeline
from bioagent.galaxy_tools import GalaxyToolRegistry


class GalaxyToolsCliTests(unittest.TestCase):
    def test_galaxy_tools_cli_accepts_runtime_options_after_subcommand(self) -> None:
        args = build_parser().parse_args(
            _normalize_argv(
                [
                    "galaxy-tools",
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

        self.assertEqual(args.command, "galaxy-tools")
        self.assertEqual(args.galaxy_tools_command, "list")
        self.assertEqual(args.config, "configs/system.example.toml")
        self.assertEqual(args.galaxy_server, "base")
        self.assertEqual(args.analysis_subtype, "bulk_rnaseq_count_matrix")

    def test_promote_list_disable_and_sources_use_temp_registry_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            registry_path = root / "galaxy_tools.toml"
            sources_path = root / "galaxy_trusted_sources.toml"
            sources_path.write_text(
                "[catalog]\n"
                "version = 1\n\n"
                "[sources.iuc_deseq2]\n"
                "kind = \"tool\"\n"
                "provider = \"iuc\"\n"
                "analysis_subtypes = [\"bulk_rnaseq_count_matrix\"]\n"
                "tool_id = \"toolshed.g2.bx.psu.edu/repos/iuc/deseq2/deseq2/2.11.40.8\"\n"
                "tool_version = \"2.11.40.8\"\n"
                "source_repo = \"https://github.com/galaxyproject/tools-iuc\"\n"
                "source_path = \"tools/deseq2\"\n"
                "content_path = \"tools/deseq2/deseq2.xml\"\n"
                "input_roles = { count_matrix = \"count_matrix\", sample_sheet = \"sample_sheet\" }\n"
                "output_roles = { differential_expression = \"differential_expression\" }\n",
                encoding="utf-8",
            )
            settings = Settings()
            settings.galaxy_tool_registry.tool_registry_path = str(registry_path)
            settings.galaxy_tool_registry.trusted_sources_path = str(sources_path)
            pipeline = AutonomousBioPipeline(settings)

            promoted = pipeline.promote_galaxy_tool_candidate("iuc_deseq2", analysis_subtype="bulk_rnaseq_count_matrix")
            listed = pipeline.list_galaxy_tools(analysis_subtype="bulk_rnaseq_count_matrix")
            sources = pipeline.list_galaxy_trusted_sources(kind="tool")
            disabled = pipeline.disable_galaxy_tool("iuc_deseq2")
            reloaded = GalaxyToolRegistry.load(registry_path)

        self.assertTrue(promoted["ok"])
        self.assertEqual(promoted["entry"]["status"], "trusted_provenance")
        self.assertEqual(len(listed["entries"]), 1)
        self.assertEqual([entry["source_id"] for entry in sources["entries"]], ["iuc_deseq2"])
        self.assertEqual(disabled["entry"]["status"], "disabled")
        self.assertEqual(reloaded.entries[0].status, "disabled")

    def test_validated_promotion_requires_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            sources_path = root / "galaxy_trusted_sources.toml"
            sources_path.write_text(
                "[sources.iuc_deseq2]\n"
                "kind = \"tool\"\n"
                "provider = \"iuc\"\n"
                "analysis_subtypes = [\"bulk_rnaseq_count_matrix\"]\n"
                "tool_id = \"deseq2\"\n"
                "input_roles = { count_matrix = \"count_matrix\", sample_sheet = \"sample_sheet\" }\n",
                encoding="utf-8",
            )
            settings = Settings()
            settings.galaxy_tool_registry.tool_registry_path = str(root / "galaxy_tools.toml")
            settings.galaxy_tool_registry.trusted_sources_path = str(sources_path)
            pipeline = AutonomousBioPipeline(settings)

            with self.assertRaises(ValueError):
                pipeline.promote_galaxy_tool_candidate("iuc_deseq2", validated=True)
            promoted = pipeline.promote_galaxy_tool_candidate("iuc_deseq2", validated=True, evidence="/tmp/run.json")

        self.assertEqual(promoted["entry"]["status"], "trusted_validated")
        self.assertEqual(promoted["entry"]["validation"]["evidence_path"], "/tmp/run.json")


if __name__ == "__main__":
    unittest.main()
