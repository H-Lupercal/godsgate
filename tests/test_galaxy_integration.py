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


if __name__ == "__main__":
    unittest.main()
