from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bioagent.cli import main
from bioagent.config import Settings
from bioagent.models import FunctionHypothesis, PipelineState


class OrganismDisambiguationCliTests(unittest.TestCase):
    def test_run_bare_gene_symbol_applies_default_hint_and_writes_provenance(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            output_dir = Path(tempdir) / "run-output"
            pipeline = _FakePipeline(output_dir)
            stderr = io.StringIO()

            with patch("bioagent.cli.AutonomousBioPipeline.from_config", return_value=pipeline), patch(
                "sys.argv",
                ["bioagent", "run", "TP53", "--json"],
            ), contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(io.StringIO()):
                main()

            provenance = json.loads((output_dir / "analysis" / "input_provenance.json").read_text(encoding="utf-8"))

        self.assertEqual(pipeline.adapter.raw_input, "TP53 [Homo sapiens]")
        self.assertIn("TP53 [Homo sapiens]", stderr.getvalue())
        self.assertEqual(provenance["organism_basis"], "config_default")
        self.assertTrue(provenance["organism_defaulted"])
        self.assertEqual(provenance["original_input"], "TP53")
        self.assertEqual(provenance["effective_input"], "TP53 [Homo sapiens]")

    def test_run_organism_flag_injects_hint_without_default_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            output_dir = Path(tempdir) / "run-output"
            pipeline = _FakePipeline(output_dir)
            stderr = io.StringIO()

            with patch("bioagent.cli.AutonomousBioPipeline.from_config", return_value=pipeline), patch(
                "sys.argv",
                ["bioagent", "run", "TP53", "--organism", "Mus musculus", "--json"],
            ), contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(io.StringIO()):
                main()

        self.assertEqual(pipeline.adapter.raw_input, "TP53 [Mus musculus]")
        self.assertEqual(stderr.getvalue(), "")
        self.assertFalse((output_dir / "analysis" / "input_provenance.json").exists())

    def test_research_paper_bare_gene_symbol_applies_default_hint(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            output_dir = Path(tempdir) / "paper-output"
            pipeline = _FakePipeline(output_dir)
            stderr = io.StringIO()

            with patch("bioagent.cli.AutonomousBioPipeline.from_config", return_value=pipeline), patch(
                "sys.argv",
                ["bioagent", "research-paper", "TP53", "--json"],
            ), contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(io.StringIO()):
                main()

            provenance = json.loads((output_dir / "analysis" / "input_provenance.json").read_text(encoding="utf-8"))

        self.assertEqual(pipeline.adapter.raw_input, "TP53 [Homo sapiens]")
        self.assertIn("TP53 [Homo sapiens]", stderr.getvalue())
        self.assertEqual(provenance["organism_basis"], "config_default")
        self.assertTrue(provenance["organism_defaulted"])


class _FakePipeline:
    def __init__(self, output_dir: Path) -> None:
        self.settings = Settings()
        self.settings.pipeline.default_organism = "Homo_sapiens"
        self.adapter = _FakeAdapter(output_dir)

    def agent_adapter(self, agent_name: str, workflow_path: str | None = None):
        return self.adapter


class _FakeAdapter:
    def __init__(self, output_dir: Path) -> None:
        self.output_dir = output_dir
        self.raw_input = ""

    def run(self, raw_input: str, **kwargs) -> dict[str, object]:
        self.raw_input = raw_input
        self.output_dir.mkdir(parents=True, exist_ok=True)
        state = PipelineState(
            run_id="run-1",
            input_value=raw_input,
            started_at="2026-06-29T00:00:00Z",
            output_dir=str(self.output_dir),
        )
        return {
            "state": state,
            "report_paths": {"markdown": str(self.output_dir / "report.md"), "json": str(self.output_dir / "report.json")},
            "inference": FunctionHypothesis(summary="ok", confidence=0.1, rationale=[]),
            "alignment": None,
        }


if __name__ == "__main__":
    unittest.main()
