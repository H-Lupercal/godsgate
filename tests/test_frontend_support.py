from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from bioagent.app.main import _runtime_options_from_payload
from bioagent.app.store import ResearchRunStore


class FrontendSupportTests(unittest.TestCase):
    def test_frontend_static_assets_are_present_and_wired(self):
        root = Path(__file__).resolve().parents[1]
        page = (root / "frontend" / "index.html").read_text(encoding="utf-8")

        self.assertIn("Godsgate Research Paper Agent", page)
        self.assertIn('/frontend/styles.css', page)
        self.assertIn('/frontend/app.js', page)
        self.assertIn("New Research Paper Run", page)
        self.assertIn("Hermes is the primary default runtime", page)
        self.assertIn("local tools and datasets", page)
        self.assertTrue((root / "frontend" / "styles.css").is_file())
        self.assertTrue((root / "frontend" / "app.js").is_file())

    def test_run_store_lists_and_reads_research_runs(self):
        with tempfile.TemporaryDirectory() as directory:
            run_dir = Path(directory) / "run-123"
            (run_dir / "quality_checks").mkdir(parents=True)
            (run_dir / "evidence").mkdir(parents=True)
            (run_dir / "manuscript").mkdir(parents=True)
            (run_dir / "state.json").write_text(
                '{"run_id":"run-123","input_value":"topic","started_at":"2026-01-01T00:00:00Z","output_dir":"%s","context":{"research_plan":{"paper_type":"computational_bioinformatics_research_paper"}}}'
                % run_dir,
                encoding="utf-8",
            )
            (run_dir / "final_research_paper.md").write_text("# paper\n", encoding="utf-8")
            (run_dir / "quality_checks" / "final_validation_report.md").write_text("# ok\n", encoding="utf-8")
            (run_dir / "quality_checks" / "unsupported_claims.json").write_text("[]\n", encoding="utf-8")
            (run_dir / "quality_checks" / "evidence_quality.json").write_text('{"passed":false}\n', encoding="utf-8")
            (run_dir / "evidence" / "evidence_graph.json").write_text('{"nodes":[],"edges":[]}\n', encoding="utf-8")
            (run_dir / "manuscript" / "references.json").write_text("[]\n", encoding="utf-8")
            (run_dir / "events.jsonl").write_text('{"event":"paper_compiled"}\n', encoding="utf-8")

            store = ResearchRunStore(directory)
            runs = store.list_runs()
            detail = store.get_run("run-123")

            self.assertEqual(len(runs), 1)
            self.assertTrue(runs[0]["has_paper"])
            self.assertEqual(detail["state"]["run_id"], "run-123")
            self.assertTrue(detail["artifacts"]["evidence_graph"].endswith("evidence_graph.json"))
            self.assertTrue(detail["artifacts"]["unsupported_claims"].endswith("unsupported_claims.json"))
            self.assertTrue(detail["artifacts"]["evidence_quality"].endswith("evidence_quality.json"))
            self.assertEqual(store.get_events("run-123")[0]["event"], "paper_compiled")

    def test_api_runtime_options_map_organism_hint_to_context(self):
        options = _runtime_options_from_payload(
            {
                "topic": "Build a TP53 paper",
                "organism_hint": "Homo sapiens",
                "pipeline_mode": "always",
                "research_mode": "always",
            }
        )

        self.assertEqual(options["context"], "Homo sapiens")
        self.assertEqual(options["pipeline_mode"], "always")
        self.assertEqual(options["research_mode"], "always")

    def test_api_runtime_options_keep_explicit_context_over_organism_hint(self):
        options = _runtime_options_from_payload(
            {
                "topic": "Build a TP53 paper",
                "context": "Use TP53 [Mus musculus]",
                "organism_hint": "Homo sapiens",
            }
        )

        self.assertEqual(options["context"], "Use TP53 [Mus musculus]")


if __name__ == "__main__":
    unittest.main()
