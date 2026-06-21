from __future__ import annotations

import unittest

from bioagent.research.execution import PIPELINE_RUN_STATUSES, derive_pipeline_run_status


class PipelineRunStatusTests(unittest.TestCase):
    def test_derive_pipeline_run_status_is_deterministic_and_total(self) -> None:
        cases = [
            (
                {"execution_mode": "galaxy_pipeline", "executable": True},
                [{"id": "j1", "state": "queued"}],
                "PIPELINE_SKIPPED",
            ),
            (
                {"execution_mode": "galaxy_pipeline", "executable": True},
                [{"id": "j1", "state": "ok", "downloaded_outputs": {"result": "/tmp/result.tsv"}}],
                "PIPELINE_EXECUTED",
            ),
            (
                {
                    "execution_mode": "local_pipeline",
                    "executable": True,
                    "execution_contract_status": "executable",
                    "branch": "sequence_pipeline_local",
                },
                [],
                "PIPELINE_EXECUTED",
            ),
            (
                {
                    "execution_mode": "blocked",
                    "needs_pipeline": True,
                    "branch": "nonsequence_pipeline_bulk_rnaseq",
                    "execution_contract_status": "not_executable",
                },
                [],
                "PIPELINE_BLOCKED",
            ),
            (
                {
                    "execution_mode": "galaxy_pipeline",
                    "executable": True,
                    "execution_contract_status": "not_executable",
                },
                [],
                "PIPELINE_BLOCKED",
            ),
            (
                {"execution_mode": "literature_only", "needs_pipeline": False, "branch": "literature_only"},
                [],
                "LITERATURE_ONLY",
            ),
            (
                {
                    "execution_mode": "data_acquisition_pending",
                    "needs_pipeline": True,
                    "branch": "nonsequence_pipeline_bulk_rnaseq",
                    "executable": False,
                },
                None,
                "PIPELINE_SKIPPED",
            ),
        ]

        for decision, galaxy_jobs, expected in cases:
            with self.subTest(expected=expected):
                self.assertEqual(derive_pipeline_run_status(decision, galaxy_jobs), expected)

        self.assertIn(derive_pipeline_run_status({}, None), PIPELINE_RUN_STATUSES)


if __name__ == "__main__":
    unittest.main()
