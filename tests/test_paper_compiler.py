from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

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


if __name__ == "__main__":
    unittest.main()
