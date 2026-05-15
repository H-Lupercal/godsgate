from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from bioagent.config import BlastSettings
from bioagent.integrations.blast import BlastController


class BlastIntegrationTests(unittest.TestCase):
    @unittest.skipIf(shutil.which("blastn") is None, "blastn not installed")
    @unittest.skipIf(shutil.which("makeblastdb") is None, "makeblastdb not installed")
    def test_blast_controller_runs_against_tiny_local_db(self) -> None:
        with tempfile.TemporaryDirectory(prefix="bioagent-blast-it-") as tempdir:
            root = Path(tempdir)
            db_fasta = root / "db.fasta"
            db_prefix = root / "tinydb"
            db_fasta.write_text(
                ">seq1\nACGTACGTACGTACGT\n>seq2\nACGTACGTAAAAACGT\n",
                encoding="utf-8",
            )
            subprocess.run(
                ["makeblastdb", "-in", str(db_fasta), "-dbtype", "nucl", "-out", str(db_prefix)],
                check=True,
                capture_output=True,
                text=True,
            )
            controller = BlastController(
                BlastSettings(
                    enabled=True,
                    database_root=tempdir,
                    nt_database="tinydb",
                    max_target_seqs=5,
                )
            )

            hits = controller.run("ACGTACGTACGTACGT", "blastn", "tinydb")

            self.assertTrue(hits)
            self.assertEqual(hits[0].accession, "seq1")

    def test_build_command_uses_short_query_tuning_only_for_short_blastn(self) -> None:
        controller = BlastController(BlastSettings(short_query_threshold=30, short_query_word_size=4))

        short_command = controller.build_command(
            sequence="ACGTACGTACGTACGT",
            program="blastn",
            database_name="tinydb",
            query_path=Path("/tmp/query.fasta"),
            output_path=Path("/tmp/out.tsv"),
            binary="blastn",
        )
        long_command = controller.build_command(
            sequence="ACGTACGTACGTACGTACGTACGTACGTACGT",
            program="blastn",
            database_name="tinydb",
            query_path=Path("/tmp/query.fasta"),
            output_path=Path("/tmp/out.tsv"),
            binary="blastn",
        )
        protein_command = controller.build_command(
            sequence="MKTAYIAKQ",
            program="blastp",
            database_name="tinydb",
            query_path=Path("/tmp/query.fasta"),
            output_path=Path("/tmp/out.tsv"),
            binary="blastp",
        )

        self.assertIn("blastn-short", short_command)
        self.assertIn("4", short_command)
        self.assertNotIn("blastn-short", long_command)
        self.assertNotIn("blastn-short", protein_command)

    def test_build_command_resolves_database_prefix_paths(self) -> None:
        with tempfile.TemporaryDirectory(prefix="bioagent-blast-paths-") as tempdir:
            root = Path(tempdir)
            prefix = root / "tinydb"
            prefix.with_suffix(".nin").write_text("", encoding="utf-8")
            prefix.with_suffix(".nsq").write_text("", encoding="utf-8")
            literal = root / "literaldb"
            literal.mkdir()

            controller = BlastController(BlastSettings(database_root=tempdir))

            prefix_command = controller.build_command(
                sequence="ACGTACGTACGTACGT",
                program="blastn",
                database_name="tinydb",
                query_path=Path("/tmp/query.fasta"),
                output_path=Path("/tmp/out.tsv"),
                binary="blastn",
            )
            literal_command = controller.build_command(
                sequence="ACGTACGTACGTACGT",
                program="blastn",
                database_name="literaldb",
                query_path=Path("/tmp/query.fasta"),
                output_path=Path("/tmp/out.tsv"),
                binary="blastn",
            )
            external_command = controller.build_command(
                sequence="ACGTACGTACGTACGT",
                program="blastn",
                database_name="externaldb",
                query_path=Path("/tmp/query.fasta"),
                output_path=Path("/tmp/out.tsv"),
                binary="blastn",
            )

            self.assertEqual(prefix_command[prefix_command.index("-db") + 1], str(prefix))
            self.assertEqual(literal_command[literal_command.index("-db") + 1], str(literal))
            self.assertEqual(external_command[external_command.index("-db") + 1], "externaldb")


if __name__ == "__main__":
    unittest.main()
