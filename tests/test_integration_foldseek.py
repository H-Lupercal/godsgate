from __future__ import annotations

import os
import shutil
import unittest

from bioagent.config import FoldseekSettings
from bioagent.integrations.foldseek import FoldseekController


TINY_CIF = """data_query
#
loop_
_atom_site.group_PDB
_atom_site.id
ATOM 1
#
"""


@unittest.skipUnless(
    shutil.which("foldseek") and os.environ.get("GODSGATE_FOLDSEEK_DB"),
    "Foldseek or test DB not available",
)
class FoldseekIntegrationTests(unittest.TestCase):
    def test_local_foldseek_search_returns_result_shape(self) -> None:
        controller = FoldseekController(
            FoldseekSettings(target_database=os.environ["GODSGATE_FOLDSEEK_DB"], remote_mode="never")
        )

        result = controller.search(TINY_CIF, query_id="tiny")

        self.assertEqual(result.backend, "local")
        self.assertEqual(result.source_program, "foldseek")


if __name__ == "__main__":
    unittest.main()
