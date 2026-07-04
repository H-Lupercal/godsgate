from __future__ import annotations

import shutil
import unittest

from bioagent.config import ProfileHmmSettings
from bioagent.integrations.hmmer_profile import ProfileHmmController


@unittest.skipUnless(
    shutil.which("hmmbuild") is not None and shutil.which("hmmsearch") is not None,
    "hmmbuild/hmmsearch not installed",
)
class ProfileHmmIntegrationTests(unittest.TestCase):
    def test_hmmer_profile_build_and_search_runs_on_tiny_inputs(self) -> None:
        alignment = ">a\nMKTAYIAK\n>b\nMKTAYIAK\n>c\nMKTAYVAK\n"
        targets = ">target_match\nMKTAYIAK\n>target_other\nGGGGGGGG\n"
        result = ProfileHmmController(ProfileHmmSettings()).build_and_search(alignment, targets, profile_name="tiny")

        self.assertTrue(result.searched)
        self.assertGreaterEqual(len(result.hits), 1)


if __name__ == "__main__":
    unittest.main()
