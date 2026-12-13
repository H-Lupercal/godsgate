from __future__ import annotations

import shutil
import unittest

from bioagent.config import IqtreeSettings
from bioagent.integrations.iqtree import IqtreeController


@unittest.skipUnless(
    shutil.which("iqtree3") is not None or shutil.which("iqtree2") is not None or shutil.which("iqtree") is not None,
    "IQ-TREE not installed",
)
class IqtreeIntegrationTests(unittest.TestCase):
    def test_iqtree_runs_on_tiny_alignment(self) -> None:
        alignment = ">a\nMKTAYIAK\n>b\nMKTAYIAK\n>c\nMKTAYVAK\n>d\nMKTAYVAK\n"
        result = IqtreeController(IqtreeSettings(ufboot_replicates=0)).run(alignment)

        self.assertIn("(", result.newick)
        for taxon in ("a", "b", "c", "d"):
            self.assertIn(taxon, result.newick)


if __name__ == "__main__":
    unittest.main()
