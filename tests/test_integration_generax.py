from __future__ import annotations

import shutil
import unittest

from bioagent.config import GeneraxSettings
from bioagent.integrations.generax import GeneraxController


@unittest.skipUnless(shutil.which("generax") is not None, "GeneRax not installed")
class GeneraxIntegrationTests(unittest.TestCase):
    def test_generax_reconciles_tiny_family_with_supplied_species_tree(self) -> None:
        alignment = ">gA\nMKTAYIAK\n>gB\nMKTAYIAK\n>gC\nMKTAYVAK\n"
        result = GeneraxController(GeneraxSettings()).reconcile(
            alignment,
            "(A,(B,C));",
            {"gA": "A", "gB": "B", "gC": "C"},
            family_name="family_1",
        )

        self.assertTrue(result.reconciled_gene_tree_newick)


if __name__ == "__main__":
    unittest.main()
