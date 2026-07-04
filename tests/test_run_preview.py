from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bioagent.config import Settings
from bioagent.research.run_preview import build_run_preview


class RunPreviewTests(unittest.TestCase):
    def test_local_sequence_preview_lists_ready_local_steps(self) -> None:
        settings = Settings()

        with _patched_preview_boundaries(
            decision={
                "execution_mode": "local_pipeline",
                "branch": "sequence_pipeline_local",
                "blocking_issues": [],
            },
            capability={
                "blast_nr": {"ready": True},
                "remote_blast": {"ready": False},
                "alignment": {"ready": True},
                "pfam": {"ready": True},
                "galaxy": {"authenticated": False, "blocker": "api_key_missing"},
            },
        ):
            preview = build_run_preview("MSTNPKPQRKTKRNTNRRPQDVKFPGGGQ", {}, settings)

        self.assertEqual(preview["plan"]["execution_mode"], "local_pipeline")
        self.assertIn("homology search", preview["plan"]["will_run"])
        self.assertIn("alignment", preview["plan"]["will_run"])
        self.assertIn("domain annotation", preview["plan"]["will_run"])
        self.assertIn("literature retrieval", preview["plan"]["will_run"])
        self.assertFalse(preview["plan"]["galaxy_gated"])

    def test_galaxy_preview_carries_auth_blocker(self) -> None:
        settings = Settings()

        with _patched_preview_boundaries(
            decision={
                "execution_mode": "galaxy_pipeline",
                "branch": "nonsequence_pipeline_bulk_rnaseq",
                "blocking_issues": [],
            },
            capability={"galaxy": {"authenticated": False, "blocker": "api_key_missing"}},
        ):
            preview = build_run_preview("bulk RNA-seq count matrix", {"pipeline_mode": "always"}, settings)

        self.assertEqual(preview["plan"]["galaxy_gated"], [{"step": "Galaxy execution", "blocker": "api_key_missing"}])
        self.assertTrue(preview["confirm_required"])

    def test_bare_symbol_preview_adds_organism_clarification(self) -> None:
        settings = Settings()

        with _patched_preview_boundaries(
            topic="TP53",
            decision={"execution_mode": "literature_only", "branch": "literature_only", "blocking_issues": []},
            capability={"galaxy": {"authenticated": False}},
        ):
            preview = build_run_preview("TP53", {}, settings)

        self.assertTrue(any("organism" in question.lower() for question in preview["clarifications"]))
        self.assertTrue(preview["confirm_required"])

    def test_preview_is_read_only(self) -> None:
        settings = Settings()
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            before = sorted(path.relative_to(root) for path in root.rglob("*"))
            with _patched_preview_boundaries(
                decision={"execution_mode": "literature_only", "branch": "literature_only", "blocking_issues": []},
                capability={"galaxy": {"authenticated": False}},
            ), patch("bioagent.research.run_preview.build_capability_matrix", side_effect=ImportError("absent")):
                with _cwd(root):
                    preview = build_run_preview("review TP53 literature", {}, settings)
            after = sorted(path.relative_to(root) for path in root.rglob("*"))

        self.assertEqual(before, after)
        self.assertEqual(preview["plan"]["execution_mode"], "literature_only")

    def test_web_preview_endpoint_returns_preview_payload(self) -> None:
        from bioagent.app.main import _make_handler

        expected = {
            "intent": {"work_mode": "research_only"},
            "clarifications": [],
            "plan": {"execution_mode": "literature_only", "will_run": ["literature retrieval"], "galaxy_gated": [], "blocked": []},
            "capability": {},
            "confirm_required": False,
        }
        with patch("bioagent.app.main.Settings.load", return_value=Settings()), patch(
            "bioagent.app.main.build_run_preview",
            return_value=expected,
        ) as preview_call:
            handler_cls = _make_handler("configs/system.toml", "configs/workflow.yaml")
            handler = object.__new__(handler_cls)
            captured: dict[str, object] = {}
            handler._read_json = lambda: {"topic": "review TP53 literature", "work_mode": "research_only"}  # type: ignore[attr-defined]
            handler._write_json = lambda payload, status: captured.update({"payload": payload, "status": status})  # type: ignore[attr-defined]

            handler._create_preview("configs/system.toml")  # type: ignore[attr-defined]

        self.assertEqual(int(captured["status"]), 200)
        payload = captured["payload"]
        self.assertEqual(payload, expected)
        preview_call.assert_called_once()

    def test_cli_non_interactive_research_paper_does_not_prompt(self) -> None:
        from bioagent import cli

        class _FakeAdapter:
            def run(self, *args, **kwargs):
                return {"state": type("State", (), {"output_dir": "/tmp/godsgate-preview-test"})(), "paper_outputs": {}}

        class _FakePipeline:
            settings = Settings()

            def agent_adapter(self, *args, **kwargs):
                return _FakeAdapter()

        stdout = io.StringIO()
        with patch("bioagent.cli.AutonomousBioPipeline.from_config", return_value=_FakePipeline()), patch(
            "bioagent.cli.configure_default_pipeline"
        ), patch("bioagent.cli.initialize_workspace"), patch(
            "bioagent.cli.build_run_preview",
            return_value={
                "intent": {},
                "clarifications": ["Which organism?"],
                "plan": {"execution_mode": "literature_only", "will_run": ["literature retrieval"], "galaxy_gated": [], "blocked": []},
                "capability": {},
                "confirm_required": True,
            },
        ), patch("builtins.input", side_effect=AssertionError("input should not be called")), patch(
            "sys.argv",
            ["bioagent", "research-paper", "TP53", "--non-interactive"],
        ), contextlib.redirect_stdout(stdout):
            cli.main()

        self.assertIn("Pre-run preview", stdout.getvalue())


@contextlib.contextmanager
def _patched_preview_boundaries(
    *,
    decision: dict[str, object],
    capability: dict[str, object],
    topic: str = "query",
):
    profile = {
        "work_mode": "research_and_pipeline",
        "pipeline_mode": "auto",
        "primary_output": "paper",
        "subject_type": "sequence",
        "scientific_goal": "general_genomics",
        "organism_or_context": None,
        "needs_followup": False,
        "questions": [],
    }
    if topic == "TP53":
        profile["subject_type"] = "gene_symbol"
    with patch("bioagent.research.run_preview.build_intent_profile", return_value=profile), patch(
        "bioagent.research.run_preview.build_research_plan",
        return_value=object(),
    ), patch("bioagent.research.run_preview.decide_execution_mode", return_value=decision), patch(
        "bioagent.research.run_preview.build_capability_status",
        return_value=capability,
    ), patch(
        "bioagent.research.run_preview.build_capability_matrix",
        return_value={"rows": [], "galaxy_auth": {"authenticated": False}},
    ):
        yield


@contextlib.contextmanager
def _cwd(path: Path):
    import os

    old = Path.cwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(old)
if __name__ == "__main__":
    unittest.main()
