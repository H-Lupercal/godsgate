from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import json
import tempfile
import unittest

import bioagent.datasets.blast as blast_datasets
import bioagent.integrations.blast as blast_module
from bioagent.config import BlastSettings
from bioagent.integrations.blast import BlastController, _local_blast_database_publication_ready, inspect_blast_database
from bioagent.models import SequenceRecord, SequenceType
from bioagent.pipeline.homology import HomologySearchEngine
from bioagent.research.novelty import publication_grade_search_completed


class CuratedBlastDatabaseTests(unittest.TestCase):
    def test_build_curated_blast_database_from_fasta_writes_sidecar_and_runs_makeblastdb(self) -> None:
        with tempfile.TemporaryDirectory(prefix="godsgate-curated-blast-") as tempdir:
            root = Path(tempdir)
            fasta = root / "panel.fasta"
            fasta.write_text(">seq1\nMKTAYIAKQ\n>seq2\nMKTAYVAKQ\n>seq3\nMKTAYVAKR\n", encoding="utf-8")
            calls: list[list[str]] = []
            original_which = blast_datasets.shutil.which
            original_run = blast_datasets.subprocess.run
            try:
                blast_datasets.shutil.which = lambda binary: "/usr/bin/makeblastdb" if binary == "makeblastdb" else None  # type: ignore[assignment]

                def fake_run(command, *, check, capture_output, text):
                    calls.append(list(command))
                    out_prefix = Path(command[command.index("-out") + 1])
                    out_prefix.with_suffix(".pin").write_text("index", encoding="utf-8")
                    out_prefix.with_suffix(".psq").write_text("seq", encoding="utf-8")
                    return SimpleNamespace(returncode=0, stdout="", stderr="")

                blast_datasets.subprocess.run = fake_run  # type: ignore[assignment]

                marker = blast_datasets.build_curated_blast_database(
                    database_root=tempdir,
                    name="globin_panel",
                    dbtype="prot",
                    from_fasta=str(fasta),
                    organism="Homo sapiens",
                    email="researcher@example.org",
                )
            finally:
                blast_datasets.shutil.which = original_which  # type: ignore[assignment]
                blast_datasets.subprocess.run = original_run  # type: ignore[assignment]

            sidecar = root / "globin_panel.curated.json"
            self.assertEqual(marker["scientific_quality"], "curated_panel")
            self.assertEqual(marker["sequence_count"], 3)
            self.assertEqual(marker["dbtype"], "prot")
            self.assertEqual(marker["organism"], "Homo sapiens")
            self.assertTrue(sidecar.is_file())
            self.assertEqual(json.loads(sidecar.read_text(encoding="utf-8"))["sequence_count"], 3)
            self.assertEqual(calls[0][0], "/usr/bin/makeblastdb")
            self.assertEqual(calls[0][calls[0].index("-dbtype") + 1], "prot")

    def test_curated_sidecar_controls_inspection_and_publication_readiness(self) -> None:
        with tempfile.TemporaryDirectory(prefix="godsgate-curated-inspect-") as tempdir:
            root = Path(tempdir)
            (root / "globin_panel.pin").write_text("index", encoding="utf-8")
            (root / "globin_panel.psq").write_text("seq", encoding="utf-8")
            (root / "globin_panel.curated.json").write_text(
                json.dumps(
                    {
                        "database": "globin_panel",
                        "scientific_quality": "curated_panel",
                        "dbtype": "prot",
                        "sequence_count": 3,
                        "source": "panel.fasta",
                    }
                ),
                encoding="utf-8",
            )

            metadata = inspect_blast_database(tempdir, "globin_panel")

            self.assertEqual(metadata["scientific_quality"], "curated_panel")
            self.assertEqual(metadata["dbtype"], "prot")
            self.assertFalse(metadata["looks_like_smoke_test"])
            self.assertFalse(metadata["is_tiny"])
            self.assertFalse(_local_blast_database_publication_ready(tempdir, "globin_panel"))

    def test_curated_database_routes_compatible_searches_locally_without_publication_grade(self) -> None:
        with tempfile.TemporaryDirectory(prefix="godsgate-curated-routing-") as tempdir:
            _write_curated_marker(Path(tempdir), "globin_prot", "prot")
            _write_curated_marker(Path(tempdir), "globin_nucl", "nucl")
            settings = BlastSettings(database_root=tempdir, remote_mode="fallback")
            settings.curated_protein_database = "globin_prot"
            settings.curated_nucleotide_database = "globin_nucl"
            controller = BlastController(settings)

            protein_backend = controller.resolve_backend("globin_prot")
            nucleotide_backend = controller.resolve_backend("globin_nucl")

            self.assertEqual(protein_backend["backend"], "local_blast")
            self.assertEqual(protein_backend["scientific_quality"], "curated_panel")
            self.assertFalse(protein_backend["database_publication_ready"])
            self.assertFalse(controller._should_use_remote("globin_prot"))
            self.assertEqual(nucleotide_backend["backend"], "local_blast")
            self.assertEqual(nucleotide_backend["scientific_quality"], "curated_panel")
            self.assertFalse(controller._should_use_remote("globin_nucl"))

    def test_homology_plan_prefers_curated_database_by_program_type(self) -> None:
        settings = BlastSettings(parallel_variants=False)
        settings.curated_protein_database = "globin_prot"
        settings.curated_nucleotide_database = "globin_nucl"
        engine = HomologySearchEngine(settings)
        record = SequenceRecord("NP_000508.1", "MKTAYIAKQ", SequenceType.PROTEIN)

        plan = engine._build_plan(record, None)

        self.assertEqual([item["program"] for item in plan], ["blastp", "tblastn"])
        self.assertEqual([item["database"] for item in plan], ["globin_prot", "globin_nucl"])

    def test_makeblastdb_missing_blocks_curated_build(self) -> None:
        with tempfile.TemporaryDirectory(prefix="godsgate-curated-missing-") as tempdir:
            fasta = Path(tempdir) / "panel.fasta"
            fasta.write_text(">seq1\nMKTAYIAKQ\n", encoding="utf-8")
            original_which = blast_datasets.shutil.which
            try:
                blast_datasets.shutil.which = lambda binary: None  # type: ignore[assignment]

                with self.assertRaises(blast_datasets.BlastDatasetError):
                    blast_datasets.build_curated_blast_database(
                        database_root=tempdir,
                        name="globin_panel",
                        dbtype="prot",
                        from_fasta=str(fasta),
                    )
            finally:
                blast_datasets.shutil.which = original_which  # type: ignore[assignment]

    def test_curated_panel_does_not_satisfy_publication_grade_novelty_gate(self) -> None:
        self.assertFalse(
            publication_grade_search_completed(
                {
                    "search_provenance": [
                        {
                            "program": "blastp",
                            "database": "globin_panel",
                            "backend": "local_blast",
                            "database_publication_ready": False,
                            "scientific_quality": "curated_panel",
                            "completed": True,
                        }
                    ]
                }
            )
        )


def _write_curated_marker(root: Path, name: str, dbtype: str) -> None:
    suffixes = (".pin", ".psq") if dbtype == "prot" else (".nin", ".nsq")
    for suffix in suffixes:
        (root / f"{name}{suffix}").write_text("db", encoding="utf-8")
    (root / f"{name}.curated.json").write_text(
        json.dumps(
            {
                "database": name,
                "scientific_quality": "curated_panel",
                "dbtype": dbtype,
                "sequence_count": 3,
                "source": f"{name}.fasta",
            }
        ),
        encoding="utf-8",
    )

