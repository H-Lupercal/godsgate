from __future__ import annotations

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from bioagent.models import SectionDraft
from bioagent.writing.compiler import compile_manuscript


class PaperCompilerTests(unittest.TestCase):
    def test_compiler_always_generates_markdown_and_html(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            outputs = compile_manuscript(
                tempdir,
                "Test Paper",
                [
                    SectionDraft(section_name="Introduction", content="## Introduction\n\nHello world.\n"),
                    SectionDraft(section_name="Conclusion", content="## Conclusion\n\nDone.\n"),
                ],
            )

            self.assertTrue(Path(outputs["markdown"]).is_file())
            self.assertTrue(Path(outputs["html"]).is_file())
            self.assertIn("converter_error", outputs)

    def test_compile_manuscript_only_runs_requested_converters(self) -> None:
        section = SectionDraft(section_name="Methods", content="## Methods\n\nText.", citations=[], claim_ids=[])
        with tempfile.TemporaryDirectory() as directory:
            with patch("bioagent.writing.compiler.shutil.which", return_value="/usr/bin/pandoc"):
                with patch("bioagent.writing.compiler.subprocess.run") as run:
                    outputs = compile_manuscript(
                        directory,
                        "Title",
                        [section],
                        requested_formats=["md", "html", "docx"],
                    )

        self.assertEqual(run.call_count, 1)
        self.assertIsNone(outputs["pdf"])
        self.assertIsNone(outputs["converter_error"])


if __name__ == "__main__":
    unittest.main()
