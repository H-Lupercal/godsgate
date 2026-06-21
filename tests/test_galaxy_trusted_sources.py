from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from bioagent.galaxy_sources import TrustedSourceCatalog


class GalaxyTrustedSourceCatalogTests(unittest.TestCase):
    def test_catalog_loads_filters_and_round_trips_sources(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            path = Path(tempdir) / "sources.toml"
            path.write_text(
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
                "output_roles = { differential_expression = \"differential_expression\" }\n"
                "selection_keywords = [\"deseq2\"]\n"
                "description = \"IUC DESeq2.\"\n\n"
                "[sources.iwc_rnaseq_de]\n"
                "kind = \"workflow\"\n"
                "provider = \"iwc\"\n"
                "analysis_subtypes = [\"bulk_rnaseq_two_condition_counts\"]\n"
                "source_repo = \"https://github.com/galaxyproject/iwc\"\n"
                "source_path = \"workflows/transcriptomics/rnaseq-de\"\n"
                "content_path = \"workflows/transcriptomics/rnaseq-de/rnaseq-de-filtering-plotting.ga\"\n"
                "inputs_by = \"step_id\"\n"
                "input_roles = { changed_condition_counts = \"0\", reference_condition_counts = \"1\", gtf_annotation = \"2\" }\n",
                encoding="utf-8",
            )

            catalog = TrustedSourceCatalog.load(path)
            reloaded = TrustedSourceCatalog.load(path)

        self.assertEqual([entry.source_id for entry in catalog.entries], ["iuc_deseq2", "iwc_rnaseq_de"])
        self.assertEqual(catalog.get("iuc_deseq2").provider, "iuc")  # type: ignore[union-attr]
        self.assertEqual([entry.source_id for entry in catalog.tools()], ["iuc_deseq2"])
        self.assertEqual([entry.source_id for entry in catalog.workflows()], ["iwc_rnaseq_de"])
        self.assertEqual(
            [entry.source_id for entry in catalog.entries_for(kind="tool", analysis_subtype="bulk_rnaseq_count_matrix")],
            ["iuc_deseq2"],
        )
        self.assertEqual(reloaded.to_toml(), catalog.to_toml())

    def test_committed_seed_catalog_is_honest_about_tool_and_workflow_contracts(self) -> None:
        catalog = TrustedSourceCatalog.load("configs/galaxy_trusted_sources.toml")

        deseq2 = catalog.get("iuc_deseq2")
        iwc = catalog.get("iwc_rnaseq_de")

        self.assertIsNotNone(deseq2)
        self.assertEqual(deseq2.kind, "tool")  # type: ignore[union-attr]
        self.assertEqual(deseq2.provider, "iuc")  # type: ignore[union-attr]
        self.assertTrue(deseq2.supports("bulk_rnaseq_count_matrix"))  # type: ignore[union-attr]
        self.assertTrue(deseq2.tool_id.endswith("/deseq2/2.11.40.8"))  # type: ignore[union-attr]
        self.assertEqual(deseq2.content_path, "tools/deseq2/deseq2.xml")  # type: ignore[union-attr]
        self.assertFalse(deseq2.content_pinned)  # type: ignore[union-attr]
        self.assertFalse(deseq2.ref_pinned)  # type: ignore[union-attr]

        self.assertIsNotNone(iwc)
        self.assertEqual(iwc.kind, "workflow")  # type: ignore[union-attr]
        self.assertTrue(iwc.supports("bulk_rnaseq_two_condition_counts"))  # type: ignore[union-attr]
        self.assertFalse(iwc.supports("bulk_rnaseq_count_matrix"))  # type: ignore[union-attr]
        self.assertEqual(iwc.content_path, "workflows/transcriptomics/rnaseq-de/rnaseq-de-filtering-plotting.ga")  # type: ignore[union-attr]


if __name__ == "__main__":
    unittest.main()
