from __future__ import annotations

import json
import tempfile
import unittest
from unittest.mock import patch

from bioagent.config import GalaxyServerSettings, GalaxySettings, Settings
from bioagent.integrations.galaxy import GalaxyClient, GalaxyService


class GalaxyIntegrationTests(unittest.TestCase):
    def test_readiness_probe_reports_missing_api_key(self) -> None:
        probe = GalaxyClient(GalaxySettings(enabled=True, api_key="")).readiness_probe()
        self.assertFalse(probe["ok"])
        self.assertEqual(probe["provider"], "galaxy")

    def test_submit_job_records_expected_metadata(self) -> None:
        client = GalaxyClient(GalaxyServerSettings(enabled=True, api_key="token"))

        with tempfile.TemporaryDirectory() as tempdir:
            with patch.object(client._backend, "tool_exists", return_value=True), patch.object(client._backend, "create_history", return_value={"id": "hist-1"}), patch.object(
                client._backend,
                "run_tool",
                return_value={"jobs": [{"id": "job-1", "state": "queued"}], "outputs": [{"id": "dataset-1"}]},
            ):
                handle = client.submit_job(job_type="blastp", inputs={"query": "TP53"}, output_dir=tempdir)
            self.assertEqual(handle.history_id, "hist-1")
            self.assertEqual(handle.job_id, "job-1")
            self.assertEqual(handle.state, "queued")
            self.assertTrue(str(handle.output_path).endswith(".json"))

    def test_service_resolves_requested_profile(self) -> None:
        settings = Settings()
        settings.galaxy_servers["microbiology"].enabled = True
        settings.galaxy_servers["microbiology"].api_key = "token"
        service = GalaxyService(settings)

        server_name, client = service.client_for(requested="microbiology")

        self.assertEqual(server_name, "microbiology")
        self.assertEqual(client.settings.url, "https://microbiology.usegalaxy.org")

    def test_workflow_compatibility_uses_workflow_mappings(self) -> None:
        client = GalaxyClient(GalaxyServerSettings(enabled=True, api_key="token", workflow_mappings={"bulk_rnaseq_count_matrix": {"workflow_id": "wf-1"}}))

        with patch.object(client._backend, "workflow_exists", return_value=True):
            compatibility = client.check_workflow_compatibility("bulk_rnaseq_count_matrix")

        self.assertTrue(compatibility["ok"])
        self.assertEqual(compatibility["workflow_id"], "wf-1")

    def test_discover_workflow_candidates_normalizes_summary_and_details(self) -> None:
        client = GalaxyClient(GalaxyServerSettings(enabled=True, api_key="token", workflow_mappings={"bulk_rnaseq_count_matrix": {"workflow_id": "wf-1"}}))

        with patch.object(client._backend, "list_workflows", return_value=[{"id": "wf-1", "name": "Bulk RNA-seq"}]), patch.object(
            client._backend,
            "show_workflow",
            return_value={
                "id": "wf-1",
                "name": "Bulk RNA-seq",
                "owner": "galaxy",
                "annotation": "DESeq count matrix workflow",
                "published": True,
                "importable": True,
                "steps": {
                    "0": {"type": "data_input", "label": "count matrix"},
                    "1": {"type": "data_input", "label": "sample sheet"},
                    "2": {"type": "tool"},
                },
            },
        ):
            candidates = client.discover_workflow_candidates("bulk_rnaseq_count_matrix")

        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["id"], "wf-1")
        self.assertIn("count matrix", candidates[0]["input_labels"])
        self.assertEqual(candidates[0]["step_count"], 3)


if __name__ == "__main__":
    unittest.main()
