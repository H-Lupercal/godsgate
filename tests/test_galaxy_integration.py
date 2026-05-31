from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bioagent.config import GalaxyServerSettings, GalaxySettings, Settings
from bioagent.integrations.galaxy import GalaxyClient, GalaxyIntegrationError, GalaxyService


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

    def test_service_rejects_non_base_requested_profile(self) -> None:
        settings = Settings()
        service = GalaxyService(settings)

        with self.assertRaises(GalaxyIntegrationError):
            service.client_for(requested="microbiology")

    def test_service_routes_planner_selected_profile_to_base_server(self) -> None:
        settings = Settings()
        settings.galaxy_servers["base"].enabled = True
        settings.galaxy_servers["base"].api_key = "token"
        service = GalaxyService(settings)

        server_name, client = service.client_for(planner_selected="microbiology")

        self.assertEqual(server_name, "base")
        self.assertEqual(client.settings.url, "https://usegalaxy.org")

    def test_workflow_compatibility_uses_workflow_mappings(self) -> None:
        client = GalaxyClient(GalaxyServerSettings(enabled=True, api_key="token", workflow_mappings={"bulk_rnaseq_count_matrix": {"workflow_id": "wf-1"}}))

        with patch.object(client._backend, "workflow_exists", return_value=True):
            compatibility = client.check_workflow_compatibility("bulk_rnaseq_count_matrix")

        self.assertTrue(compatibility["ok"])
        self.assertEqual(compatibility["workflow_id"], "wf-1")

    def test_workflow_compatibility_rejects_placeholder_workflow_ids(self) -> None:
        client = GalaxyClient(
            GalaxyServerSettings(
                enabled=True,
                api_key="token",
                workflow_mappings={"bulk_rnaseq_count_matrix": {"workflow_id": "bulk_rnaseq_count_matrix"}},
            )
        )

        compatibility = client.check_workflow_compatibility("bulk_rnaseq_count_matrix")

        self.assertFalse(compatibility["ok"])
        self.assertIn("No Galaxy workflow mapping is configured", compatibility["reason"])

    def test_legacy_galaxy_config_preserves_default_workflow_mappings_on_base_server(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            config_path = Path(tempdir) / "system.toml"
            config_path.write_text(
                "[galaxy]\n"
                "enabled = true\n"
                "base_url = \"https://usegalaxy.org\"\n"
                "api_key = \"token\"\n",
                encoding="utf-8",
            )

            settings = Settings.load(config_path)

        self.assertIn("bulk_rnaseq_count_matrix", settings.galaxy_servers["base"].workflow_mappings)
        self.assertEqual(settings.galaxy_servers["base"].workflow_mappings["bulk_rnaseq_count_matrix"]["workflow_id"], "")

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

    def test_discover_workflow_candidates_includes_published_importable_workflows(self) -> None:
        client = GalaxyClient(GalaxyServerSettings(enabled=True, api_key="token", workflow_mappings={"bulk_rnaseq_count_matrix": {"workflow_id": ""}}))

        with patch.object(client._backend, "list_workflows", return_value=[]), patch.object(
            client._backend,
            "list_published_workflows",
            return_value=[{"id": "published-wf", "name": "Published bulk RNA-seq", "published": True, "importable": True}],
        ), patch.object(
            client._backend,
            "show_workflow",
            return_value={
                "id": "published-wf",
                "name": "Published bulk RNA-seq",
                "owner": "galaxy",
                "annotation": "bulk RNA-seq count matrix differential expression qc summary",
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
        self.assertEqual(candidates[0]["id"], "published-wf")
        self.assertTrue(candidates[0]["requires_import"])
        self.assertEqual(candidates[0]["source"], "published")

    def test_discover_workflow_candidates_prefilters_published_summaries_before_fetching_details(self) -> None:
        client = GalaxyClient(
            GalaxyServerSettings(
                enabled=True,
                api_key="token",
                workflow_mappings={
                    "bulk_rnaseq_count_matrix": {
                        "workflow_id": "",
                        "selection_keywords": ["bulk rna-seq", "count matrix", "deseq"],
                    }
                },
            )
        )
        published = [
            {"id": f"irrelevant-{index}", "name": f"Unrelated proteomics workflow {index}", "published": True, "importable": True}
            for index in range(40)
        ]
        published.append({"id": "relevant-wf", "name": "Bulk RNA-seq DESeq count matrix", "published": True, "importable": True})

        with patch.object(client._backend, "list_workflows", return_value=[]), patch.object(client._backend, "list_published_workflows", return_value=published), patch.object(
            client._backend,
            "show_workflow",
            return_value={
                "id": "relevant-wf",
                "name": "Bulk RNA-seq DESeq count matrix",
                "annotation": "differential expression count matrix",
                "published": True,
                "importable": True,
                "steps": {"0": {"type": "data_input", "label": "count matrix"}, "1": {"type": "data_input", "label": "sample sheet"}},
            },
        ) as show_workflow:
            candidates = client.discover_workflow_candidates("bulk_rnaseq_count_matrix")

        self.assertEqual([item["id"] for item in candidates], ["relevant-wf"])
        show_workflow.assert_called_once_with("relevant-wf")

    def test_submit_workflow_run_imports_selected_published_workflow_when_fallback_mapping_is_invalid(self) -> None:
        client = GalaxyClient(
            GalaxyServerSettings(
                enabled=True,
                api_key="token",
                workflow_mappings={
                    "bulk_rnaseq_count_matrix": {
                        "workflow_id": "bulk_rnaseq_count_matrix",
                        "input_roles": {"count_matrix": "count_matrix", "sample_sheet": "sample_sheet"},
                        "output_roles": {"qc_summary": "qc_summary"},
                    }
                },
            )
        )

        with tempfile.TemporaryDirectory() as tempdir:
            count_matrix = Path(tempdir) / "counts.tsv"
            sample_sheet = Path(tempdir) / "samples.tsv"
            count_matrix.write_text("gene\ts1\nA\t1\n", encoding="utf-8")
            sample_sheet.write_text("sample\tcondition\ns1\tcontrol\n", encoding="utf-8")

            with patch.object(client._backend, "workflow_exists", side_effect=lambda workflow_id: workflow_id == "imported-wf"), patch.object(
                client._backend,
                "import_workflow",
                return_value={"id": "imported-wf", "url": "/api/workflows/imported-wf"},
            ), patch.object(client._backend, "create_history", return_value={"id": "hist-1"}), patch.object(
                client._backend,
                "upload_file",
                side_effect=[{"outputs": [{"id": "hda-counts"}]}, {"outputs": [{"id": "hda-samples"}]}],
            ), patch.object(
                client._backend,
                "invoke_workflow",
                return_value={"id": "inv-1", "state": "new", "jobs": [{"id": "job-1"}]},
            ) as invoke:
                handle = client.submit_workflow_run(
                    analysis_type="bulk_rnaseq_count_matrix",
                    input_paths={"count_matrix": count_matrix, "sample_sheet": sample_sheet},
                    output_dir=tempdir,
                    workflow_resolution={
                        "selection_mode": "hermes_selected",
                        "selected_workflow_id": "published-wf",
                        "selected_candidate": {"requires_import": True, "importable": True},
                        "input_role_mapping": {"count_matrix": "0", "sample_sheet": "1"},
                        "output_role_mapping": {"qc_summary": "qc_summary"},
                    },
                )

        self.assertEqual(handle.workflow_id, "imported-wf")
        self.assertEqual(handle.invocation_id, "inv-1")
        self.assertEqual(handle.metadata["workflow_import"]["source_workflow_id"], "published-wf")
        invoke.assert_called_once()
        _, _, uploaded_inputs, _ = invoke.call_args.args
        self.assertEqual(uploaded_inputs, {"0": {"src": "hda", "id": "hda-counts"}, "1": {"src": "hda", "id": "hda-samples"}})

    def test_submit_workflow_run_passes_inputs_by_to_galaxy_backend(self) -> None:
        client = GalaxyClient(
            GalaxyServerSettings(
                enabled=True,
                api_key="token",
                workflow_mappings={
                    "bulk_rnaseq_count_matrix": {
                        "workflow_id": "wf-1",
                        "input_roles": {"count_matrix": "count matrix", "sample_sheet": "sample sheet"},
                    }
                },
            )
        )

        with tempfile.TemporaryDirectory() as tempdir:
            count_matrix = Path(tempdir) / "counts.tsv"
            sample_sheet = Path(tempdir) / "samples.tsv"
            count_matrix.write_text("gene\ts1\nA\t1\n", encoding="utf-8")
            sample_sheet.write_text("sample\tcondition\ns1\tcontrol\n", encoding="utf-8")

            with patch.object(client._backend, "workflow_exists", return_value=True), patch.object(client._backend, "create_history", return_value={"id": "hist-1"}), patch.object(
                client._backend,
                "upload_file",
                side_effect=[{"outputs": [{"id": "hda-counts"}]}, {"outputs": [{"id": "hda-samples"}]}],
            ), patch.object(
                client._backend,
                "invoke_workflow",
                return_value={"id": "inv-1", "state": "new", "jobs": [{"id": "job-1"}]},
            ) as invoke:
                handle = client.submit_workflow_run(
                    analysis_type="bulk_rnaseq_count_matrix",
                    input_paths={"count_matrix": count_matrix, "sample_sheet": sample_sheet},
                    output_dir=tempdir,
                    workflow_resolution={
                        "selection_mode": "registry_trusted",
                        "selected_workflow_id": "wf-1",
                        "input_role_mapping": {"count_matrix": "count matrix", "sample_sheet": "sample sheet"},
                        "inputs_by": "name",
                    },
                )

        self.assertEqual(handle.invocation_id, "inv-1")
        self.assertEqual(invoke.call_args.kwargs["inputs_by"], "name")

    def test_wait_for_completion_polls_invocation_until_terminal_ok(self) -> None:
        client = GalaxyClient(GalaxyServerSettings(enabled=True, api_key="token", poll_interval_seconds=0, workflow_timeout_seconds=5))
        from bioagent.integrations.galaxy import GalaxyJobHandle

        job_handle = GalaxyJobHandle(
            history_id="hist-1",
            job_id="job-1",
            tool_id="",
            state="new",
            host="https://usegalaxy.org",
            server_name="base",
            invocation_id="inv-1",
            workflow_id="wf-1",
        )

        with patch.object(client._backend, "show_invocation", side_effect=[{"state": "running"}, {"state": "ok"}]) as show_invocation:
            completed = client.wait_for_completion(job_handle)

        self.assertEqual(completed.state, "ok")
        self.assertEqual(show_invocation.call_count, 2)

    def test_wait_for_completion_raises_before_output_download_on_failed_invocation(self) -> None:
        client = GalaxyClient(GalaxyServerSettings(enabled=True, api_key="token", poll_interval_seconds=0, workflow_timeout_seconds=5))
        from bioagent.integrations.galaxy import GalaxyJobHandle

        job_handle = GalaxyJobHandle(
            history_id="hist-1",
            job_id="job-1",
            tool_id="",
            state="new",
            host="https://usegalaxy.org",
            server_name="base",
            invocation_id="inv-1",
            workflow_id="wf-1",
        )

        with patch.object(client._backend, "show_invocation", return_value={"state": "failed"}):
            with self.assertRaises(GalaxyIntegrationError):
                client.wait_for_completion(job_handle)

    def test_settings_load_applies_galaxy_base_api_key_env_override(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            config_path = Path(tempdir) / "system.toml"
            config_path.write_text(
                "[galaxy_servers.base]\n"
                "enabled = true\n"
                "url = \"https://usegalaxy.org\"\n"
                "api_key = \"\"\n",
                encoding="utf-8",
            )
            original = os.environ.get("GODSGATE_GALAXY_BASE_API_KEY")
            os.environ["GODSGATE_GALAXY_BASE_API_KEY"] = "env-token"
            try:
                settings = Settings.load(config_path)
            finally:
                if original is None:
                    os.environ.pop("GODSGATE_GALAXY_BASE_API_KEY", None)
                else:
                    os.environ["GODSGATE_GALAXY_BASE_API_KEY"] = original

        self.assertEqual(settings.galaxy_servers["base"].api_key, "env-token")
        self.assertEqual(settings.galaxy.api_key, "env-token")


if __name__ == "__main__":
    unittest.main()
