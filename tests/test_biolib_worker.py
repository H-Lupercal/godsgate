from __future__ import annotations

import json
import os
from pathlib import Path
import sys
from unittest.mock import patch

import pytest

from bioagent.config import ProteinFeatureSettings
from bioagent.integrations.biolib_worker import execute_operation
from bioagent.integrations.model_service import (
    ModelBlocker,
    ModelServiceAuthError,
    ModelServiceRequestError,
)
from bioagent.integrations.process_runner import ProcessResult
from bioagent.integrations.protein_features import ProteinFeatureClient


class FakeJob:
    def __init__(self, output_name: str, output_text: str) -> None:
        self.output_name = output_name
        self.output_text = output_text
        self.waited = False

    def wait(self) -> None:
        self.waited = True

    def get_exit_code(self) -> int:
        return 0

    def get_stdout(self) -> str:
        return "completed"

    def get_stderr(self) -> str:
        return ""

    def save_files(self, destination: str) -> None:
        path = Path(destination) / self.output_name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.output_text, encoding="utf-8")


class FakeApp:
    def __init__(self, job: FakeJob, calls: list[str]) -> None:
        self.job = job
        self.calls = calls
        self.version = "fixture-version"

    def cli(self, *, args: str) -> FakeJob:
        self.calls.append(args)
        return self.job


def test_worker_runs_only_fixed_deeptmhmm_contract(tmp_path: Path) -> None:
    fasta = tmp_path / "input.fasta"
    output = tmp_path / "result.json"
    fasta.write_text(">seq1\nMKTLL\n", encoding="utf-8")
    calls: list[str] = []
    loaded: list[str] = []
    job = FakeJob("predicted_topologies.3line", ">seq1|TM\nMKTLL\nMMOOO\n")

    def loader(app_id: str) -> FakeApp:
        loaded.append(app_id)
        return FakeApp(job, calls)

    execute_operation("deeptmhmm", fasta, output, loader=loader)

    payload = json.loads(output.read_text(encoding="utf-8"))
    assert loaded == ["DTU/DeepTMHMM"]
    assert calls == [f"--fasta {fasta}"]
    assert job.waited is True
    assert payload["operation"] == "deeptmhmm"
    assert payload["output_text"].startswith(">seq1|TM")


def test_worker_runs_documented_signalp_flags_and_output(tmp_path: Path) -> None:
    fasta = tmp_path / "input.fasta"
    output = tmp_path / "result.json"
    fasta.write_text(">seq1\nMKTLL\n", encoding="utf-8")
    calls: list[str] = []
    job = FakeJob(
        "output/prediction_results.txt",
        "# ID\tPrediction\tOTHER\tSP(Sec/SPI)\tCS Position\n"
        "seq1\tSP\t0.01\t0.99\tCS pos: 3-4\n",
    )

    execute_operation(
        "signalp",
        fasta,
        output,
        loader=lambda _app_id: FakeApp(job, calls),
    )

    assert calls == [
        f"--fastafile {fasta} --output_dir output --format all "
        "--organism eukarya --mode slow"
    ]
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert "SP(Sec/SPI)" in payload["output_text"]


def test_worker_rejects_arbitrary_or_unpublished_operations(tmp_path: Path) -> None:
    fasta = tmp_path / "input.fasta"
    fasta.write_text(">seq1\nMKTLL\n", encoding="utf-8")
    for operation in ("DTU/arbitrary", "deeploc"):
        with pytest.raises(ValueError):
            execute_operation(operation, fasta, tmp_path / f"{operation}.json")


def test_parent_uses_credential_precedence_and_redacted_worker_protocol(
    tmp_path: Path,
) -> None:
    settings = ProteinFeatureSettings(
        enabled=True,
        license_accepted=True,
        biolib_token="config-token",
    )
    client = ProteinFeatureClient(settings)
    captured: dict[str, object] = {}

    def fake_run(argv: list[str], **kwargs: object) -> ProcessResult:
        captured["argv"] = list(argv)
        captured.update(kwargs)
        output_path = Path(argv[argv.index("--output-json") + 1])
        output_path.write_text(
            json.dumps(
                {
                    "operation": "deeptmhmm",
                    "app_id": "DTU/DeepTMHMM",
                    "app_version": "fixture",
                    "output_text": ">seq1|TM\nMKTLL\nMMOOO\n",
                }
            ),
            encoding="utf-8",
        )
        return ProcessResult(tuple(argv), 0, "", "", 0.01)

    with (
        patch.dict(
            os.environ,
            {"GODSGATE_BIOLIB_TOKEN": "godsgate-token", "BIOLIB_TOKEN": "native-token"},
            clear=False,
        ),
        patch("bioagent.integrations.protein_features._module_available", return_value=True),
        patch(
            "bioagent.integrations.protein_features.run_model_process",
            side_effect=fake_run,
        ),
    ):
        prediction = client.predict_topology("MKTLL", "seq1")

    argv = captured["argv"]
    env = captured["env"]
    assert isinstance(argv, list)
    assert argv[:3] == [sys.executable, "-m", "bioagent.integrations.biolib_worker"]
    assert "godsgate-token" not in " ".join(argv)
    assert isinstance(env, dict)
    assert env["BIOLIB_TOKEN"] == "godsgate-token"
    assert "GODSGATE_BIOLIB_TOKEN" not in env
    assert captured["secrets"] == ("godsgate-token",)
    assert prediction.predicted_type == "TM"
    assert prediction.n_transmembrane_regions == 1


def test_missing_token_and_unpublished_deeploc_are_honest_blockers() -> None:
    client = ProteinFeatureClient(
        ProteinFeatureSettings(enabled=True, license_accepted=True, biolib_token="")
    )
    with (
        patch.dict(os.environ, {}, clear=True),
        patch("bioagent.integrations.protein_features._module_available", return_value=True),
    ):
        ready, blocker = client.readiness()
        localization_ready, localization_blocker = client.localization_readiness()
        with pytest.raises(ModelServiceRequestError) as raised:
            client.predict_localization("MKTLL")

    assert ready is False
    assert blocker == ModelBlocker.CREDENTIAL_MISSING.value
    assert localization_ready is False
    assert localization_blocker == ModelBlocker.UNSUPPORTED_MODEL_VERSION.value
    assert raised.value.blocker == ModelBlocker.UNSUPPORTED_MODEL_VERSION.value


def test_worker_authentication_rejection_is_stable_and_redacted() -> None:
    client = ProteinFeatureClient(
        ProteinFeatureSettings(
            enabled=True,
            license_accepted=True,
            biolib_token="secret-token",
        )
    )
    with (
        patch("bioagent.integrations.protein_features._module_available", return_value=True),
        patch(
            "bioagent.integrations.protein_features.run_model_process",
            side_effect=ModelServiceRequestError(
                "Local model process exited with code 1: stderr=HTTP 401 unauthorized secret-token"
            ),
        ),
    ):
        with pytest.raises(ModelServiceAuthError) as raised:
            client.predict_topology("MKTLL")

    assert raised.value.blocker == ModelBlocker.CREDENTIAL_REJECTED.value
    assert "secret-token" not in str(raised.value)


def test_capability_matrix_does_not_advertise_unpublished_deeploc() -> None:
    from bioagent.config import Settings
    from bioagent.research.execution import build_capability_status

    settings = Settings()
    settings.protein_features = ProteinFeatureSettings(
        enabled=True,
        license_accepted=True,
        biolib_token="token",
    )
    with patch("bioagent.integrations.protein_features._module_available", return_value=True):
        status = build_capability_status(settings)

    assert status["protein_topology"]["ready"] is True
    assert status["signal_peptide"]["ready"] is True
    assert status["subcellular_localization"]["ready"] is False
    assert (
        status["subcellular_localization"]["blocker"]
        == ModelBlocker.UNSUPPORTED_MODEL_VERSION.value
    )
