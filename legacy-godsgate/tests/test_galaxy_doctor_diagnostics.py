from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from bioagent.config import Settings
from bioagent.integrations.galaxy import GalaxyClient
from bioagent.validation import _check_galaxy, _check_galaxy_trusted_execution, _classify_galaxy_probe


class GalaxyDoctorDiagnosticsTests(unittest.TestCase):
    def test_classify_galaxy_probe_reports_separable_failure_modes(self) -> None:
        cases = [
            (
                {"ok": True, "detail": "Galaxy API reachable."},
                {"ok": True, "detail": "Workflow catalog contains 2 workflows.", "workflow_count": 2},
                {"failure_category": "ok", "reachable": True, "catalog_ok": True, "empty_catalog": False},
            ),
            (
                {"ok": True, "detail": "Galaxy API reachable."},
                {"ok": True, "detail": "Workflow catalog contains 0 workflows.", "workflow_count": 0},
                {"failure_category": "empty_catalog", "empty_catalog": True},
            ),
            (
                {"ok": True, "detail": "Galaxy API reachable."},
                {"ok": False, "detail": "Workflow catalog probe failed: unexpected response"},
                {"failure_category": "catalog"},
            ),
            (
                {"ok": True, "detail": "Galaxy API reachable."},
                {"ok": False, "detail": "Workflow catalog probe failed: HTTP 403 Forbidden"},
                {"failure_category": "auth", "auth_ok": False},
            ),
            (
                {"ok": True, "detail": "Galaxy API reachable."},
                {"ok": False, "detail": "Workflow catalog probe failed: [Errno -2] Name or service not known"},
                {"failure_category": "network_dns", "dns_or_network_error": True},
            ),
            (
                {"ok": False, "detail": "Galaxy API probe failed: [Errno -2] Name or service not known"},
                {},
                {"failure_category": "network_dns", "dns_or_network_error": True},
            ),
            (
                {"ok": False, "detail": "Galaxy API probe failed: HTTP 403 Forbidden"},
                {},
                {"failure_category": "auth", "auth_ok": False},
            ),
            (
                {"ok": False, "detail": "Galaxy integration is disabled."},
                {},
                {"failure_category": "disabled"},
            ),
        ]

        for readiness_probe, catalog_probe, expected in cases:
            with self.subTest(expected=expected):
                classified = _classify_galaxy_probe(readiness_probe, catalog_probe)
                for key, value in expected.items():
                    self.assertEqual(classified[key], value)

    def test_trusted_execution_check_warns_for_empty_registries(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            workflow_registry_path = Path(tempdir) / "galaxy_workflows.toml"
            tool_registry_path = Path(tempdir) / "galaxy_tools.toml"
            workflow_registry_path.write_text("[registry]\nversion = 1\n", encoding="utf-8")
            tool_registry_path.write_text("[registry]\nversion = 1\n", encoding="utf-8")
            settings = _settings_with_enabled_base(workflow_registry_path, tool_registry_path)

            checks = _check_galaxy_trusted_execution(settings)

        self.assertEqual(len(checks), 1)
        self.assertEqual(checks[0].name, "galaxy.base.trusted_execution")
        self.assertEqual(checks[0].status, "warning")
        self.assertIn("galaxy-tools promote", checks[0].detail)
        self.assertIn("bulk_rnaseq_count_matrix", checks[0].metadata["uncovered_subtypes"])

    def test_trusted_execution_check_warns_when_tool_registry_file_is_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            workflow_registry_path = Path(tempdir) / "galaxy_workflows.toml"
            tool_registry_path = Path(tempdir) / "missing_tools.toml"
            workflow_registry_path.write_text("[registry]\nversion = 1\n", encoding="utf-8")
            settings = _settings_with_enabled_base(workflow_registry_path, tool_registry_path)

            checks = _check_galaxy_trusted_execution(settings)

        self.assertEqual(len(checks), 1)
        self.assertEqual(checks[0].name, "galaxy.trusted_execution")
        self.assertEqual(checks[0].status, "warning")
        self.assertIn(str(tool_registry_path), checks[0].detail)

    def test_trusted_execution_check_accepts_trusted_workflow_registry_entry(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            workflow_registry_path = Path(tempdir) / "galaxy_workflows.toml"
            tool_registry_path = Path(tempdir) / "galaxy_tools.toml"
            workflow_registry_path.write_text(_trusted_workflow_registry_toml(), encoding="utf-8")
            tool_registry_path.write_text("[registry]\nversion = 1\n", encoding="utf-8")
            settings = _settings_with_enabled_base(workflow_registry_path, tool_registry_path)

            checks = _check_galaxy_trusted_execution(settings)

        self.assertEqual(len(checks), 1)
        self.assertEqual(checks[0].status, "ok")
        self.assertIn("bulk_rnaseq_count_matrix", checks[0].metadata["covered_subtypes"])
        self.assertEqual(checks[0].metadata["subtype_tiers"]["bulk_rnaseq_count_matrix"], "provenance")

    def test_trusted_execution_check_accepts_tool_only_coverage(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            workflow_registry_path = Path(tempdir) / "galaxy_workflows.toml"
            tool_registry_path = Path(tempdir) / "galaxy_tools.toml"
            workflow_registry_path.write_text("[registry]\nversion = 1\n", encoding="utf-8")
            tool_registry_path.write_text(_trusted_tool_registry_toml(), encoding="utf-8")
            settings = _settings_with_enabled_base(workflow_registry_path, tool_registry_path)

            checks = _check_galaxy_trusted_execution(settings)

        self.assertEqual(checks[0].status, "ok")
        self.assertEqual(checks[0].metadata["coverage_sources"]["bulk_rnaseq_count_matrix"], "tool")

    def test_trusted_execution_check_warns_on_partial_subtype_coverage(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            workflow_registry_path = Path(tempdir) / "galaxy_workflows.toml"
            tool_registry_path = Path(tempdir) / "galaxy_tools.toml"
            workflow_registry_path.write_text(_trusted_workflow_registry_toml(), encoding="utf-8")
            tool_registry_path.write_text("[registry]\nversion = 1\n", encoding="utf-8")
            settings = _settings_with_enabled_base(workflow_registry_path, tool_registry_path)
            settings.galaxy_servers["base"].workflow_mappings["singlecell_count_matrix"] = {"workflow_id": ""}

            checks = _check_galaxy_trusted_execution(settings)

        self.assertEqual(checks[0].status, "warning")
        self.assertIn("bulk_rnaseq_count_matrix", checks[0].metadata["covered_subtypes"])
        self.assertIn("singlecell_count_matrix", checks[0].metadata["uncovered_subtypes"])

    def test_trusted_execution_check_skips_when_galaxy_is_disabled(self) -> None:
        checks = _check_galaxy_trusted_execution(Settings())

        self.assertEqual(len(checks), 1)
        self.assertEqual(checks[0].name, "galaxy.trusted_execution")
        self.assertEqual(checks[0].status, "skipped")

    def test_check_galaxy_warns_when_endpoint_reachable_but_auth_fails(self) -> None:
        settings = Settings()
        settings.galaxy_servers["base"].enabled = True
        settings.galaxy_servers["base"].api_key = "bad-token"
        original_readiness = GalaxyClient.readiness_probe
        original_catalog = GalaxyClient.workflow_catalog_probe
        try:
            GalaxyClient.readiness_probe = lambda self: {  # type: ignore[method-assign]
                "ok": True,
                "provider": "galaxy",
                "detail": "Galaxy API reachable at https://usegalaxy.org (version 26.1).",
                "server_name": "base",
            }
            GalaxyClient.workflow_catalog_probe = lambda self: {  # type: ignore[method-assign]
                "ok": False,
                "detail": "Workflow catalog probe failed: HTTP 401 Unauthorized",
                "workflow_count": 0,
                "server_name": "base",
            }

            checks = _check_galaxy(settings)
        finally:
            GalaxyClient.readiness_probe = original_readiness  # type: ignore[method-assign]
            GalaxyClient.workflow_catalog_probe = original_catalog  # type: ignore[method-assign]

        self.assertEqual(checks[0].name, "galaxy.base")
        self.assertEqual(checks[0].status, "warning")
        self.assertIn("authentication failed", checks[0].detail)
        self.assertTrue(checks[0].metadata["service_reachable"])
        self.assertFalse(checks[0].metadata["authenticated"])


def _settings_with_enabled_base(workflow_registry_path: Path, tool_registry_path: Path) -> Settings:
    settings = Settings()
    settings.galaxy_workflow_registry.workflow_registry_path = str(workflow_registry_path)
    settings.galaxy_tool_registry.tool_registry_path = str(tool_registry_path)
    settings.galaxy_servers["base"].enabled = True
    settings.galaxy_servers["base"].api_key = "token"
    settings.galaxy_servers["base"].workflow_mappings = {
        "bulk_rnaseq_count_matrix": {"workflow_id": ""},
    }
    return settings


def _trusted_workflow_registry_toml() -> str:
    return (
        "[registry]\n"
        "version = 1\n\n"
        "[workflows.bulk_rnaseq_deseq2]\n"
        "server_name = \"base\"\n"
        "workflow_id = \"wf-real-1\"\n"
        "source_type = \"account\"\n"
        "status = \"trusted\"\n"
        "analysis_subtypes = [\"bulk_rnaseq_count_matrix\"]\n"
        "inputs_by = \"step_id\"\n"
        "input_roles = { count_matrix = \"0\", sample_sheet = \"1\" }\n"
        "output_roles = { qc_summary = \"qc_summary\", differential_expression = \"de_results\" }\n"
    )


def _trusted_tool_registry_toml() -> str:
    return (
        "[registry]\n"
        "version = 1\n\n"
        "[tools.iuc_deseq2]\n"
        "server_name = \"base\"\n"
        "tool_id = \"toolshed.g2.bx.psu.edu/repos/iuc/deseq2/deseq2/2.11.40.8\"\n"
        "tool_version = \"2.11.40.8\"\n"
        "status = \"trusted_provenance\"\n"
        "analysis_subtypes = [\"bulk_rnaseq_count_matrix\"]\n"
        "input_roles = { count_matrix = \"count_matrix\", sample_sheet = \"sample_sheet\" }\n"
        "output_roles = { differential_expression = \"differential_expression\" }\n"
        "source_id = \"iuc_deseq2\"\n"
    )


if __name__ == "__main__":
    unittest.main()
