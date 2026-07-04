from __future__ import annotations

import json
import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bioagent.cli import main
from bioagent.config import Settings
from bioagent.galaxy_capabilities.matrix import build_capability_matrix
from bioagent.onboarding import doctor_report


DESEQ2_ID = "toolshed.g2.bx.psu.edu/repos/iuc/deseq2/deseq2/2.11.40.8"
BAKTA_ID = "toolshed.g2.bx.psu.edu/repos/iuc/bakta/bakta/1.9.4+galaxy0"


class CapabilityMatrixTests(unittest.TestCase):
    def test_trusted_registry_entry_without_live_visibility_is_not_runnable(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            settings = _settings_with_catalogs(Path(tempdir), tool_status="trusted_validated")
            client = _FakeGalaxyClient(probe={"service_reachable": True, "authenticated": True, "blocker": None}, visible_tools=set())

            matrix = build_capability_matrix(settings, client=client)

        row = _row(matrix, "bulk_rnaseq_count_matrix", DESEQ2_ID)
        self.assertTrue(row["states"]["trusted_registry_entry"])
        self.assertTrue(row["states"]["planner_template"])
        self.assertFalse(row["states"]["live_visible"])
        self.assertEqual(row["runnable"], "no")
        self.assertEqual(row["blocker"], "live_visible_missing")

    def test_401_probe_blocks_all_galaxy_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            settings = _settings_with_catalogs(Path(tempdir), tool_status="trusted_validated")
            client = _FakeGalaxyClient(
                probe={
                    "service_reachable": True,
                    "authenticated": False,
                    "status_code": 401,
                    "blocker": "auth_required_401",
                },
                visible_tools={DESEQ2_ID},
            )

            matrix = build_capability_matrix(settings, client=client)

        self.assertEqual(matrix["galaxy_auth"]["blocker"], "auth_required_401")
        galaxy_rows = [item for item in matrix["rows"] if item["category"] == "galaxy"]
        self.assertTrue(galaxy_rows)
        self.assertTrue(all(item["runnable"] == "no" for item in galaxy_rows))
        self.assertTrue(all(item["blocker"] == "auth_required_401" for item in galaxy_rows))

    def test_smoke_tested_live_tool_is_runnable(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            settings = _settings_with_catalogs(Path(tempdir), tool_status="trusted_provenance", smoke_tested=True)
            client = _FakeGalaxyClient(probe={"service_reachable": True, "authenticated": True, "blocker": None}, visible_tools={DESEQ2_ID})

            matrix = build_capability_matrix(settings, client=client)

        row = _row(matrix, "bulk_rnaseq_count_matrix", DESEQ2_ID)
        self.assertTrue(row["states"]["end_to_end_smoke_tested"])
        self.assertEqual(row["state"], "end_to_end_smoke_tested")
        self.assertEqual(row["runnable"], "yes")
        self.assertIsNone(row["blocker"])

    def test_annotation_tool_template_is_reported_in_matrix(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            settings = _settings_with_annotation_catalogs(Path(tempdir))
            client = _FakeGalaxyClient(probe={"service_reachable": True, "authenticated": True, "blocker": None}, visible_tools=set())

            matrix = build_capability_matrix(settings, client=client)

        row = _row(matrix, "genome_annotation_prokaryotic", BAKTA_ID)
        self.assertTrue(row["states"]["trusted_registry_entry"])
        self.assertTrue(row["states"]["planner_template"])
        self.assertEqual(row["runnable"], "no")
        self.assertEqual(row["blocker"], "live_visible_missing")

    def test_doctor_report_includes_capability_matrix(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            settings = _settings_with_catalogs(root, tool_status="trusted_validated")
            config_path = root / "system.toml"
            config_path.write_text(_minimal_config(settings), encoding="utf-8")
            workflow_path = root / "workflow.yaml"
            workflow_path.write_text("steps: []\n", encoding="utf-8")

            with patch(
                "bioagent.galaxy_capabilities.matrix.GalaxyClient",
                return_value=_FakeGalaxyClient(
                    probe={"service_reachable": True, "authenticated": True, "blocker": None},
                    visible_tools={DESEQ2_ID},
                ),
            ), patch(
                "bioagent.galaxy_capabilities.matrix.build_capability_status",
                return_value={"alignment": {"configured": True, "ready": True}},
            ):
                report = doctor_report(config_path, workflow_path=workflow_path)

        self.assertIn("capability_matrix", report)
        self.assertTrue(report["capability_matrix"]["rows"])

    def test_capability_matrix_cli_supports_json(self) -> None:
        matrix = {
            "rows": [
                {
                    "category": "galaxy",
                    "kind": "tool",
                    "task": "bulk_rnaseq_count_matrix",
                    "local": "no",
                    "state": "live_visible",
                    "runnable": "no",
                    "blocker": "end_to_end_smoke_tested_missing",
                }
            ],
            "galaxy_auth": {"service_reachable": True, "authenticated": True, "blocker": None},
        }
        stdout = io.StringIO()

        with patch("bioagent.cli.Settings.load", return_value=Settings()), patch(
            "bioagent.cli.build_capability_matrix",
            return_value=matrix,
        ), patch("sys.argv", ["bioagent", "capability-matrix", "--json"]), contextlib.redirect_stdout(stdout):
            main()

        payload = json.loads(stdout.getvalue())
        self.assertEqual(payload["rows"][0]["task"], "bulk_rnaseq_count_matrix")

    def test_variant_effect_missense_blocks_when_predictions_file_is_not_configured(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            settings = _settings_with_catalogs(Path(tempdir), tool_status="trusted_validated")

            with patch(
                "bioagent.galaxy_capabilities.matrix.GalaxyClient",
                return_value=_FakeGalaxyClient(
                    probe={"service_reachable": True, "authenticated": True, "blocker": None},
                    visible_tools=set(),
                ),
            ):
                matrix = build_capability_matrix(settings)

        row = _row(matrix, "variant_effect_missense", "variant_effect_missense")
        self.assertEqual(row["category"], "local")
        self.assertEqual(row["runnable"], "no")
        self.assertEqual(row["blocker"], "alphamissense_predictions_missing")

    def test_variant_effect_missense_is_runnable_when_fixture_file_is_configured(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            settings = _settings_with_catalogs(root, tool_status="trusted_validated")
            fixture = _write_alphamissense_fixture(root)
            settings.alphamissense.predictions_path = str(fixture)

            with patch(
                "bioagent.galaxy_capabilities.matrix.GalaxyClient",
                return_value=_FakeGalaxyClient(
                    probe={"service_reachable": True, "authenticated": True, "blocker": None},
                    visible_tools=set(),
                ),
            ):
                matrix = build_capability_matrix(settings)

        row = _row(matrix, "variant_effect_missense", "variant_effect_missense")
        self.assertEqual(row["category"], "local")
        self.assertEqual(row["runnable"], "yes")
        self.assertIsNone(row["blocker"])


class _FakeGalaxyClient:
    def __init__(self, *, probe: dict[str, object], visible_tools: set[str] | None = None, visible_workflows: set[str] | None = None) -> None:
        self._probe = dict(probe)
        self._visible_tools = set(visible_tools or set())
        self._visible_workflows = set(visible_workflows or set())

    def authenticated_probe(self, **kwargs) -> dict[str, object]:
        return dict(self._probe)

    def show_tool(self, tool_id: str) -> dict[str, object]:
        return {"id": tool_id, "name": "DESeq2"} if tool_id in self._visible_tools else {}

    def workflow_exists(self, workflow_id: str) -> bool:
        return workflow_id in self._visible_workflows


def _settings_with_catalogs(root: Path, *, tool_status: str, smoke_tested: bool = False) -> Settings:
    sources_path = root / "trusted_sources.toml"
    tools_path = root / "galaxy_tools.toml"
    workflows_path = root / "galaxy_workflows.toml"
    sources_path.write_text(
        f"""
[catalog]
version = 1

[sources.iuc_deseq2]
kind = "tool"
provider = "iuc"
analysis_subtypes = ["bulk_rnaseq_count_matrix"]
tool_id = "{DESEQ2_ID}"
tool_version = "2.11.40.8"
content_sha256 = "abc123"
input_roles = {{ count_matrix = "count_matrix", sample_sheet = "sample_sheet" }}
output_roles = {{ differential_expression = "differential_expression" }}
description = "IUC DESeq2"
""".strip()
        + "\n",
        encoding="utf-8",
    )
    tools_path.write_text(
        f"""
[registry]
version = 1

[tools.iuc_deseq2]
server_name = "base"
tool_id = "{DESEQ2_ID}"
tool_version = "2.11.40.8"
status = "{tool_status}"
analysis_subtypes = ["bulk_rnaseq_count_matrix"]
input_roles = {{ count_matrix = "count_matrix", sample_sheet = "sample_sheet" }}
output_roles = {{ differential_expression = "differential_expression" }}
description = "IUC DESeq2"
source_id = "iuc_deseq2"
validation = {{ end_to_end_smoke_tested = {str(smoke_tested).lower()} }}
""".strip()
        + "\n",
        encoding="utf-8",
    )
    workflows_path.write_text("[registry]\nversion = 1\n", encoding="utf-8")
    settings = Settings()
    settings.galaxy_tool_registry.trusted_sources_path = str(sources_path)
    settings.galaxy_tool_registry.tool_registry_path = str(tools_path)
    settings.galaxy_workflow_registry.workflow_registry_path = str(workflows_path)
    settings.galaxy_servers["base"].enabled = True
    settings.galaxy_servers["base"].api_key = "token"
    return settings


def _settings_with_annotation_catalogs(root: Path) -> Settings:
    sources_path = root / "trusted_sources.toml"
    tools_path = root / "galaxy_tools.toml"
    workflows_path = root / "galaxy_workflows.toml"
    sources_path.write_text(
        f"""
[catalog]
version = 1

[sources.iuc_bakta]
kind = "tool"
provider = "iuc"
analysis_subtypes = ["genome_annotation_prokaryotic"]
tool_id = "{BAKTA_ID}"
tool_version = "1.9.4+galaxy0"
content_sha256 = "abc123"
input_roles = {{ genome_fasta = "input_fasta" }}
output_roles = {{ annotation_gff = "gff3_output", proteins_fasta = "protein_output", summary = "txt_output" }}
description = "Bakta"
""".strip()
        + "\n",
        encoding="utf-8",
    )
    tools_path.write_text(
        f"""
[registry]
version = 1

[tools.iuc_bakta]
server_name = "base"
tool_id = "{BAKTA_ID}"
tool_version = "1.9.4+galaxy0"
status = "trusted_provenance"
analysis_subtypes = ["genome_annotation_prokaryotic"]
input_roles = {{ genome_fasta = "input_fasta" }}
output_roles = {{ annotation_gff = "gff3_output", proteins_fasta = "protein_output", summary = "txt_output" }}
selection_keywords = ["bakta", "prokaryotic annotation"]
description = "Bakta"
source_id = "iuc_bakta"
validation = {{ end_to_end_smoke_tested = false }}
""".strip()
        + "\n",
        encoding="utf-8",
    )
    workflows_path.write_text("[registry]\nversion = 1\n", encoding="utf-8")
    settings = Settings()
    settings.galaxy_tool_registry.trusted_sources_path = str(sources_path)
    settings.galaxy_tool_registry.tool_registry_path = str(tools_path)
    settings.galaxy_workflow_registry.workflow_registry_path = str(workflows_path)
    settings.galaxy_servers["base"].enabled = True
    settings.galaxy_servers["base"].api_key = "token"
    return settings


def _minimal_config(settings: Settings) -> str:
    return "\n".join(
        [
            'default_galaxy_server = "base"',
            "",
            "[galaxy_tool_registry]",
            f'tool_registry_path = "{settings.galaxy_tool_registry.tool_registry_path}"',
            f'trusted_sources_path = "{settings.galaxy_tool_registry.trusted_sources_path}"',
            "",
            "[galaxy_workflow_registry]",
            f'workflow_registry_path = "{settings.galaxy_workflow_registry.workflow_registry_path}"',
            "",
            "[galaxy_servers.base]",
            'url = "https://usegalaxy.org"',
            'api_key = "token"',
            "enabled = true",
        ]
    )


def _write_alphamissense_fixture(root: Path) -> Path:
    path = root / "alphamissense_fixture.tsv"
    path.write_text(
        "\n".join(
            [
                "uniprot_id\tprotein_variant\tam_pathogenicity\tam_class",
                "A0A024R1R8\tM1A\t0.4673\tambiguous",
                "P00000\tV2L\t0.2937\tlikely_benign",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    return path


def _row(matrix: dict[str, object], task: str, capability_id: str) -> dict[str, object]:
    for item in matrix["rows"]:
        row = dict(item)
        if row.get("task") == task and row.get("capability_id") == capability_id:
            return row
    raise AssertionError(json.dumps(matrix, indent=2))


if __name__ == "__main__":
    unittest.main()
