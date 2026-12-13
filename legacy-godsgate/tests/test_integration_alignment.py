from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


class AlignmentIntegrationTests(unittest.TestCase):
    def _mafft_available(self) -> bool:
        return shutil.which("mafft") is not None

    def _clustalo_available(self) -> bool:
        return shutil.which("clustalo") is not None

    @unittest.skipUnless(shutil.which("mafft") is not None or shutil.which("clustalo") is not None, "mafft/clustalo not installed")
    def test_alignment_tool_runs(self) -> None:
        with tempfile.TemporaryDirectory(prefix="bioagent-align-it-") as tempdir:
            fasta = Path(tempdir) / "in.fasta"
            fasta.write_text(">a\nMKTAYIAKQ\n>b\nMKTAYIAKQ\n", encoding="utf-8")

            if self._mafft_available():
                out = subprocess.run(["mafft", "--auto", str(fasta)], check=True, capture_output=True, text=True).stdout
            else:
                out = subprocess.run(
                    ["clustalo", "--force", "--infile", str(fasta), "--outfile", "-", "--outfmt", "fasta"],
                    check=True,
                    capture_output=True,
                    text=True,
                ).stdout

            self.assertIn(">a", out)
            self.assertIn(">b", out)


if __name__ == "__main__":
    unittest.main()

