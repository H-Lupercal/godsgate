from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from bioagent.config import Settings
from bioagent.validation import _check_galaxy_trusted_workflows, _classify_galaxy_probe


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

    def test_trusted_workflow_check_warns_for_empty_registry(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            registry_path = Path(tempdir) / "galaxy_workflows.toml"
            registry_path.write_text("[registry]\nversion = 1\n", encoding="utf-8")
            settings = _settings_with_enabled_base(registry_path)

            checks = _check_galaxy_trusted_workflows(settings)

        self.assertEqual(len(checks), 1)
        self.assertEqual(checks[0].name, "galaxy.base.trusted_workflows")
        self.assertEqual(checks[0].status, "warning")
        self.assertIn("galaxy-workflows promote", checks[0].detail)

    def test_trusted_workflow_check_warns_when_registry_file_is_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            registry_path = Path(tempdir) / "missing.toml"
            settings = _settings_with_enabled_base(registry_path)

            checks = _check_galaxy_trusted_workflows(settings)

        self.assertEqual(len(checks), 1)
        self.assertEqual(checks[0].name, "galaxy.trusted_workflows")
        self.assertEqual(checks[0].status, "warning")
        self.assertIn(str(registry_path), checks[0].detail)

    def test_trusted_workflow_check_accepts_trusted_registry_entry(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            registry_path = Path(tempdir) / "galaxy_workflows.toml"
            registry_path.write_text(_trusted_registry_toml(), encoding="utf-8")
            settings = _settings_with_enabled_base(registry_path)

            checks = _check_galaxy_trusted_workflows(settings)

        self.assertEqual(len(checks), 1)
        self.assertEqual(checks[0].status, "ok")
        self.assertIn("bulk_rnaseq_count_matrix", checks[0].metadata["configured_subtypes"])

    def test_trusted_workflow_check_warns_on_partial_subtype_coverage(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            registry_path = Path(tempdir) / "galaxy_workflows.toml"
            registry_path.write_text(_trusted_registry_toml(), encoding="utf-8")
            settings = _settings_with_enabled_base(registry_path)
            settings.galaxy_servers["base"].workflow_mappings["singlecell_count_matrix"] = {"workflow_id": ""}

            checks = _check_galaxy_trusted_workflows(settings)

        self.assertEqual(checks[0].status, "warning")
        self.assertIn("bulk_rnaseq_count_matrix", checks[0].metadata["configured_subtypes"])
        self.assertIn("singlecell_count_matrix", checks[0].metadata["unconfigured_subtypes"])

    def test_trusted_workflow_check_skips_when_galaxy_is_disabled(self) -> None:
        checks = _check_galaxy_trusted_workflows(Settings())

        self.assertEqual(len(checks), 1)
        self.assertEqual(checks[0].name, "galaxy.trusted_workflows")
        self.assertEqual(checks[0].status, "skipped")


def _settings_with_enabled_base(registry_path: Path) -> Settings:
    settings = Settings()
    settings.galaxy_workflow_registry.workflow_registry_path = str(registry_path)
    settings.galaxy_servers["base"].enabled = True
    settings.galaxy_servers["base"].api_key = "token"
    settings.galaxy_servers["base"].workflow_mappings = {
        "bulk_rnaseq_count_matrix": {"workflow_id": ""},
    }
    return settings


def _trusted_registry_toml() -> str:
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


if __name__ == "__main__":
    unittest.main()
