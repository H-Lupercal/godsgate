from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from bioagent.writing.style_profile import extract_style_profile


class StyleProfileTests(unittest.TestCase):
    def test_extract_style_profile_uses_neutral_defaults_when_reference_is_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            missing_reference = Path(tempdir) / "missing_reference.md"

            profile = extract_style_profile(missing_reference)

        self.assertEqual(profile["reference_path"], str(missing_reference))
        self.assertEqual(profile["tone"], "measured, specific, manuscript-focused")
        self.assertEqual(profile["fallback_reason"], "missing_style_reference")


if __name__ == "__main__":
    unittest.main()
