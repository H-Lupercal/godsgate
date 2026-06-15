from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import json
import subprocess
import tempfile
import unittest

from bioagent.config import BlastSettings
import bioagent.integrations.blast as blast_module
from bioagent.integrations.blast import BlastController
from bioagent.models import BlastHit, SequenceRecord, SequenceType
from bioagent.pipeline.homology import HomologySearchEngine
from bioagent.pipeline.state import StateStore
from bioagent.workflow.executor import WorkflowContext, WorkflowExecutor
from bioagent.workflow.schema import RelaxedHitPolicy


class HomologyTimeoutTests(unittest.TestCase):
    def test_remote_timeout_is_converted_to_typed_error_with_command_and_budget(self) -> None:
        controller = BlastController(BlastSettings(remote_mode="always", remote_timeout_seconds=900))
        original_which = blast_module.shutil.which
        original_run = blast_module.subprocess.run
        try:
            blast_module.shutil.which = lambda binary: f"/tmp/{binary}" if binary == "blastn" else None  # type: ignore[assignment]

            def fake_run(command, *, check, capture_output, text, timeout=None):
                raise subprocess.TimeoutExpired(command, timeout)

            blast_module.subprocess.run = fake_run  # type: ignore[assignment]

            with self.assertRaises(blast_module.BlastRemoteTimeoutError) as raised:
                controller.run("ACGTACGTACGTACGT", "blastn", "nt", timeout_override=5)
        finally:
            blast_module.shutil.which = original_which  # type: ignore[assignment]
            blast_module.subprocess.run = original_run  # type: ignore[assignment]

        self.assertEqual(raised.exception.timeout_seconds, 5)
        self.assertIn("-remote", raised.exception.command)
        self.assertIn("blastn", raised.exception.command[0])

    def test_local_timeout_is_not_converted_to_remote_timeout(self) -> None:
        with tempfile.TemporaryDirectory(prefix="godsgate-local-timeout-") as tempdir:
            root = Path(tempdir)
            (root / "tiny.nin").write_text("", encoding="utf-8")
            (root / "tiny.nsq").write_text("", encoding="utf-8")
            controller = BlastController(BlastSettings(database_root=tempdir, remote_mode="never"))
            original_which = blast_module.shutil.which
            original_run = blast_module.subprocess.run
            try:
                blast_module.shutil.which = lambda binary: f"/tmp/{binary}" if binary == "blastn" else None  # type: ignore[assignment]

                def fake_run(command, *, check, capture_output, text, timeout=None):
                    raise subprocess.TimeoutExpired(command, timeout)

                blast_module.subprocess.run = fake_run  # type: ignore[assignment]

                with self.assertRaises(subprocess.TimeoutExpired):
                    controller.run("ACGTACGTACGTACGT", "blastn", "tiny", timeout_override=5)
            finally:
                blast_module.shutil.which = original_which  # type: ignore[assignment]
                blast_module.subprocess.run = original_run  # type: ignore[assignment]

    def test_search_plan_classifies_all_remote_timeouts(self) -> None:
        engine = HomologySearchEngine(BlastSettings(parallel_variants=False))
        engine.controller = _TimeoutController()

        result = engine.search_plan(
            [
                {"program": "blastp", "database": "nr", "query_sequence": "MKTAYIAKQ"},
                {"program": "tblastn", "database": "nt", "query_sequence": "MKTAYIAKQ"},
            ],
            RelaxedHitPolicy(),
        )

        self.assertEqual(result["status"], "remote_timeout")
        self.assertTrue(result["timed_out"])
        self.assertEqual(result["error_kinds"], {"blastp": "remote_timeout", "tblastn": "remote_timeout"})
        self.assertTrue(all(entry["command"] for entry in result["search_provenance"]))
        self.assertTrue(all(entry["error_kind"] == "remote_timeout" for entry in result["search_provenance"]))

    def test_search_plan_reports_ok_when_timeout_is_partial_and_hits_exist(self) -> None:
        engine = HomologySearchEngine(BlastSettings(parallel_variants=False))
        engine.controller = _MixedController()

        result = engine.search_plan(
            [
                {"program": "blastp", "database": "nr", "query_sequence": "MKTAYIAKQ"},
                {"program": "tblastn", "database": "nt", "query_sequence": "MKTAYIAKQ"},
            ],
            RelaxedHitPolicy(),
        )

        self.assertEqual(result["status"], "ok")
        self.assertTrue(result["timed_out"])
        self.assertEqual(len(result["hits"]), 1)
        self.assertEqual(result["error_kinds"], {"tblastn": "remote_timeout"})

    def test_search_plan_keeps_clean_zero_hit_run_ok(self) -> None:
        engine = HomologySearchEngine(BlastSettings(parallel_variants=False))
        engine.controller = _ZeroHitController()

        result = engine.search_plan(
            [{"program": "blastp", "database": "nr", "query_sequence": "MKTAYIAKQ"}],
            RelaxedHitPolicy(),
        )

        self.assertEqual(result["status"], "ok")
        self.assertFalse(result["timed_out"])
        self.assertEqual(result["error_kinds"], {})

    def test_describe_command_reports_remote_command_without_running(self) -> None:
        controller = BlastController(BlastSettings(remote_mode="fallback"))
        original_which = blast_module.shutil.which
        try:
            blast_module.shutil.which = lambda binary: f"/tmp/{binary}" if binary == "blastn" else None  # type: ignore[assignment]

            command = controller.describe_command("blastn", "nt", sequence="ACGTACGTACGTACGT")
        finally:
            blast_module.shutil.which = original_which  # type: ignore[assignment]

        self.assertEqual(command[0], "blastn")
        self.assertIn("-remote", command)

    def test_executor_writes_homology_plan_and_timeout_event(self) -> None:
        with tempfile.TemporaryDirectory(prefix="godsgate-homology-executor-") as tempdir:
            state_store = StateStore("NP_000508.1", tempdir)
            workflow = SimpleNamespace(
                homology=SimpleNamespace(
                    plan_by_sequence_type={"PROTEIN": ["blastp"]},
                    databases={"blastp": "nr"},
                    relaxed_filters=RelaxedHitPolicy(),
                )
            )
            pipeline = SimpleNamespace(
                settings=SimpleNamespace(blast=SimpleNamespace(homology_remote_timeout_seconds=7, nr_database="nr", nt_database="nt")),
                homology=SimpleNamespace(controller=_TimeoutController()),
                ensure_homology_plan_ready=lambda plan: None,
            )
            pipeline.homology.search_plan = lambda plan, relaxed_filters: {
                "plan": plan,
                "hits_by_program": {},
                "raw_hits": [],
                "hits": [],
                "relaxed_hits": [],
                "errors": {"blastp": "Remote BLAST timed out after 7s: blastp -remote"},
                "error_kinds": {"blastp": "remote_timeout"},
                "search_provenance": [],
                "status": "remote_timeout",
                "timed_out": True,
            }
            context = WorkflowContext(
                raw_input="NP_000508.1",
                agent_name="hermes",
                workflow=workflow,
                state_store=state_store,
                record=SequenceRecord(
                    identifier="NP_000508.1",
                    sequence="MKTAYIAKQ",
                    sequence_type=SequenceType.PROTEIN,
                ),
            )
            executor = WorkflowExecutor(pipeline=pipeline, workflow=workflow, agent_name="hermes")

            result = executor._step_homology_search(context)

            plan_path = Path(state_store.state.output_dir) / "analysis" / "homology_plan.json"
            state_path = Path(state_store.state.output_dir) / "state.json"
            events = [
                json.loads(line)["event"]
                for line in (Path(state_store.state.output_dir) / "events.jsonl").read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(result["homology_status"], "remote_timeout")
            self.assertTrue(plan_path.is_file())
            self.assertTrue(state_path.is_file())
            self.assertEqual(json.loads(plan_path.read_text(encoding="utf-8"))[0]["remote_timeout_seconds"], 7)
            self.assertLess(events.index("homology_search_plan"), events.index("homology_search_timeout"))
            self.assertEqual(state_store.state.context["homology_status"], "remote_timeout")


class _TimeoutController:
    def run(self, query_sequence: str, program: str, database_name: str, *, timeout_override: int | None = None) -> list[BlastHit]:
        raise blast_module.BlastRemoteTimeoutError([program, "-db", database_name, "-remote"], int(timeout_override or 0))

    def resolve_backend(self, database_name: str) -> dict[str, object]:
        return {"backend": "ncbi_remote_blast", "database": database_name, "database_publication_ready": False}

    def describe_command(self, program: str, database_name: str, *, sequence: str = "QUERY") -> list[str]:
        return [program, "-db", database_name, "-remote"]


class _MixedController(_TimeoutController):
    def run(self, query_sequence: str, program: str, database_name: str, *, timeout_override: int | None = None) -> list[BlastHit]:
        if program == "tblastn":
            raise blast_module.BlastRemoteTimeoutError([program, "-db", database_name, "-remote"], int(timeout_override or 0))
        return [
            BlastHit(
                accession="NP_001",
                description="remote protein hit",
                organism="Example organism",
                identity=95.0,
                coverage=90.0,
                evalue=1e-40,
                bitscore=200.0,
                source_program=program,
                annotations={"execution_backend": "ncbi_remote_blast", "remote": True},
            )
        ]


class _ZeroHitController(_TimeoutController):
    def run(self, query_sequence: str, program: str, database_name: str, *, timeout_override: int | None = None) -> list[BlastHit]:
        return []
