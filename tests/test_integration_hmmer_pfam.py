from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class HmmerPfamIntegrationTests(unittest.TestCase):
    @unittest.skipIf(shutil.which("hmmscan") is None, "hmmscan not installed")
    def test_hmmscan_runs_when_pfam_present(self) -> None:
        pfam_path = Path("data/domains/Pfam-A.hmm")
        if not pfam_path.exists():
            self.skipTest("Pfam-A.hmm not installed at data/domains/Pfam-A.hmm")

        with tempfile.TemporaryDirectory(prefix="bioagent-hmmer-it-") as tempdir:
            fasta = Path(tempdir) / "query.fasta"
            # Short protein; hmmscan may return no hits, but it should still execute.
            fasta.write_text(">q\nMKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQ\n", encoding="utf-8")
            domtbl = Path(tempdir) / "out.domtbl"
            subprocess.run(
                ["hmmscan", "--domtblout", str(domtbl), str(pfam_path), str(fasta)],
                check=True,
                capture_output=True,
                text=True,
            )
            self.assertTrue(domtbl.exists())


if __name__ == "__main__":
    unittest.main()

