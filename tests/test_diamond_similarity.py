from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import json
import tempfile
import unittest

import bioagent.datasets.diamond as diamond_datasets
import bioagent.integrations.diamond as diamond_module
from bioagent.config import BlastSettings, DiamondSettings
from bioagent.integrations.diamond import DiamondController, inspect_diamond_database
from bioagent.models import SequenceRecord, SequenceType
from bioagent.pipeline.homology import HomologySearchEngine
from bioagent.research.novelty import publication_grade_search_completed


class DiamondSimilarityTests(unittest.TestCase):
    def test_describe_command_uses_diamond_blastp_with_scoped_parameters(self) -> None:
        with tempfile.TemporaryDirectory(prefix="godsgate-diamond-cmd-") as tempdir:
            root = Path(tempdir)
            _write_diamond_database(root, "swissprot")
            settings = DiamondSettings(database_root=tempdir)
            controller = DiamondController(settings)

            command = controller.describe_command("blastp", "swissprot", sequence="MKTAYIAKQ")

            self.assertEqual(command[0], "diamond")
            self.assertEqual(command[1], "blastp")
            self.assertIn("--very-sensitive", command)
            self.assertEqual(command[command.index("--db") + 1], str(root / "swissprot.dmnd"))
            self.assertEqual(command[command.index("--evalue") + 1], "1e-05")
            self.assertEqual(command[command.index("--max-target-seqs") + 1], "25")

    def test_run_parses_tabular_output_into_blasthits_with_diamond_annotations(self) -> None:
        with tempfile.TemporaryDirectory(prefix="godsgate-diamond-run-") as tempdir:
            root = Path(tempdir)
            _write_diamond_database(root, "swissprot")
            settings = DiamondSettings(database_root=tempdir)
            controller = DiamondController(settings)
            original_run = diamond_module.subprocess.run
            original_which = diamond_module.shutil.which
            try:
                diamond_module.shutil.which = lambda binary: "/usr/bin/diamond" if binary == "diamond" else None  # type: ignore[assignment]

                def fake_run(command, *, check, capture_output, text, timeout=None):
                    output_path = Path(command[command.index("--out") + 1])
                    output_path.write_text(
                        "query\tsp|P0DTC8|NS8_SARS2\t99.1\t121\t98.0\t2e-70\t240\tNon-structural protein 8\n",
                        encoding="utf-8",
                    )
                    return SimpleNamespace(returncode=0, stdout="", stderr="")

                diamond_module.subprocess.run = fake_run  # type: ignore[assignment]

                hits = controller.run("MKTAYIAKQ", "blastp", "swissprot")
            finally:
                diamond_module.subprocess.run = original_run  # type: ignore[assignment]
                diamond_module.shutil.which = original_which  # type: ignore[assignment]

            self.assertEqual(len(hits), 1)
            hit = hits[0]
            self.assertEqual(hit.accession, "sp|P0DTC8|NS8_SARS2")
            self.assertEqual(hit.organism, "unknown")
            self.assertEqual(hit.source_program, "diamond_blastp")
            self.assertEqual(hit.annotations["execution_backend"], "diamond_local")
            self.assertEqual(hit.annotations["database"], "swissprot")
            self.assertEqual(hit.annotations["database_scope"], "curated_public")
            self.assertEqual(hit.annotations["scientific_quality"], "curated_public")

    def test_swissprot_sidecar_metadata_is_scoped_not_publication_ready(self) -> None:
        with tempfile.TemporaryDirectory(prefix="godsgate-diamond-status-") as tempdir:
            root = Path(tempdir)
            _write_diamond_database(root, "swissprot", sequence_count=2, residue_count=20)

            metadata = inspect_diamond_database(tempdir, "swissprot")

            self.assertIsNotNone(metadata)
            self.assertEqual(metadata["scientific_quality"], "curated_public")
            self.assertEqual(metadata["database_scope"], "curated_public")
            self.assertFalse(metadata["publication_ready"])
            self.assertEqual(metadata["sequence_count"], 2)

    def test_build_swissprot_diamond_database_writes_sidecar_and_runs_makedb(self) -> None:
        with tempfile.TemporaryDirectory(prefix="godsgate-diamond-build-") as tempdir:
            root = Path(tempdir)
            fasta = root / "swissprot.fasta"
            fasta.write_text(">sp|A|A\nMKTAYIAKQ\n>sp|B|B\nMKTAYVAKQ\n", encoding="utf-8")
            calls: list[list[str]] = []
            original_run = diamond_datasets.subprocess.run
            original_which = diamond_datasets.shutil.which
            try:
                diamond_datasets.shutil.which = lambda binary: "/usr/bin/diamond" if binary == "diamond" else None  # type: ignore[assignment]

                def fake_run(command, *, check, capture_output, text):
                    calls.append(list(command))
                    Path(command[command.index("--db") + 1]).with_suffix(".dmnd").write_text("db", encoding="utf-8")
                    return SimpleNamespace(returncode=0, stdout="", stderr="")

                diamond_datasets.subprocess.run = fake_run  # type: ignore[assignment]

                marker = diamond_datasets.build_diamond_database(
                    database_root=tempdir,
                    database="swissprot",
                    from_fasta=str(fasta),
                )
            finally:
                diamond_datasets.subprocess.run = original_run  # type: ignore[assignment]
                diamond_datasets.shutil.which = original_which  # type: ignore[assignment]

            self.assertEqual(calls[0][:2], ["/usr/bin/diamond", "makedb"])
            self.assertEqual(marker["scientific_quality"], "curated_public")
            self.assertEqual(marker["database_scope"], "curated_public")
            self.assertFalse(marker["publication_ready"])
            self.assertEqual(marker["sequence_count"], 2)
            self.assertTrue((root / "swissprot.diamond.json").is_file())

    def test_homology_router_selects_diamond_for_protein_blastp_when_ready(self) -> None:
        with tempfile.TemporaryDirectory(prefix="godsgate-diamond-router-") as tempdir:
            _write_diamond_database(Path(tempdir), "swissprot")
            blast_settings = BlastSettings(enabled=True, remote_mode="never", parallel_variants=False)
            diamond_settings = DiamondSettings(database_root=tempdir, prefer_for_protein=True)
            engine = HomologySearchEngine(blast_settings, diamond_settings=diamond_settings)
            record = SequenceRecord("protein", "MKTAYIAKQ", SequenceType.PROTEIN)

            plan = engine._build_plan(record, None)
            routes = [engine.router.resolve(item).backend_name for item in plan]

            self.assertEqual(plan[0]["program"], "blastp")
            self.assertEqual(plan[0]["database"], "swissprot")
            self.assertEqual(routes[0], "diamond_local")
            self.assertEqual(routes[1], "blast")

    def test_diamond_curated_public_does_not_satisfy_publication_grade_gate(self) -> None:
        self.assertFalse(
            publication_grade_search_completed(
                {
                    "search_provenance": [
                        {
                            "program": "blastp",
                            "database": "swissprot",
                            "backend": "diamond_local",
                            "database_publication_ready": False,
                            "scientific_quality": "curated_public",
                            "completed": True,
                        }
                    ]
                }
            )
        )


def _write_diamond_database(root: Path, database: str, *, sequence_count: int = 1, residue_count: int = 9) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / f"{database}.dmnd").write_text("db", encoding="utf-8")
    (root / f"{database}.diamond.json").write_text(
        json.dumps(
            {
                "database": database,
                "backend": "diamond",
                "scientific_quality": "curated_public",
                "database_scope": "curated_public",
                "publication_ready": False,
                "exhaustive_public_sequence_space": False,
                "source": "SwissProt",
                "sequence_count": sequence_count,
                "residue_count": residue_count,
                "sensitivity_default": "very-sensitive",
            }
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    unittest.main()
