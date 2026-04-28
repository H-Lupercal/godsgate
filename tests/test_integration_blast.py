from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class BlastIntegrationTests(unittest.TestCase):
    @unittest.skipIf(shutil.which("blastn") is None, "blastn not installed")
    @unittest.skipIf(shutil.which("makeblastdb") is None, "makeblastdb not installed")
    def test_blastn_runs_against_tiny_local_db(self) -> None:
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

            query_fasta = root / "query.fasta"
            query_fasta.write_text(">query\nACGTACGTACGTACGT\n", encoding="utf-8")
            out = subprocess.run(
                ["blastn", "-query", str(query_fasta), "-db", str(db_prefix), "-outfmt", "6 sacc pident evalue bitscore", "-max_target_seqs", "5"],
                check=True,
                capture_output=True,
                text=True,
            ).stdout
            self.assertIn("seq1", out)


if __name__ == "__main__":
    unittest.main()

