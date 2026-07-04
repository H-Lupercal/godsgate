from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from bioagent.galaxy_capabilities import GalaxyCapabilityCandidate
from bioagent.galaxy_sources import TrustedSourceEntry
from bioagent.galaxy_tools import (
    GalaxyToolRegistry,
    GalaxyToolRegistryEntry,
    apply_tool_registry_trust,
    is_placeholder_tool_id,
    tool_id_lineage,
)


DESEQ2_PINNED = "toolshed.g2.bx.psu.edu/repos/iuc/deseq2/deseq2/2.11.40.8"
DESEQ2_DISCOVERED = "toolshed.g2.bx.psu.edu/repos/iuc/deseq2/deseq2/2.11.40.7+galaxy1"


class GalaxyToolRegistryTests(unittest.TestCase):
    def test_entry_status_properties_and_placeholder_ids(self) -> None:
        candidate = GalaxyToolRegistryEntry(registry_id="candidate", tool_id="deseq2", status="candidate")
        provenance = GalaxyToolRegistryEntry(registry_id="prov", tool_id="deseq2", status="trusted_provenance")
        validated = GalaxyToolRegistryEntry(registry_id="val", tool_id="deseq2", status="trusted_validated")
        disabled = GalaxyToolRegistryEntry(registry_id="disabled", tool_id="deseq2", status="disabled")

        self.assertFalse(candidate.trusted)
        self.assertTrue(provenance.trusted)
        self.assertEqual(provenance.trust_tier, "provenance")
        self.assertTrue(validated.trusted)
        self.assertTrue(validated.validated)
        self.assertEqual(validated.trust_tier, "validated")
        self.assertFalse(disabled.enabled)
        self.assertTrue(is_placeholder_tool_id("your-tool-id"))
        self.assertFalse(is_placeholder_tool_id("toolshed.g2.bx.psu.edu/repos/iuc/deseq2/deseq2/2.11.40.8"))

    def test_lineage_matching_accepts_server_patch_version_drift(self) -> None:
        self.assertEqual(tool_id_lineage(DESEQ2_PINNED), "toolshed.g2.bx.psu.edu/repos/iuc/deseq2/deseq2")
        self.assertEqual(tool_id_lineage(DESEQ2_DISCOVERED), "toolshed.g2.bx.psu.edu/repos/iuc/deseq2/deseq2")
        self.assertEqual(tool_id_lineage("deseq2"), "deseq2")

    def test_round_trip_and_match_exact_then_lineage(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            path = Path(tempdir) / "galaxy_tools.toml"
            registry = GalaxyToolRegistry(path)
            registry.add_entry(_trusted_entry(tool_id=DESEQ2_PINNED))
            registry.save()

            reloaded = GalaxyToolRegistry.load(path)
            exact = reloaded.match(server_name="base", analysis_subtype="bulk_rnaseq_count_matrix", tool_id=DESEQ2_PINNED)
            drift = reloaded.match(server_name="base", analysis_subtype="bulk_rnaseq_count_matrix", tool_id=DESEQ2_DISCOVERED)

        self.assertIsNotNone(exact)
        self.assertEqual(exact.tool_id, DESEQ2_PINNED)  # type: ignore[union-attr]
        self.assertIsNotNone(drift)
        self.assertEqual(drift.tool_id, DESEQ2_PINNED)  # type: ignore[union-attr]

    def test_promote_from_source_copies_bindings_and_provenance(self) -> None:
        source = TrustedSourceEntry(
            source_id="iuc_deseq2",
            kind="tool",
            provider="iuc",
            analysis_subtypes=["bulk_rnaseq_count_matrix"],
            tool_id=DESEQ2_PINNED,
            tool_version="2.11.40.8",
            source_repo="https://github.com/galaxyproject/tools-iuc",
            source_path="tools/deseq2",
            source_url="https://github.com/galaxyproject/tools-iuc/tree/main/tools/deseq2",
            input_roles={"count_matrix": "count_matrix", "sample_sheet": "sample_sheet"},
            output_roles={"differential_expression": "differential_expression"},
        )
        registry = GalaxyToolRegistry("unused.toml")

        entry = registry.promote_from_source(source, status="trusted_provenance")

        self.assertEqual(entry.registry_id, "iuc_deseq2")
        self.assertEqual(entry.source_id, "iuc_deseq2")
        self.assertEqual(entry.input_roles["count_matrix"], "count_matrix")
        self.assertEqual(entry.provenance["provider"], "iuc")
        self.assertFalse(entry.provenance["content_pinned"])
        with self.assertRaises(ValueError):
            registry.promote_from_source(source, status="candidate")

    def test_apply_tool_registry_trust_preserves_discovered_id_and_records_drift(self) -> None:
        registry = GalaxyToolRegistry(
            "unused.toml",
            entries=[_trusted_entry(tool_id=DESEQ2_PINNED)],
        )
        candidate = GalaxyCapabilityCandidate.from_tool(
            tool_id=DESEQ2_DISCOVERED,
            name="DESeq2",
            section="RNA-seq",
            description="Determines differentially expressed features from count tables",
            inputs={},
        )

        trusted = apply_tool_registry_trust(
            [candidate],
            registry,
            server_name="base",
            analysis_subtype="bulk_rnaseq_count_matrix",
        )[0]

        self.assertEqual(trusted.capability_id, DESEQ2_DISCOVERED)
        self.assertEqual(trusted.source, "tool_registry")
        self.assertEqual(trusted.metadata["trust_tier"], "provenance")
        self.assertTrue(trusted.metadata["version_drift"])
        self.assertEqual(trusted.metadata["pinned_tool_id"], DESEQ2_PINNED)
        self.assertEqual(trusted.metadata["input_role_mapping"], {"count_matrix": "count_matrix", "sample_sheet": "sample_sheet"})

    def test_validate_reports_blocking_entry_issues(self) -> None:
        registry = GalaxyToolRegistry(
            "unused.toml",
            entries=[
                GalaxyToolRegistryEntry(
                    registry_id="bad",
                    tool_id="your-tool-id",
                    status="disabled",
                    analysis_subtypes=[],
                    input_roles={},
                )
            ],
        )

        payload = registry.validate()

        self.assertFalse(payload["ok"])
        issues = payload["checks"][0]["issues"]
        self.assertIn("invalid_or_placeholder_tool_id", issues)
        self.assertIn("tool_entry_disabled", issues)
        self.assertIn("missing_analysis_subtypes", issues)
        self.assertIn("missing_input_role_mapping", issues)

    def test_committed_registry_includes_trusted_count_matrix_alternatives(self) -> None:
        registry = GalaxyToolRegistry.load("configs/galaxy_tools.toml")
        entries = {entry.registry_id: entry for entry in registry.entries}

        for registry_id in ("iuc_deseq2", "iuc_edger", "iuc_limma_voom"):
            entry = entries.get(registry_id)
            self.assertIsNotNone(entry, registry_id)
            self.assertTrue(entry.trusted, registry_id)  # type: ignore[union-attr]
            self.assertTrue(entry.supports("bulk_rnaseq_count_matrix"), registry_id)  # type: ignore[union-attr]
            self.assertEqual(entry.server_name, "base")  # type: ignore[union-attr]
            self.assertEqual(entry.source_id, registry_id)  # type: ignore[union-attr]

        self.assertEqual(entries["iuc_edger"].input_roles["count_matrix"], "countsFile")
        self.assertEqual(entries["iuc_edger"].input_roles["sample_sheet"], "finfo")
        self.assertEqual(entries["iuc_limma_voom"].input_roles["count_matrix"], "countsFile")
        self.assertEqual(entries["iuc_limma_voom"].input_roles["sample_sheet"], "finfo")
        for registry_id in ("iuc_deseq2", "iuc_edger", "iuc_limma_voom"):
            provenance = entries[registry_id].provenance
            self.assertTrue(provenance["content_pinned"], registry_id)
            self.assertTrue(provenance["source_ref"], registry_id)
            self.assertTrue(provenance["content_sha256"], registry_id)

    def test_committed_registry_keeps_annotation_templates_candidate_until_verified(self) -> None:
        registry = GalaxyToolRegistry.load("configs/galaxy_tools.toml")
        entries = {entry.registry_id: entry for entry in registry.entries}

        for registry_id in ("iuc_bakta", "iuc_prokka", "iuc_busco"):
            entry = entries.get(registry_id)
            self.assertIsNotNone(entry, registry_id)
            self.assertEqual(entry.status, "candidate")  # type: ignore[union-attr]
            self.assertFalse(entry.enabled)  # type: ignore[union-attr]
            self.assertFalse(entry.trusted)  # type: ignore[union-attr]

        self.assertTrue(entries["iuc_bakta"].supports("genome_annotation_prokaryotic"))
        self.assertEqual(entries["iuc_bakta"].input_roles["genome_fasta"], "input_fasta")
        self.assertEqual(entries["iuc_prokka"].output_roles["annotation_gff"], "gff3_output")
        self.assertTrue(entries["iuc_busco"].supports("biodiversity_assembly_qc"))


def _trusted_entry(tool_id: str) -> GalaxyToolRegistryEntry:
    return GalaxyToolRegistryEntry(
        registry_id="iuc_deseq2",
        server_name="base",
        tool_id=tool_id,
        tool_version="2.11.40.8",
        status="trusted_provenance",
        analysis_subtypes=["bulk_rnaseq_count_matrix"],
        input_roles={"count_matrix": "count_matrix", "sample_sheet": "sample_sheet"},
        output_roles={"differential_expression": "differential_expression"},
        source_id="iuc_deseq2",
    )


if __name__ == "__main__":
    unittest.main()
