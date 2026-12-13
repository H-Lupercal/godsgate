from __future__ import annotations

from pathlib import Path
import subprocess
import unittest


class ProjectLeakageTests(unittest.TestCase):
    def test_removed_project_terms_are_not_tracked_defaults(self) -> None:
        root = Path(__file__).resolve().parents[1]
        banned_terms = [
            "cratero" + "stigma",
            "planta" + "gineum",
            "plante" + "gium",
            "crater" + "estoma",
            "resurrection" + "_lncrna",
            "resurrection " + "plant " + "lncRNA",
            "pipeline_" + "example",
        ]
        binary_suffixes = {
            ".docx",
            ".gz",
            ".h5",
            ".jpg",
            ".jpeg",
            ".pdf",
            ".png",
            ".sqlite",
            ".zip",
        }
        tracked = subprocess.check_output(["git", "ls-files"], cwd=root, text=True).splitlines()
        leaks: list[str] = []
        for relative in tracked:
            path = root / relative
            if not path.exists():
                continue
            lowered_path = relative.lower()
            if any(term.lower() in lowered_path for term in banned_terms):
                leaks.append(f"{relative}:path")
                continue
            if path.suffix.lower() in binary_suffixes:
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="ignore").lower()
            except OSError:
                continue
            for term in banned_terms:
                if term.lower() in text:
                    leaks.append(f"{relative}:content:{term}")
                    break

        self.assertEqual([], leaks)


if __name__ == "__main__":
    unittest.main()
