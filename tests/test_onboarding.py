from __future__ import annotations

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from bioagent.cli import build_parser
from bioagent.config import Settings, settings_to_toml
from bioagent.onboarding import doctor_report, initialize_workspace, quickstart_guide, run_onboarding
from bioagent.onboarding import hosted_provider_setup, refresh_hosted_provider_setup
import bioagent.validation as validation


class OnboardingTests(unittest.TestCase):
    def test_hosted_provider_setup_gives_safe_actionable_missing_credentials(self) -> None:
        settings = Settings()
        settings.bionemo.api_key = "nv-sensitive-value"
        settings.modal_gateway.proxy_token_secret = "modal-sensitive-value"

        setup = hosted_provider_setup(settings)

        providers = {item["provider"]: item for item in setup["providers"]}
        self.assertNotIn("biolib", providers)
        self.assertEqual(providers["biohub"]["state"], "credential_missing")
        self.assertEqual(providers["biohub"]["credential_env"], ["GODSGATE_BIOHUB_API_TOKEN"])
        self.assertIn("https://", providers["biohub"]["acquisition_url"])
        self.assertEqual(providers["modal"]["state"], "endpoint_missing")
        self.assertEqual(
            providers["modal"]["endpoint_env"], "GODSGATE_MODAL_GATEWAY_URL"
        )
        self.assertEqual(
            providers["modal"]["credential_env"],
            [
                "GODSGATE_MODAL_PROXY_TOKEN_ID",
                "GODSGATE_MODAL_PROXY_TOKEN_SECRET",
            ],
        )
        self.assertIn("hosted-services.env", setup["credential_file"])
        self.assertIn("Never paste", setup["security_message"])
        self.assertNotIn("nv-sensitive-value", str(setup))
        self.assertNotIn("modal-sensitive-value", str(setup))

    def test_onboarding_report_includes_hosted_provider_checklist(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            config_path = Path(tempdir) / "system.toml"
            initialize_workspace(config_path)
            with patch(
                "bioagent.onboarding.HermesInferenceClient.readiness_probe",
                return_value={"ok": False, "detail": "offline"},
            ):
                report = run_onboarding(config_path, interactive=False)

        self.assertIn("hosted_setup", report)
        self.assertGreaterEqual(len(report["hosted_setup"]["providers"]), 6)

    def test_hosted_setup_hot_reloads_protected_credentials_without_values(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            credential_file = Path(tempdir) / "hosted-services.env"
            credential_file.write_text(
                "GODSGATE_BIOHUB_API_TOKEN=hot-reloaded-sensitive-value\n",
                encoding="utf-8",
            )
            credential_file.chmod(0o600)
            settings = Settings()

            setup = refresh_hosted_provider_setup(settings, credential_file)

        providers = {item["provider"]: item for item in setup["providers"]}
        self.assertEqual(providers["biohub"]["state"], "configured")
        self.assertEqual(settings.esm.token, "hot-reloaded-sensitive-value")
        self.assertEqual(
            setup["loaded_environment_variables"],
            ["GODSGATE_BIOHUB_API_TOKEN"],
        )
        self.assertNotIn("hot-reloaded-sensitive-value", str(setup))

    def test_hosted_setup_rejects_insecure_hot_reload_file(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            credential_file = Path(tempdir) / "hosted-services.env"
            credential_file.write_text(
                "GODSGATE_BIOHUB_API_TOKEN=must-not-load\n",
                encoding="utf-8",
            )
            credential_file.chmod(0o644)
            settings = Settings()

            setup = refresh_hosted_provider_setup(settings, credential_file)

        self.assertEqual(setup["credential_reload"], "error")
        self.assertEqual(settings.esm.token, "")
        self.assertNotIn("must-not-load", str(setup))

    def setUp(self) -> None:
        self._connector_health = {
            "summary": {"ok": 0, "warning": 1, "failed": 0, "skipped": 0},
            "checks": [
                {
                    "name": "eggnog",
                    "url": "https://eggnog-mapper.embl.de/?query=TP53",
                    "status": "warning",
                    "http_status": None,
                    "classification": "connection_failed",
                    "required": False,
                    "detail": "eggNOG connector health check failed.",
                    "guidance": "Treat this optional connector as unavailable until its endpoint works.",
                }
            ],
        }
        self._connector_patcher = patch("bioagent.onboarding.check_database_connectors", return_value=self._connector_health)
        self._connector_patcher.start()

    def tearDown(self) -> None:
        self._connector_patcher.stop()

    def _point_config_at_blast_root(self, config_path: Path, blast_root: Path) -> None:
        settings = Settings.load(config_path)
        settings.blast.database_root = str(blast_root)
        settings.execution_policy.scientific_tool_execution = "allow_local"
        config_path.write_text(settings_to_toml(settings), encoding="utf-8")

    def test_init_creates_config_and_directories(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            config_path = Path(tempdir) / "configs" / "system.toml"
            result = initialize_workspace(config_path, agent_name="hermes")

            self.assertTrue(result["created"])
            self.assertTrue(config_path.exists())
            self.assertEqual(result["default_agent"], "hermes")
            self.assertTrue(Path(tempdir, "configs").exists())

    def test_doctor_and_quickstart_return_structured_guidance(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            config_path = Path(tempdir) / "configs" / "system.toml"
            initialize_workspace(config_path)

            doctor = doctor_report(config_path)
            quickstart = quickstart_guide(config_path)

            self.assertIn("environment", doctor)
            self.assertIn("workflow", doctor)
            self.assertIn("connectors", doctor)
            self.assertEqual(doctor["connectors"]["summary"]["warning"], 1)
            check_names = {item["name"] for item in doctor["environment"]["checks"]}
            self.assertIn("hermes_inference", check_names)
            self.assertNotIn("ollama", check_names)
            self.assertIn("suggested_commands", quickstart)
            self.assertEqual(quickstart["agent"], "hermes")
            self.assertIn("run", quickstart["suggested_commands"][1])
            self.assertNotIn("--agent openclaw", " ".join(quickstart["suggested_commands"]))
            self.assertIn("convergence", doctor["workflow"]["steps"])

    def test_doctor_deep_blast_flag_parses_and_enables_live_probe(self) -> None:
        parser = build_parser()
        args = parser.parse_args(["doctor", "--config", "configs/system.toml", "--deep-blast"])

        self.assertTrue(args.deep_blast)

        with tempfile.TemporaryDirectory() as tempdir:
            config_path = Path(tempdir) / "configs" / "system.toml"
            initialize_workspace(config_path)
            settings = Settings.load(config_path)
            settings.execution_policy.scientific_tool_execution = "allow_local"
            config_path.write_text(settings_to_toml(settings), encoding="utf-8")

            original_probe = validation.probe_remote_blast_database
            calls: list[tuple[str, str]] = []
            try:
                def fake_probe(blast_settings, program, database_name):
                    calls.append((program, database_name))
                    return {
                        "program": program,
                        "database": database_name,
                        "configured": True,
                        "verified": True,
                        "probe_status": "ok",
                        "failure_category": "",
                        "hit_count": 1,
                        "timeout_seconds": 3,
                        "detail": f"{program} {database_name} completed.",
                    }

                validation.probe_remote_blast_database = fake_probe  # type: ignore[method-assign]
                doctor = doctor_report(config_path, deep_blast=True)
            finally:
                validation.probe_remote_blast_database = original_probe  # type: ignore[method-assign]

        checks = {item["name"]: item for item in doctor["environment"]["checks"]}
        self.assertEqual(calls, [("blastp", "nr"), ("blastn", "nt")])
        self.assertEqual(checks["blast.remote.nr"]["status"], "ok")
        self.assertEqual(checks["blast.remote.nt"]["metadata"]["probe_status"], "ok")

    def test_doctor_live_models_never_submits_a_biological_workload(self) -> None:
        parser = build_parser()
        args = parser.parse_args(["doctor", "--live-models"])
        self.assertTrue(args.live_models)

        with tempfile.TemporaryDirectory() as tempdir:
            config_path = Path(tempdir) / "system.toml"
            initialize_workspace(config_path)
            report = doctor_report(config_path, live_models=True)

        self.assertIn("ai_models", report)
        probes = report["live_model_probes"]
        self.assertIn("protein_embeddings_esm", probes)
        self.assertFalse(probes["protein_embeddings_esm"]["live_verified"])
        self.assertIn(probes["protein_embeddings_esm"]["blocker"], {"disabled", "credential_missing"})

    def test_hermes_bridge_accepts_explicit_credential_file(self) -> None:
        parser = build_parser()

        args = parser.parse_args(
            ["serve-hermes", "--env-file", "/tmp/godsgate-hosted.env"]
        )

        self.assertEqual(args.env_file, "/tmp/godsgate-hosted.env")

    def test_cli_auto_loads_existing_default_provider_credential_file(self) -> None:
        from bioagent.cli import _resolve_environment_file

        with tempfile.TemporaryDirectory() as tempdir:
            default_path = Path(tempdir) / "hosted-services.env"
            with patch("bioagent.cli.DEFAULT_CREDENTIAL_FILE", default_path):
                self.assertIsNone(_resolve_environment_file(None))
                default_path.write_text("GODSGATE_NCBI_API_KEY=test\n", encoding="utf-8")
                default_path.chmod(0o600)
                self.assertEqual(_resolve_environment_file(None), str(default_path))
                self.assertEqual(
                    _resolve_environment_file("/tmp/explicit.env"),
                    "/tmp/explicit.env",
                )

    def test_default_doctor_does_not_run_live_remote_blast_probe(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            config_path = Path(tempdir) / "configs" / "system.toml"
            initialize_workspace(config_path)

            original_probe = validation.probe_remote_blast_database
            try:
                def failing_probe(blast_settings, program, database_name):
                    raise AssertionError("default doctor must not run live remote BLAST probes")

                validation.probe_remote_blast_database = failing_probe  # type: ignore[method-assign]
                doctor = doctor_report(config_path)
            finally:
                validation.probe_remote_blast_database = original_probe  # type: ignore[method-assign]

        check_names = {item["name"] for item in doctor["environment"]["checks"]}
        self.assertIn("blast.remote", check_names)
        self.assertNotIn("blast.remote.nt", check_names)
        self.assertNotIn("blast.remote.nr", check_names)

    def test_remote_only_doctor_does_not_require_local_scientific_binaries(self) -> None:
        settings = Settings()

        report = validation.validate_environment(settings)

        check_names = {item["name"] for item in report["checks"]}
        self.assertIn("scientific_tools.remote_only", check_names)
        self.assertNotIn("blast.blastn_bin", check_names)
        self.assertNotIn("domains.hmmscan_bin", check_names)
        self.assertNotIn("alignment.mafft_bin", check_names)

    def test_doctor_reports_ncbi_identity_warning_for_placeholder_email(self) -> None:
        settings = Settings()
        settings.retrieval.email = "you@example.com"
        report = validation.validate_environment(settings)

        checks = {item["name"]: item for item in report["checks"]}
        check = checks["retrieval.ncbi_identity"]

        self.assertEqual(check["status"], "warning")
        self.assertFalse(check["metadata"]["email_configured"])
        self.assertFalse(check["metadata"]["api_key_configured"])

    def test_doctor_reports_ncbi_identity_ready_with_real_email_and_key(self) -> None:
        settings = Settings()
        settings.retrieval.email = "real.user@uni.edu"
        settings.retrieval.ncbi_api_key = "KEY123"
        report = validation.validate_environment(settings)

        checks = {item["name"]: item for item in report["checks"]}
        check = checks["retrieval.ncbi_identity"]

        self.assertEqual(check["status"], "ok")
        self.assertTrue(check["metadata"]["email_configured"])
        self.assertTrue(check["metadata"]["api_key_configured"])
        self.assertEqual(check["metadata"]["effective_rate_per_second"], 10)
        self.assertEqual(check["metadata"]["limiter_min_interval_seconds"], 0.11)

    def test_doctor_marks_unavailable_hermes_as_required_infrastructure(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            config_path = Path(tempdir) / "configs" / "system.toml"
            initialize_workspace(config_path)

            original_probe = validation.HermesInferenceClient.readiness_probe
            validation.HermesInferenceClient.readiness_probe = lambda self: {  # type: ignore[method-assign]
                "ok": False,
                "detail": "Hermes offline for test.",
            }
            try:
                doctor = doctor_report(config_path)
            finally:
                validation.HermesInferenceClient.readiness_probe = original_probe

            checks = {item["name"]: item for item in doctor["environment"]["checks"]}
            hermes_check = checks["hermes_inference"]
            self.assertEqual(hermes_check["status"], "failed")
            self.assertTrue(hermes_check["required"])
            self.assertEqual(doctor["environment"]["summary"]["failed"], 1)
            self.assertEqual(doctor["connectors"]["summary"]["warning"], 1)

    def test_doctor_connector_warnings_do_not_fail_core_runtime(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            config_path = Path(tempdir) / "configs" / "system.toml"
            initialize_workspace(config_path)

            original_probe = validation.HermesInferenceClient.readiness_probe
            validation.HermesInferenceClient.readiness_probe = lambda self: {  # type: ignore[method-assign]
                "ok": True,
                "detail": "Hermes online for connector warning test.",
            }
            try:
                doctor = doctor_report(config_path)
            finally:
                validation.HermesInferenceClient.readiness_probe = original_probe

            self.assertEqual(doctor["environment"]["summary"]["failed"], 0)
            self.assertEqual(doctor["connectors"]["summary"]["warning"], 1)
            self.assertEqual(doctor["connectors"]["checks"][0]["classification"], "connection_failed")

    def test_generated_settings_and_cli_defaults_use_hermes(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            config_path = Path(tempdir) / "configs" / "system.toml"
            initialize_workspace(config_path)

            settings = Settings.load(config_path)
            parser = build_parser()
            args = parser.parse_args(["run", "TP53"])

            self.assertEqual(settings.pipeline.default_agent, "hermes")
            self.assertEqual(settings.hermes.base_url, "http://127.0.0.1:8765")
            self.assertFalse(settings.databases.seed_fallback)
            self.assertTrue(settings.alignment.enabled)
            self.assertEqual(settings.galaxy.base_url, "https://usegalaxy.org")
            self.assertEqual(settings.default_galaxy_server, "base")
            self.assertEqual(set(settings.galaxy_servers), {"base"})
            self.assertIn("[hermes]", config_path.read_text(encoding="utf-8"))
            self.assertIn("[galaxy]", config_path.read_text(encoding="utf-8"))
            self.assertIn("[galaxy_servers.base]", config_path.read_text(encoding="utf-8"))
            self.assertNotIn("[galaxy_servers.singlecell]", config_path.read_text(encoding="utf-8"))
            self.assertNotIn("[ollama]", config_path.read_text(encoding="utf-8"))
            self.assertEqual(args.agent, "hermes")

    def test_doctor_reports_seed_blast_databases_as_scientifically_limited(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            config_path = Path(tempdir) / "configs" / "system.toml"
            initialize_workspace(config_path)
            blast_root = Path(tempdir) / "data" / "blast"
            self._point_config_at_blast_root(config_path, blast_root)
            for db_name in ("nt", "nr"):
                for suffix in (".nhr", ".nin", ".nsq"):
                    path = blast_root / f"{db_name}{suffix}"
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text("", encoding="utf-8")

            original_inspect = validation.inspect_blast_database
            original_remote = validation.remote_blast_available
            validation.inspect_blast_database = lambda root, db_name: {  # type: ignore[method-assign]
                "database": db_name,
                "query_ready": True,
                "scientific_quality": "seed",
                "sequence_count": 1,
                "total_bases_or_residues": 39 if db_name == "nt" else 11,
                "looks_like_smoke_test": True,
                "is_tiny": True,
            }
            validation.remote_blast_available = lambda blast_settings: False  # type: ignore[method-assign]
            try:
                doctor = doctor_report(config_path)
            finally:
                validation.inspect_blast_database = original_inspect
                validation.remote_blast_available = original_remote

            checks = {item["name"]: item for item in doctor["environment"]["checks"]}
            nt_check = checks["blast.database.nt"]
            self.assertEqual(nt_check["status"], "warning")
            self.assertEqual(nt_check["metadata"]["scientific_quality"], "seed")
            self.assertTrue(nt_check["metadata"]["query_ready"])
            self.assertFalse(nt_check["metadata"]["publication_ready"])
            self.assertEqual(nt_check["metadata"]["install_command"], "bioagent datasets blast --database nt --install --force")
            self.assertIn("query-ready but only backed by a smoke-test seed database", nt_check["detail"])

    def test_doctor_treats_seed_blast_databases_as_covered_when_remote_blast_is_available(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            config_path = Path(tempdir) / "configs" / "system.toml"
            initialize_workspace(config_path)
            blast_root = Path(tempdir) / "data" / "blast"
            self._point_config_at_blast_root(config_path, blast_root)
            for db_name in ("nt", "nr"):
                for suffix in (".nhr", ".nin", ".nsq"):
                    path = blast_root / f"{db_name}{suffix}"
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text("", encoding="utf-8")

            original_inspect = validation.inspect_blast_database
            original_remote = validation.remote_blast_available
            validation.inspect_blast_database = lambda root, db_name: {  # type: ignore[method-assign]
                "database": db_name,
                "query_ready": True,
                "scientific_quality": "seed",
                "sequence_count": 1,
                "total_bases_or_residues": 39 if db_name == "nt" else 11,
                "looks_like_smoke_test": True,
                "is_tiny": True,
            }
            validation.remote_blast_available = lambda blast_settings: True  # type: ignore[method-assign]
            try:
                doctor = doctor_report(config_path)
            finally:
                validation.inspect_blast_database = original_inspect
                validation.remote_blast_available = original_remote

            checks = {item["name"]: item for item in doctor["environment"]["checks"]}
            nt_check = checks["blast.database.nt"]
            nr_check = checks["blast.database.nr"]
            self.assertEqual(nt_check["status"], "ok")
            self.assertEqual(nr_check["status"], "ok")
            self.assertFalse(nt_check["metadata"]["publication_ready"])
            self.assertTrue(nt_check["metadata"]["remote_fallback_ready"])
            self.assertIn("NCBI remote BLAST fallback is available", nt_check["detail"])

    def test_doctor_reports_publication_grade_blast_databases_as_ready(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            config_path = Path(tempdir) / "configs" / "system.toml"
            initialize_workspace(config_path)
            blast_root = Path(tempdir) / "data" / "blast"
            self._point_config_at_blast_root(config_path, blast_root)
            for db_name in ("nt", "nr"):
                for suffix in (".nhr", ".nin", ".nsq"):
                    path = blast_root / f"{db_name}{suffix}"
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text("", encoding="utf-8")

            original_inspect = validation.inspect_blast_database
            validation.inspect_blast_database = lambda root, db_name: {  # type: ignore[method-assign]
                "database": db_name,
                "query_ready": True,
                "scientific_quality": "full",
                "sequence_count": 10_000_000,
                "total_bases_or_residues": 1_000_000_000,
                "looks_like_smoke_test": False,
                "is_tiny": False,
            }
            try:
                doctor = doctor_report(config_path)
            finally:
                validation.inspect_blast_database = original_inspect

            checks = {item["name"]: item for item in doctor["environment"]["checks"]}
            nt_check = checks["blast.database.nt"]
            self.assertEqual(nt_check["status"], "ok")
            self.assertEqual(nt_check["metadata"]["scientific_quality"], "full")
            self.assertTrue(nt_check["metadata"]["publication_ready"])
            self.assertIn("publication-grade", nt_check["detail"])

    def test_run_onboarding_ready_report_has_starter_command(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            config_path = Path(tempdir) / "configs" / "system.toml"
            initialize_workspace(config_path)

            with _patched_onboarding_boundaries(hermes_ok=True, galaxy_authenticated=False):
                report = run_onboarding(config_path, interactive=False, answers={"hermes_base_url": "http://127.0.0.1:8765"})

            self.assertTrue(report["ready_for_first_run"])
            self.assertTrue(report["next_commands"])
            self.assertTrue(any(flow["runnable"] for flow in report["starter_flows"]))
            self.assertIn("checks", report)
            self.assertIn("capability_matrix", report)

    def test_run_onboarding_blocks_when_hermes_offline(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            config_path = Path(tempdir) / "configs" / "system.toml"
            initialize_workspace(config_path)

            with _patched_onboarding_boundaries(hermes_ok=False):
                report = run_onboarding(config_path, interactive=False, answers={})

            self.assertFalse(report["ready_for_first_run"])
            self.assertIn("hermes_offline", report["blockers"])
            self.assertTrue(any("serve-hermes" in command for command in report["next_commands"]))
            paper_flow = next(flow for flow in report["starter_flows"] if flow["name"] == "literature-only brief")
            self.assertFalse(paper_flow["runnable"])

    def test_run_onboarding_allows_local_readiness_without_galaxy_key(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            config_path = Path(tempdir) / "configs" / "system.toml"
            initialize_workspace(config_path)

            with _patched_onboarding_boundaries(hermes_ok=True, galaxy_authenticated=False):
                report = run_onboarding(config_path, interactive=False, answers={})

            self.assertTrue(report["ready_for_first_run"])
            self.assertEqual(report["capability_matrix"]["galaxy_auth"]["blocker"], "api_key_missing")
            self.assertNotIn("galaxy_api_key_missing", report["blockers"])

    def test_run_onboarding_masks_secret_values(self) -> None:
        secret = "sk-godsgate-test-token"
        model_secret = "model-provider-secret"
        with tempfile.TemporaryDirectory() as tempdir, patch.dict(
            "os.environ",
            {
                "GODSGATE_GALAXY_BASE_API_KEY": secret,
                "GODSGATE_NCBI_API_KEY": "ncbi-secret-value",
                "GODSGATE_OPENALEX_API_KEY": "openalex-secret-value",
                "GODSGATE_NGC_API_KEY": model_secret,
                "GODSGATE_BIOHUB_API_TOKEN": model_secret,
            },
            clear=False,
        ):
            config_path = Path(tempdir) / "configs" / "system.toml"
            initialize_workspace(config_path)

            with _patched_onboarding_boundaries(hermes_ok=True, galaxy_authenticated=True):
                report = run_onboarding(config_path, interactive=False, answers={"write_config": True})

            serialized = str(report)
            config_text = config_path.read_text(encoding="utf-8")
            self.assertNotIn(secret, serialized)
            self.assertNotIn("ncbi-secret-value", serialized)
            self.assertNotIn("openalex-secret-value", serialized)
            self.assertNotIn(model_secret, serialized)
            self.assertNotIn(secret, config_text)
            self.assertNotIn("ncbi-secret-value", config_text)
            self.assertNotIn("openalex-secret-value", config_text)
            self.assertNotIn(model_secret, config_text)
            self.assertEqual(report["secrets"]["GODSGATE_GALAXY_BASE_API_KEY"], "set")
            self.assertEqual(report["secrets"]["GODSGATE_NCBI_API_KEY"], "set")
            self.assertEqual(report["secrets"]["GODSGATE_OPENALEX_API_KEY"], "set")
            self.assertEqual(report["secrets"]["GODSGATE_NGC_API_KEY"], "set")
            self.assertEqual(report["secrets"]["GODSGATE_BIOHUB_API_TOKEN"], "set")

    def test_onboard_and_doctor_onboarding_parser_flags(self) -> None:
        parser = build_parser()
        onboard = parser.parse_args(["onboard", "--config", "local.toml", "--non-interactive", "--answers", "answers.json"])
        doctor = parser.parse_args(["doctor", "--config", "local.toml", "--onboarding"])

        self.assertEqual(onboard.command, "onboard")
        self.assertFalse(onboard.interactive)
        self.assertEqual(onboard.answers, "answers.json")
        self.assertTrue(doctor.onboarding)

    def test_doctor_parser_supports_explicit_hosted_json_probe(self) -> None:
        args = build_parser().parse_args(
            ["doctor", "--config", "local.toml", "--hosted", "--json"]
        )

        self.assertTrue(args.hosted)
        self.assertTrue(args.json)


def _patched_onboarding_boundaries(*, hermes_ok: bool, galaxy_authenticated: bool = False):
    doctor = {
        "config_path": "config.toml",
        "workflow_path": "workflow.yaml",
        "environment": {"summary": {"failed": 0 if hermes_ok else 1}},
        "connectors": {"summary": {"failed": 0, "warning": 0}},
        "workflow": {"ok": True},
    }
    matrix = {
        "galaxy_auth": {
            "service_reachable": galaxy_authenticated,
            "authenticated": galaxy_authenticated,
            "blocker": None if galaxy_authenticated else "api_key_missing",
            "status_code": None,
        },
        "rows": [
            {
                "category": "local",
                "kind": "local",
                "task": "remote_blast",
                "state": "local_ready",
                "runnable": "yes",
                "blocker": None,
            },
            {
                "category": "galaxy",
                "kind": "tool",
                "task": "bulk_rnaseq_count_matrix",
                "state": "trusted_registry_entry",
                "runnable": "no",
                "blocker": None if galaxy_authenticated else "api_key_missing",
            },
        ],
    }
    return patch.multiple(
        "bioagent.onboarding",
        doctor_report=unittest.mock.Mock(return_value=doctor),
        build_capability_matrix=unittest.mock.Mock(return_value=matrix),
        build_capability_status=unittest.mock.Mock(return_value={"blast_nt": {"ready": False}, "blast_nr": {"ready": False}}),
        HermesInferenceClient=unittest.mock.Mock(
            return_value=unittest.mock.Mock(readiness_probe=unittest.mock.Mock(return_value={"ok": hermes_ok, "detail": "test"}))
        ),
    )


if __name__ == "__main__":
    unittest.main()
