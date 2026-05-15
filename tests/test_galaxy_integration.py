from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bioagent.config import GalaxySettings
from bioagent.integrations.galaxy import GalaxyClient


class GalaxyIntegrationTests(unittest.TestCase):
    def test_readiness_probe_reports_missing_api_key(self) -> None:
        probe = GalaxyClient(GalaxySettings(enabled=True, api_key="")).readiness_probe()
        self.assertFalse(probe["ok"])
        self.assertEqual(probe["provider"], "galaxy")

    def test_submit_job_records_expected_metadata(self) -> None:
        client = GalaxyClient(GalaxySettings(enabled=True, api_key="token"))

        def fake_request(path: str, *, method: str = "GET", payload=None):
            if path == "/api/histories" and method == "POST":
                return {"id": "hist-1"}
            if path == "/api/tools" and method == "POST":
                return {"jobs": [{"id": "job-1", "state": "queued"}], "outputs": [{"id": "dataset-1"}]}
            raise AssertionError(path)

        with tempfile.TemporaryDirectory() as tempdir:
            with patch.object(client, "_request_json", side_effect=fake_request):
                handle = client.submit_job(job_type="blastp", inputs={"query": "TP53"}, output_dir=tempdir)
            self.assertEqual(handle.history_id, "hist-1")
            self.assertEqual(handle.job_id, "job-1")
            self.assertEqual(handle.state, "queued")
            self.assertTrue(str(handle.output_path).endswith(".json"))


if __name__ == "__main__":
    unittest.main()
