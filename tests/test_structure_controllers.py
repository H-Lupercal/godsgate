from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bioagent.config import AlphafoldSettings, FoldseekSettings, Settings
from bioagent.controller import AutonomousBioPipeline
from bioagent.integrations.alphafold import (
    AlphafoldClient,
    AlphafoldNotFoundError,
    AlphafoldUnavailableError,
)
from bioagent.integrations.foldseek import (
    FoldseekController,
    FoldseekPrerequisiteError,
    FoldseekRemoteError,
    FoldseekUnavailableError,
)
from bioagent.tools.registry import build_tool_registry


class AlphafoldClientTests(unittest.TestCase):
    def test_fetch_structure_downloads_requested_format_and_metadata(self) -> None:
        metadata = [
            {
                "cifUrl": "https://example.org/AF-P1-F1.cif",
                "entryId": "AF-P1-F1-model_v4",
                "uniprotAccession": "P1",
                "latestVersion": 4,
                "globalMetricValue": 91.2,
            }
        ]
        with patch("bioagent.integrations.alphafold.http_get_json", return_value=metadata), patch(
            "bioagent.integrations.alphafold.http_get_text", return_value="data_AF\n#"
        ):
            result = AlphafoldClient(AlphafoldSettings()).fetch_structure("p1")

        self.assertEqual(result.uniprot_accession, "P1")
        self.assertEqual(result.entry_id, "AF-P1-F1-model_v4")
        self.assertEqual(result.model_version, "4")
        self.assertEqual(result.structure_format, "cif")
        self.assertEqual(result.structure_text, "data_AF\n#")
        self.assertAlmostEqual(result.mean_plddt or 0.0, 91.2)
        self.assertEqual(result.source_url, "https://example.org/AF-P1-F1.cif")

    def test_fetch_structure_reports_disabled_and_missing_models(self) -> None:
        with self.assertRaises(AlphafoldUnavailableError):
            AlphafoldClient(AlphafoldSettings(enabled=False)).fetch_structure("P1")

        with patch("bioagent.integrations.alphafold.http_get_json", return_value=[]):
            with self.assertRaises(AlphafoldNotFoundError):
                AlphafoldClient(AlphafoldSettings()).fetch_structure("P1")

    def test_fetch_structure_falls_back_to_available_format(self) -> None:
        metadata = [{"pdbUrl": "https://example.org/AF-P1-F1.pdb", "uniprotAccession": "P1"}]
        with patch("bioagent.integrations.alphafold.http_get_json", return_value=metadata), patch(
            "bioagent.integrations.alphafold.http_get_text", return_value="ATOM\n"
        ):
            result = AlphafoldClient(AlphafoldSettings(structure_format="cif")).fetch_structure("P1")

        self.assertEqual(result.structure_format, "pdb")
        self.assertEqual(result.structure_text, "ATOM\n")
        self.assertEqual(result.source_url, "https://example.org/AF-P1-F1.pdb")


class FoldseekControllerTests(unittest.TestCase):
    def test_local_search_parses_full_and_short_rows_and_skips_empty_targets(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            db_path = Path(tempdir) / "foldseek-db"
            db_path.write_text("db", encoding="utf-8")

            def fake_run(command, check, capture_output, text, timeout):
                out_path = Path(command[4])
                out_path.write_text(
                    "\n".join(
                        [
                            "query\tAF-P2-F1\t0.42\t1e-09\t88\t0.77\t0.66\t0.99\t0.8\tkinase fold",
                            "query\t\t0.10\t1\t1\t0.1\t0.1\t0.1\t0.1\tempty target",
                            "query\tshort-target\t0.20",
                        ]
                    ),
                    encoding="utf-8",
                )

            with patch("bioagent.integrations.foldseek.shutil.which", return_value="/usr/bin/foldseek"), patch(
                "bioagent.integrations.foldseek.subprocess.run", side_effect=fake_run
            ):
                result = FoldseekController(
                    FoldseekSettings(target_database=str(db_path), remote_mode="never")
                ).search("data_AF\n#", query_id="P1")

        self.assertEqual(result.query_id, "P1")
        self.assertEqual(result.backend, "local")
        self.assertEqual(result.database, "foldseek-db")
        self.assertEqual(len(result.hits), 2)
        self.assertEqual(result.hits[0].target, "AF-P2-F1")
        self.assertEqual(result.hits[0].target_description, "kinase fold")
        self.assertAlmostEqual(result.hits[0].tm_score or 0.0, 0.8)
        self.assertAlmostEqual(result.hits[0].evalue or 0.0, 1e-9)
        self.assertAlmostEqual(result.hits[0].probability or 0.0, 0.99)
        self.assertAlmostEqual(result.hits[0].seq_identity or 0.0, 0.42)
        self.assertAlmostEqual(result.hits[0].query_coverage or 0.0, 0.77)
        self.assertAlmostEqual(result.hits[0].target_coverage or 0.0, 0.66)
        self.assertEqual(result.hits[0].source, "foldseek_local")
        self.assertEqual(result.hits[1].target, "short-target")
        self.assertIsNone(result.hits[1].evalue)
        self.assertIsNone(result.hits[1].tm_score)

    def test_search_reports_disabled_empty_and_missing_local_prerequisites(self) -> None:
        with self.assertRaises(FoldseekUnavailableError):
            FoldseekController(FoldseekSettings(enabled=False)).search("data_AF\n#")

        with self.assertRaises(FoldseekPrerequisiteError):
            FoldseekController(FoldseekSettings()).search("")

        with patch("bioagent.integrations.foldseek.shutil.which", return_value=None):
            with self.assertRaisesRegex(FoldseekUnavailableError, "binary"):
                FoldseekController(FoldseekSettings(remote_mode="never")).search("data_AF\n#")

        with patch("bioagent.integrations.foldseek.shutil.which", return_value="/usr/bin/foldseek"):
            with self.assertRaisesRegex(FoldseekPrerequisiteError, "No local Foldseek database"):
                FoldseekController(FoldseekSettings(target_database="/missing/db", remote_mode="never")).search("data_AF\n#")

    def test_remote_selection_modes_follow_local_readiness(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            db_path = Path(tempdir) / "foldseek-db"
            db_path.write_text("db", encoding="utf-8")
            never = FoldseekController(FoldseekSettings(target_database=str(db_path), remote_mode="never"))
            always = FoldseekController(FoldseekSettings(target_database=str(db_path), remote_mode="always"))
            fallback = FoldseekController(FoldseekSettings(target_database=str(db_path), remote_mode="fallback"))

            with patch("bioagent.integrations.foldseek.shutil.which", return_value="/usr/bin/foldseek"):
                self.assertFalse(never._should_use_remote())
                self.assertTrue(always._should_use_remote())
                self.assertFalse(fallback._should_use_remote())
            with patch("bioagent.integrations.foldseek.shutil.which", return_value=None):
                self.assertTrue(fallback._should_use_remote())

    def test_parse_remote_results_and_empty_payload(self) -> None:
        controller = FoldseekController(FoldseekSettings(max_target_seqs=10))
        hits = controller._parse_remote_results(
            {
                "results": [
                    {
                        "db": "afdb50",
                        "alignments": [
                            [
                                {
                                    "target": "AF-P2-F1",
                                    "eval": 1e-9,
                                    "prob": 0.99,
                                    "alntmscore": 0.8,
                                    "fident": 0.4,
                                    "targetHeader": "kinase",
                                }
                            ]
                        ],
                    }
                ]
            }
        )

        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].target, "AF-P2-F1")
        self.assertEqual(hits[0].target_description, "kinase")
        self.assertAlmostEqual(hits[0].tm_score or 0.0, 0.8)
        self.assertEqual(hits[0].source, "foldseek_remote")
        self.assertEqual(controller._parse_remote_results({}), [])

    def test_remote_failure_raises_without_fake_hits(self) -> None:
        controller = FoldseekController(FoldseekSettings(remote_mode="always", remote_timeout_seconds=1))
        with patch("bioagent.integrations.foldseek.urllib.request.urlopen", side_effect=TimeoutError("offline")):
            with self.assertRaises(FoldseekRemoteError):
                controller.search("data_AF\n#", query_id="P1")


class StructureToolRegistryTests(unittest.TestCase):
    def test_pipeline_methods_and_registry_expose_structure_tools(self) -> None:
        pipeline = AutonomousBioPipeline(Settings())

        self.assertTrue(hasattr(pipeline, "fetch_alphafold_structure"))
        self.assertTrue(hasattr(pipeline, "run_structure_search"))

        manifest = build_tool_registry(pipeline).manifest()
        names = {item["name"] for item in manifest}

        self.assertIn("fetch_alphafold_structure", names)
        self.assertIn("run_structure_search", names)


if __name__ == "__main__":
    unittest.main()
