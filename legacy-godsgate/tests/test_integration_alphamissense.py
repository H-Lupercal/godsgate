from __future__ import annotations

import json
import gzip
import os
import tempfile
import unittest
from pathlib import Path

from bioagent.config import AlphaMissenseSettings
from bioagent.controller import AutonomousBioPipeline
from bioagent.integrations.alphamissense import (
    AlphaMissenseClient,
    AlphaMissenseNotFoundError,
    AlphaMissenseUnavailableError,
)


class AlphaMissenseIntegrationTests(unittest.TestCase):
    def test_available_reflects_enabled_path_and_file_presence(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            fixture = _write_fixture(Path(tempdir))

            self.assertTrue(AlphaMissenseClient(AlphaMissenseSettings(predictions_path=str(fixture))).available())
            self.assertFalse(AlphaMissenseClient(AlphaMissenseSettings(predictions_path="")).available())

            fixture.unlink()
            self.assertFalse(AlphaMissenseClient(AlphaMissenseSettings(predictions_path=str(fixture))).available())

    def test_build_index_and_lookup_returns_matching_prediction(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            fixture = _write_fixture(Path(tempdir))
            settings = AlphaMissenseSettings(
                predictions_path=str(fixture),
                dataset_version="fixture-v1",
                source_url="https://storage.googleapis.com/dm_alphamissense/AlphaMissense_aa_substitutions.tsv.gz",
            )
            client = AlphaMissenseClient(settings)

            index_path = Path(client.build_index())
            prediction = client.lookup("P00000", "v2l")

            index_payload = json.loads(index_path.read_text(encoding="utf-8"))
            self.assertEqual(index_payload["schema_version"], 1)
            self.assertIn("P00000", index_payload["accessions"])
            self.assertEqual(index_payload["dataset_version"], "fixture-v1")
            self.assertEqual(
                index_payload["columns"],
                {"uniprot_id": 0, "protein_variant": 1, "am_pathogenicity": 2, "am_class": 3},
            )
            self.assertEqual(prediction.uniprot_accession, "P00000")
            self.assertEqual(prediction.protein_variant, "V2L")
            self.assertAlmostEqual(prediction.am_pathogenicity, 0.2937)
            self.assertEqual(prediction.am_class, "likely_benign")
            self.assertEqual(prediction.dataset_version, "fixture-v1")
            self.assertEqual(prediction.source_url, settings.source_url)

    def test_lookup_reports_missing_accession_variant_and_malformed_variant(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            fixture = _write_fixture(Path(tempdir))
            client = AlphaMissenseClient(AlphaMissenseSettings(predictions_path=str(fixture)))

            with self.assertRaisesRegex(AlphaMissenseNotFoundError, "no AlphaMissense predictions for accession Q99999"):
                client.lookup("Q99999", "V2L")
            with self.assertRaisesRegex(AlphaMissenseNotFoundError, "variant R9W not found for P00000"):
                client.lookup("P00000", "R9W")
            with self.assertRaises(ValueError):
                client.lookup("P00000", "p.Val2Leu")

    def test_lookup_without_predictions_path_blocks_with_download_guidance(self) -> None:
        client = AlphaMissenseClient(AlphaMissenseSettings())

        with self.assertRaises(AlphaMissenseUnavailableError) as caught:
            client.lookup("P00000", "V2L")

        message = str(caught.exception)
        self.assertIn("AlphaMissense_aa_substitutions.tsv.gz", message)
        self.assertIn("gs://dm_alphamissense/", message)
        self.assertIn("alphamissense.predictions_path", message)

    def test_build_index_fails_closed_when_required_header_is_absent(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            path = Path(tempdir) / "broken.tsv"
            path.write_text(
                "uniprot_id\tprotein_variant\tam_class\n"
                "P00000\tV2L\tlikely_benign\n",
                encoding="utf-8",
            )
            client = AlphaMissenseClient(AlphaMissenseSettings(predictions_path=str(path)))

            with self.assertRaisesRegex(AlphaMissenseUnavailableError, "am_pathogenicity"):
                client.build_index()

    def test_lookup_rebuilds_index_after_source_content_changes(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            fixture = _write_fixture(Path(tempdir))
            client = AlphaMissenseClient(AlphaMissenseSettings(predictions_path=str(fixture)))
            index_path = Path(client.build_index())
            before = json.loads(index_path.read_text(encoding="utf-8"))

            fixture.write_text(
                fixture.read_text(encoding="utf-8").replace("0.2937", "0.1937"),
                encoding="utf-8",
            )
            prediction = client.lookup("P00000", "V2L")
            after = json.loads(index_path.read_text(encoding="utf-8"))

            self.assertAlmostEqual(prediction.am_pathogenicity, 0.1937)
            self.assertNotEqual(before["source_mtime_ns"], after["source_mtime_ns"])

    def test_lookup_rebuilds_index_with_invalid_block_offsets(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            fixture = _write_fixture(Path(tempdir))
            client = AlphaMissenseClient(AlphaMissenseSettings(predictions_path=str(fixture)))
            index_path = Path(client.build_index())
            payload = json.loads(index_path.read_text(encoding="utf-8"))
            payload["accessions"]["P00000"] = [-1, 4]
            index_path.write_text(json.dumps(payload), encoding="utf-8")

            prediction = client.lookup("P00000", "V2L")

            rebuilt = json.loads(index_path.read_text(encoding="utf-8"))
            self.assertAlmostEqual(prediction.am_pathogenicity, 0.2937)
            self.assertGreaterEqual(rebuilt["accessions"]["P00000"][0], 0)

    def test_lookup_rebuilds_index_after_header_changes(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            fixture = _write_fixture(Path(tempdir))
            client = AlphaMissenseClient(AlphaMissenseSettings(predictions_path=str(fixture)))
            index_path = Path(client.build_index())
            before = json.loads(index_path.read_text(encoding="utf-8"))

            rows = [line.split("\t") for line in fixture.read_text(encoding="utf-8").splitlines()]
            fixture.write_text(
                "\n".join("\t".join((row[1], row[0], row[2], row[3])) for row in rows) + "\n",
                encoding="utf-8",
            )
            prediction = client.lookup("P00000", "V2L")

            after = json.loads(index_path.read_text(encoding="utf-8"))
            self.assertAlmostEqual(prediction.am_pathogenicity, 0.2937)
            self.assertNotEqual(before["header_sha256"], after["header_sha256"])

    def test_build_index_rejects_invalid_score_and_class(self) -> None:
        cases = (
            ("1.1", "likely_benign", r"outside \[0, 1\]"),
            ("0.2", "uncertain", "unknown am_class"),
        )
        for score, label, message in cases:
            with self.subTest(score=score, label=label), tempfile.TemporaryDirectory() as tempdir:
                path = Path(tempdir) / "broken.tsv"
                path.write_text(
                    "uniprot_id\tprotein_variant\tam_pathogenicity\tam_class\n"
                    f"P00000\tV2L\t{score}\t{label}\n",
                    encoding="utf-8",
                )
                client = AlphaMissenseClient(AlphaMissenseSettings(predictions_path=str(path)))

                with self.assertRaisesRegex(AlphaMissenseUnavailableError, message):
                    client.build_index()

    def test_build_index_rejects_non_contiguous_accession_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            path = Path(tempdir) / "unsorted.tsv"
            path.write_text(
                "uniprot_id\tprotein_variant\tam_pathogenicity\tam_class\n"
                "P00000\tV2L\t0.2\tlikely_benign\n"
                "Q11111\tG3D\t0.5\tambiguous\n"
                "P00000\tA1T\t0.8\tlikely_pathogenic\n",
                encoding="utf-8",
            )
            client = AlphaMissenseClient(AlphaMissenseSettings(predictions_path=str(path)))

            with self.assertRaisesRegex(AlphaMissenseUnavailableError, "non-contiguous"):
                client.build_index()

    def test_compressed_input_fails_with_specific_guidance(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            path = Path(tempdir) / "predictions.tsv.gz"
            with gzip.open(path, "wt", encoding="utf-8") as handle:
                handle.write("uniprot_id\tprotein_variant\tam_pathogenicity\tam_class\n")
            client = AlphaMissenseClient(AlphaMissenseSettings(predictions_path=str(path)))

            with self.assertRaisesRegex(AlphaMissenseUnavailableError, "uncompressed TSV"):
                client.build_index()

    def test_status_checks_header_and_index_without_scanning_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            fixture = _write_fixture(Path(tempdir))
            settings = AlphaMissenseSettings(
                predictions_path=str(fixture),
                dataset_version="fixture-v1",
                license="CC-BY-NC-SA-4.0",
            )
            client = AlphaMissenseClient(settings)
            client.build_index()

            status = client.status()

            self.assertTrue(status["exists"])
            self.assertTrue(status["uncompressed"])
            self.assertTrue(status["schema_valid"])
            self.assertTrue(status["index_valid"])
            self.assertEqual(status["dataset_version"], "fixture-v1")
            self.assertEqual(status["file_size"], fixture.stat().st_size)
            self.assertEqual(status["license"], "CC-BY-NC-SA-4.0")

    def test_pipeline_predict_variant_effect_returns_model_evidence_record(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            fixture = _write_fixture(Path(tempdir))
            pipeline = AutonomousBioPipeline.from_config(None)
            pipeline.settings.alphamissense.predictions_path = str(fixture)
            pipeline.alphamissense = AlphaMissenseClient(pipeline.settings.alphamissense)

            record = pipeline.predict_variant_effect("P00000", "V2L")

        self.assertEqual(record["model"], "AlphaMissense")
        self.assertEqual(record["tool"], "predict_variant_effect")
        self.assertEqual(record["prediction"]["protein_variant"], "V2L")
        self.assertEqual(record["prediction"]["am_class"], "likely_benign")
        self.assertEqual(record["claim_tier"], "predicted_high")
        self.assertEqual(record["provenance"]["license"], "CC-BY-NC-SA-4.0")

    @unittest.skipUnless(os.environ.get("GODSGATE_RUN_NETWORK_TESTS"), "real AlphaMissense file smoke test is opt-in")
    def test_real_file_smoke_test_is_opt_in(self) -> None:
        path = os.environ.get("GODSGATE_ALPHAMISSENSE_TSV", "")
        self.assertTrue(path, "Set GODSGATE_ALPHAMISSENSE_TSV to an uncompressed AlphaMissense TSV.")
        client = AlphaMissenseClient(AlphaMissenseSettings(predictions_path=path))
        self.assertTrue(client.available())


def _write_fixture(root: Path) -> Path:
    path = root / "alphamissense_fixture.tsv"
    path.write_text(
        "\n".join(
            [
                "uniprot_id\tprotein_variant\tam_pathogenicity\tam_class",
                "A0A024R1R8\tM1A\t0.4673\tambiguous",
                "A0A024R1R8\tM1C\t0.3828\tambiguous",
                "P00000\tA1T\t0.6123\tlikely_pathogenic",
                "P00000\tV2L\t0.2937\tlikely_benign",
                "Q11111\tG3D\t0.5328\tambiguous",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    return path


if __name__ == "__main__":
    unittest.main()
