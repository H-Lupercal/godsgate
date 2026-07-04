from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from bioagent.config import Settings
from bioagent.controller import AutonomousBioPipeline
from bioagent.galaxy_capabilities import GalaxyExecutionPlan, execute_trusted_galaxy_route
from bioagent.integrations.galaxy import GalaxyIntegrationError, GalaxyJobHandle


class _FakeTrustedGalaxyService:
    def __init__(self, *, probe: dict[str, object] | None = None, final_state: str = "ok") -> None:
        self.probe = probe or {
            "server_name": "base",
            "service_reachable": True,
            "authenticated": True,
            "status_code": None,
            "blocker": None,
            "detail": "Authenticated as test@example.org.",
        }
        self.final_state = final_state
        self.submitted_tool: dict[str, object] = {}

    def client_for(self):
        return "base", self

    def authenticated_probe(self, *, timeout: float = 10.0) -> dict[str, object]:
        return dict(self.probe)

    def submit_tool_run(self, **kwargs):
        self.submitted_tool = dict(kwargs)
        return GalaxyJobHandle(
            history_id="hist-1",
            job_id="job-1",
            tool_id=str(kwargs["tool_id"]),
            state="queued",
            host="https://usegalaxy.org",
            server_name="base",
            output_path=str(Path(kwargs["output_dir"]) / "tool_deseq2_job-1.json"),
            metadata={"execution_kind": "tool", "request": kwargs},
        )

    def wait_for_completion(self, handle: GalaxyJobHandle) -> GalaxyJobHandle:
        handle.state = self.final_state
        if self.final_state == "raise-error":
            raise GalaxyIntegrationError("Galaxy workflow did not complete successfully; terminal state was 'error'.")
        return handle

    def collect_tool_outputs(self, handle: GalaxyJobHandle, **kwargs) -> dict[str, str]:
        destination = Path(kwargs["destination_dir"])
        destination.mkdir(parents=True, exist_ok=True)
        de_path = destination / "differential_expression.json"
        de_path.write_text(
            json.dumps(
                {
                    "contrasts": [
                        {
                            "name": "stress_vs_control",
                            "top_genes": [{"gene_id": "GeneA", "log2_fold_change": 1.5}],
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )
        return {"differential_expression": str(de_path)}


class TrustedGalaxyExecutionTests(unittest.TestCase):
    def test_trusted_deseq2_route_completes_and_writes_normalized_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            counts = root / "counts.tsv"
            samples = root / "samples.tsv"
            counts.write_text("gene_id\tcontrol_1\tstress_1\nGeneA\t10\t20\n", encoding="utf-8")
            samples.write_text("sample_id\tcondition\ncontrol_1\tcontrol\nstress_1\tstress\n", encoding="utf-8")
            plan = _trusted_deseq2_plan()

            result = execute_trusted_galaxy_route(
                plan,
                _FakeTrustedGalaxyService(),
                inputs={"count_matrix": str(counts), "sample_sheet": str(samples)},
                download_dir=root / "run",
            )

            self.assertEqual(result["status"], "completed")
            self.assertIsNone(result["blocker"])
            self.assertTrue(Path(result["normalized"]["differential_expression"]).is_file())
            self.assertTrue(Path(result["galaxy_jobs_path"]).is_file())
            jobs = json.loads(Path(result["galaxy_jobs_path"]).read_text(encoding="utf-8"))
            self.assertEqual(jobs[0]["state"], "ok")
            self.assertEqual(jobs[0]["downloaded_outputs"], result["outputs"])

    def test_unauthenticated_probe_blocks_without_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            download_dir = root / "run"
            result = execute_trusted_galaxy_route(
                _trusted_deseq2_plan(),
                _FakeTrustedGalaxyService(
                    probe={
                        "server_name": "base",
                        "service_reachable": True,
                        "authenticated": False,
                        "status_code": None,
                        "blocker": "api_key_missing",
                        "detail": "Galaxy API key is not configured.",
                    }
                ),
                inputs={"count_matrix": str(root / "counts.tsv"), "sample_sheet": str(root / "samples.tsv")},
                download_dir=download_dir,
            )

            self.assertEqual(result["status"], "blocked")
            self.assertEqual(result["blocker"], "api_key_missing")
            self.assertEqual(result["outputs"], {})
            self.assertFalse(download_dir.exists())

    def test_job_failure_blocks_with_terminal_state(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            result = execute_trusted_galaxy_route(
                _trusted_deseq2_plan(),
                _FakeTrustedGalaxyService(final_state="error"),
                inputs={"count_matrix": str(root / "counts.tsv"), "sample_sheet": str(root / "samples.tsv")},
                download_dir=root / "run",
            )

            self.assertEqual(result["status"], "blocked")
            self.assertEqual(result["blocker"], "error")
            self.assertEqual(result["outputs"], {})
            self.assertFalse((root / "run" / "galaxy_outputs" / "differential_expression.json").exists())

    def test_non_deseq2_trusted_tool_remains_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            plan = _trusted_deseq2_plan().to_dict()
            plan["capability_id"] = "toolshed.g2.bx.psu.edu/repos/iuc/edger/edger/1.0.0"
            plan["metadata"] = {**dict(plan["metadata"]), "tool_template": "edger"}

            result = execute_trusted_galaxy_route(
                plan,
                _FakeTrustedGalaxyService(),
                inputs={},
                download_dir=Path(tempdir) / "run",
            )

            self.assertEqual(result["status"], "blocked")
            self.assertEqual(result["blocker"], "no_trusted_route")
            self.assertEqual(result["outputs"], {})

    def test_controller_exposes_trusted_galaxy_route(self) -> None:
        pipeline = AutonomousBioPipeline(Settings())
        service = _FakeTrustedGalaxyService()
        pipeline.galaxy = service  # type: ignore[assignment]

        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            counts = root / "counts.tsv"
            samples = root / "samples.tsv"
            counts.write_text("gene_id\tcontrol_1\tstress_1\nGeneA\t10\t20\n", encoding="utf-8")
            samples.write_text("sample_id\tcondition\ncontrol_1\tcontrol\nstress_1\tstress\n", encoding="utf-8")
            result = pipeline.execute_trusted_galaxy_route(
                _trusted_deseq2_plan(),
                inputs={"count_matrix": str(counts), "sample_sheet": str(samples)},
                download_dir=root / "run",
            )

        self.assertEqual(result["status"], "completed")
        self.assertEqual(service.submitted_tool["tool_id"], "toolshed.g2.bx.psu.edu/repos/iuc/deseq2/deseq2/2.11.40.8")


def _trusted_deseq2_plan() -> GalaxyExecutionPlan:
    return GalaxyExecutionPlan(
        execution_kind="tool",
        capability_id="toolshed.g2.bx.psu.edu/repos/iuc/deseq2/deseq2/2.11.40.8",
        input_bindings={"count_matrix": "count_matrix", "sample_sheet": "sample_sheet"},
        parameter_bindings={"contrast": "stress_vs_control"},
        output_expectations={"differential_expression": "differential_expression"},
        auto_run_eligible=True,
        metadata={
            "tool_template": "deseq2",
            "trust_tier": "trusted_validated",
            "registry_id": "iuc_deseq2",
            "source_id": "iuc_deseq2",
        },
    )


if __name__ == "__main__":
    unittest.main()
