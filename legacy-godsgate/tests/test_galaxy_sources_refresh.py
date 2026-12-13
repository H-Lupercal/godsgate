from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from bioagent.cli import _normalize_argv, build_parser
from bioagent.config import Settings
from bioagent.controller import AutonomousBioPipeline
from bioagent.galaxy_sources import TrustedSourceCatalog, TrustedSourceEntry, diff_catalogs, refresh_catalog
from bioagent.galaxy_tools import GalaxyToolRegistry


class GalaxySourcesRefreshTests(unittest.TestCase):
    def test_refresh_catalog_pins_ref_and_content_hash_without_mutating_input(self) -> None:
        catalog = _catalog()
        payload = b"<tool id='deseq2'/>"
        with mock.patch("bioagent.galaxy_sources.refresh._resolve_ref", return_value="abc123"), mock.patch(
            "bioagent.galaxy_sources.refresh._fetch_source_artifact",
            return_value=payload,
        ):
            proposed, results = refresh_catalog(catalog)

        self.assertEqual(results[0].status, "updated")
        self.assertEqual(results[0].resolved_ref, "abc123")
        self.assertEqual(results[0].content_sha256, sha256(payload).hexdigest())
        self.assertEqual(catalog.entries[0].source_ref, "")
        self.assertEqual(catalog.entries[0].content_sha256, "")
        self.assertEqual(proposed.entries[0].source_ref, "abc123")
        self.assertEqual(proposed.entries[0].content_sha256, sha256(payload).hexdigest())

    def test_refresh_catalog_marks_unresolved_and_preserves_existing_values_on_fetch_error(self) -> None:
        catalog = _catalog(ref="oldref", digest="olddigest")
        with mock.patch("bioagent.galaxy_sources.refresh._resolve_ref", return_value="newref"), mock.patch(
            "bioagent.galaxy_sources.refresh._fetch_source_artifact",
            side_effect=RuntimeError("offline"),
        ):
            proposed, results = refresh_catalog(catalog)

        self.assertEqual(results[0].status, "unresolved")
        self.assertIn("offline", results[0].detail)
        self.assertEqual(proposed.entries[0].source_ref, "oldref")
        self.assertEqual(proposed.entries[0].content_sha256, "olddigest")

    def test_diff_catalogs_reports_field_level_changes(self) -> None:
        current = _catalog()
        proposed = _catalog(ref="abc123", digest="digest")

        diff = diff_catalogs(current, proposed)

        self.assertEqual(diff[0]["source_id"], "iuc_deseq2")
        self.assertEqual(diff[0]["status"], "changed")
        self.assertEqual(diff[0]["changes"]["source_ref"], {"from": "", "to": "abc123"})
        self.assertEqual(diff[0]["changes"]["content_sha256"], {"from": "", "to": "digest"})

    def test_controller_refresh_apply_and_promote_preserves_content_pin(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            sources_path = root / "sources.toml"
            proposed_path = root / "sources.proposed.toml"
            registry_path = root / "tools.toml"
            catalog = _catalog(path=sources_path)
            catalog.save()
            settings = Settings()
            settings.galaxy_tool_registry.trusted_sources_path = str(sources_path)
            settings.galaxy_tool_registry.proposed_sources_path = str(proposed_path)
            settings.galaxy_tool_registry.tool_registry_path = str(registry_path)
            pipeline = AutonomousBioPipeline(settings)

            payload = b"fixture bytes"
            with mock.patch("bioagent.galaxy_sources.refresh._resolve_ref", return_value="abc123"), mock.patch(
                "bioagent.galaxy_sources.refresh._fetch_source_artifact",
                return_value=payload,
            ):
                refreshed = pipeline.refresh_galaxy_trusted_sources(source_ids=["iuc_deseq2"])
            applied = pipeline.apply_galaxy_trusted_sources_proposal()
            promoted = pipeline.promote_galaxy_tool_candidate("iuc_deseq2", analysis_subtype="bulk_rnaseq_count_matrix")
            registry = GalaxyToolRegistry.load(registry_path)

        self.assertEqual(refreshed["proposed_path"], str(proposed_path))
        self.assertEqual(refreshed["results"][0]["status"], "updated")
        self.assertEqual(applied["applied_path"], str(sources_path))
        self.assertTrue(promoted["entry"]["provenance"]["content_pinned"])
        self.assertEqual(registry.entries[0].provenance["content_sha256"], sha256(payload).hexdigest())

    def test_apply_without_proposal_raises_lookup_error(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            settings = Settings()
            settings.galaxy_tool_registry.trusted_sources_path = str(root / "sources.toml")
            settings.galaxy_tool_registry.proposed_sources_path = str(root / "missing.proposed.toml")
            pipeline = AutonomousBioPipeline(settings)

            with self.assertRaises(LookupError):
                pipeline.apply_galaxy_trusted_sources_proposal()

    def test_cli_normalization_accepts_runtime_options_after_refresh_subcommand(self) -> None:
        args = build_parser().parse_args(_normalize_argv(["galaxy-sources", "refresh", "--config", "x.toml"]))

        self.assertEqual(args.command, "galaxy-sources")
        self.assertEqual(args.galaxy_sources_command, "refresh")
        self.assertEqual(args.config, "x.toml")


def _catalog(path: Path | None = None, *, ref: str = "", digest: str = "") -> TrustedSourceCatalog:
    return TrustedSourceCatalog(
        path or "sources.toml",
        [
            TrustedSourceEntry(
                source_id="iuc_deseq2",
                kind="tool",
                provider="iuc",
                analysis_subtypes=["bulk_rnaseq_count_matrix"],
                tool_id="toolshed.g2.bx.psu.edu/repos/iuc/deseq2/deseq2/2.11.40.8",
                tool_version="2.11.40.8",
                source_repo="https://github.com/galaxyproject/tools-iuc",
                source_path="tools/deseq2",
                content_path="tools/deseq2/deseq2.xml",
                source_ref=ref,
                content_sha256=digest,
                input_roles={"count_matrix": "count_matrix", "sample_sheet": "sample_sheet"},
                output_roles={"differential_expression": "differential_expression"},
            )
        ],
    )


if __name__ == "__main__":
    unittest.main()
