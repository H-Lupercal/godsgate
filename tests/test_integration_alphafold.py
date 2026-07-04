from __future__ import annotations

import os
import unittest

from bioagent.config import AlphafoldSettings
from bioagent.integrations.alphafold import AlphafoldClient


@unittest.skipUnless(os.environ.get("GODSGATE_RUN_NETWORK_TESTS"), "network tests disabled")
class AlphafoldIntegrationTests(unittest.TestCase):
    def test_fetch_known_alphafold_structure(self) -> None:
        result = AlphafoldClient(AlphafoldSettings()).fetch_structure("P00520")

        self.assertIn(result.structure_format, {"cif", "pdb"})
        self.assertTrue(result.structure_text.strip())


if __name__ == "__main__":
    unittest.main()
