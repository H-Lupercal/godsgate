from __future__ import annotations

import gzip
import socket
import tempfile
import unittest
import urllib.request
from pathlib import Path

from bioagent.config import Settings
from bioagent.controller import AutonomousBioPipeline
from bioagent.data_acquisition import PublicDatasetAcquisitionService, candidate_from_source_record
from bioagent.data_acquisition.service import (
    DataAcquisitionError,
    _PublicOnlyRedirectHandler,
    _validate_public_http_url,
)
from bioagent.models import SourceRecord
from bioagent.tools.registry import build_tool_registry


class DataAcquisitionTests(unittest.TestCase):
    def test_direct_url_candidate_stages_bulk_matrix_and_infers_sample_sheet(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            matrix = root / "tomato_counts.tsv"
            matrix.write_text(
                "gene_id\tcontrol_1\tcontrol_2\tstress_1\tstress_2\n"
                "GeneA\t10\t12\t30\t28\n"
                "GeneB\t40\t42\t8\t10\n",
                encoding="utf-8",
            )
            settings = Settings()
            settings.dataset_acquisition.cache_dir = str(root / "cache")
            service = PublicDatasetAcquisitionService(settings)

            candidates = service.discover(
                "tomato root RNA-seq drought differential expression",
                analysis_subtype="bulk_rnaseq_count_matrix",
                runtime_options={"data_url": matrix.as_uri()},
            )
            staged = service.stage(candidates[0].candidate_id, "bulk_rnaseq_count_matrix", root / "run")

            self.assertEqual(staged.analysis_subtype, "bulk_rnaseq_count_matrix")
            self.assertTrue(Path(staged.input_files["count_matrix"]).is_file())
            self.assertTrue(Path(staged.input_files["sample_sheet"]).is_file())
            sample_sheet = Path(staged.input_files["sample_sheet"]).read_text(encoding="utf-8")
            self.assertIn("sample_id\tcondition", sample_sheet)
            self.assertIn("stress_1\tstress", sample_sheet)
            self.assertEqual(staged.source_candidate.source, "direct_url")
            self.assertTrue(staged.downloads)

    def test_web_api_origin_rejects_local_file_url(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            matrix = root / "counts.tsv"
            matrix.write_text("gene_id\tcontrol_1\tstress_1\nGeneA\t10\t20\n", encoding="utf-8")
            settings = Settings()
            settings.dataset_acquisition.cache_dir = str(root / "cache")
            service = PublicDatasetAcquisitionService(settings)

            candidates = service.discover(
                "bulk RNA-seq count matrix",
                analysis_subtype="bulk_rnaseq_count_matrix",
                runtime_options={"data_url": matrix.as_uri(), "_input_origin": "web_api"},
            )

            with self.assertRaisesRegex(DataAcquisitionError, "file URLs are not allowed for web API input"):
                service.stage(candidates[0].candidate_id, "bulk_rnaseq_count_matrix", root / "run")

    def test_public_http_url_validation_rejects_non_global_destinations(self) -> None:
        _validate_public_http_url("https://93.184.216.34/data.tsv")

        for url in (
            "http://127.0.0.1/data.tsv",
            "http://10.0.0.1/data.tsv",
            "http://169.254.169.254/latest/meta-data.tsv",
            "http://[::1]/data.tsv",
        ):
            with self.subTest(url=url), self.assertRaisesRegex(DataAcquisitionError, "non-public address"):
                _validate_public_http_url(url)

    def test_public_http_url_validation_rejects_hostname_resolving_private(self) -> None:
        def private_resolver(host: str, port: int, *, type: int):
            self.assertEqual(host, "internal.example")
            self.assertEqual(type, socket.SOCK_STREAM)
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.25", port))]

        with self.assertRaisesRegex(DataAcquisitionError, "non-public address"):
            _validate_public_http_url("https://internal.example/data.tsv", resolver=private_resolver)

    def test_redirect_handler_revalidates_target(self) -> None:
        handler = _PublicOnlyRedirectHandler()
        request = urllib.request.Request("https://93.184.216.34/data.tsv")

        with self.assertRaisesRegex(DataAcquisitionError, "non-public address"):
            handler.redirect_request(
                request,
                fp=None,
                code=302,
                msg="Found",
                headers={},
                newurl="http://127.0.0.1/private.tsv",
            )

    def test_gzipped_count_matrix_is_decompressed_staged_and_validated(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            matrix = root / "GSE191334_SCC_Counts.txt.gz"
            with gzip.open(matrix, "wt", encoding="utf-8") as handle:
                handle.write(
                    "gene_id\tnormal_1\tnormal_2\ttumor_1\ttumor_2\n"
                    "GeneA\t10\t12\t30\t28\n"
                    "GeneB\t40\t42\t8\t10\n"
                )
            settings = Settings()
            settings.dataset_acquisition.cache_dir = str(root / "cache")
            service = PublicDatasetAcquisitionService(settings)

            candidates = service.discover(
                "GSE191334 bulk RNA-seq count matrix",
                analysis_subtype="bulk_rnaseq_count_matrix",
                runtime_options={"data_url": matrix.as_uri()},
            )
            staged = service.stage(candidates[0].candidate_id, "bulk_rnaseq_count_matrix", root / "run")

            staged_matrix = Path(staged.input_files["count_matrix"])
            self.assertEqual(staged_matrix.suffix, ".txt")
            self.assertIn("GeneA\t10\t12", staged_matrix.read_text(encoding="utf-8"))
            self.assertTrue(Path(staged.input_files["sample_sheet"]).is_file())
            self.assertTrue(any(download.get("decompressed") for download in staged.downloads))

    def test_bulk_rnaseq_staging_rejects_non_integer_or_negative_expression_tables(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            tpm_table = root / "normalized_tpm.tsv"
            tpm_table.write_text("gene_id\tcontrol_1\ttreated_1\nGeneA\t1.5\t-0.2\nGeneB\t3.1\t4.4\n", encoding="utf-8")
            settings = Settings()
            settings.dataset_acquisition.cache_dir = str(root / "cache")
            service = PublicDatasetAcquisitionService(settings)

            candidates = service.discover(
                "TPM table for bulk RNA-seq",
                analysis_subtype="bulk_rnaseq_count_matrix",
                runtime_options={"data_url": tpm_table.as_uri()},
            )

            with self.assertRaisesRegex(DataAcquisitionError, "raw integer count matrix"):
                service.stage(candidates[0].candidate_id, "bulk_rnaseq_count_matrix", root / "run")

    def test_placeholder_source_record_is_not_a_valid_dataset_candidate(self) -> None:
        placeholder = SourceRecord(
            source_id="S-geo-placeholder",
            url="https://www.ncbi.nlm.nih.gov/gds/?term=GSE000",
            title="GEO search for GSE000",
            authors=["NCBI"],
            year=2026,
            source_type="database",
            citation="NCBI GEO search.",
            notes="Search seed.",
            source_tier="Tier 1",
            provider="NCBI",
            database_name="GEO",
            metadata={"seed_only": True, "resolution_status": "placeholder", "evidence_quality": "seed_placeholder"},
        )

        self.assertIsNone(candidate_from_source_record(placeholder))

    def test_resolve_pipeline_inputs_writes_acquisition_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            matrix = root / "counts.tsv"
            matrix.write_text("gene_id\tcontrol_1\tstress_1\nGeneA\t10\t20\n", encoding="utf-8")
            settings = Settings()
            settings.dataset_acquisition.cache_dir = str(root / "cache")
            service = PublicDatasetAcquisitionService(settings)

            resolved = service.resolve_pipeline_inputs(
                "bulk RNA-seq count matrix drought analysis",
                "bulk_rnaseq_count_matrix",
                {"data_url": matrix.as_uri()},
                root / "run",
            )

            self.assertTrue(resolved["ok"])
            self.assertIn("count_matrix_path", resolved["runtime_options"])
            self.assertIn("sample_sheet_path", resolved["runtime_options"])
            artifact_dir = root / "run" / "data_acquisition"
            self.assertTrue((artifact_dir / "candidates.json").is_file())
            self.assertTrue((artifact_dir / "selected_candidate.json").is_file())
            self.assertTrue((artifact_dir / "staged_contract.json").is_file())
            self.assertTrue((artifact_dir / "downloads.json").is_file())

    def test_tool_manifest_exposes_public_dataset_acquisition_tools(self) -> None:
        pipeline = AutonomousBioPipeline(Settings())
        tool_names = {item["name"] for item in build_tool_registry(pipeline).manifest()}

        self.assertIn("discover_public_datasets", tool_names)
        self.assertIn("stage_public_dataset", tool_names)
        self.assertIn("resolve_pipeline_inputs", tool_names)


if __name__ == "__main__":
    unittest.main()
