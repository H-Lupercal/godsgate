from __future__ import annotations

import json
from pathlib import Path

import pytest

from bioagent.config import ProteinFeatureSettings
from bioagent.integrations.biolib_worker import execute_operation
from bioagent.integrations.model_service import (
    ModelBlocker,
    ModelServiceRequestError,
)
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


def test_worker_accepts_only_the_configured_contract_app_id(tmp_path: Path) -> None:
    fasta = tmp_path / "input.fasta"
    output = tmp_path / "result.json"
    fasta.write_text(">seq1\nMKTLL\n", encoding="utf-8")
    loaded: list[str] = []
    job = FakeJob("predicted_topologies.3line", ">seq1|TM\nMKTLL\nMMOOO\n")

    execute_operation(
        "deeptmhmm",
        fasta,
        output,
        app_id="DTU/DeepTMHMM",
        loader=lambda app_id: loaded.append(app_id) or FakeApp(job, []),
    )

    assert loaded == ["DTU/DeepTMHMM"]
    with pytest.raises(ValueError, match="not allowed"):
        execute_operation(
            "deeptmhmm",
            fasta,
            output,
            app_id="attacker/arbitrary",
            loader=lambda _app_id: FakeApp(job, []),
        )


def test_worker_rejects_arbitrary_or_unpublished_operations(tmp_path: Path) -> None:
    fasta = tmp_path / "input.fasta"
    fasta.write_text(">seq1\nMKTLL\n", encoding="utf-8")
    for operation in ("DTU/arbitrary", "deeploc"):
        with pytest.raises(ValueError):
            execute_operation(operation, fasta, tmp_path / f"{operation}.json")


def test_worker_reports_provider_stdout_when_failed_job_has_no_stderr(
    tmp_path: Path,
) -> None:
    class FailedJob(FakeJob):
        def get_exit_code(self) -> int:
            return 1

        def get_stdout(self) -> bytes:
            return b"provider license is not accepted"

        def get_stderr(self) -> bytes:
            return b""

    fasta = tmp_path / "input.fasta"
    fasta.write_text(">seq1\nMKTLL\n", encoding="utf-8")
    job = FailedJob("unused", "")

    with pytest.raises(RuntimeError, match="provider license is not accepted"):
        execute_operation(
            "deeptmhmm",
            fasta,
            tmp_path / "result.json",
            loader=lambda _app_id: FakeApp(job, []),
        )


def test_removed_biolib_parent_routes_fail_closed_without_local_process() -> None:
    client = ProteinFeatureClient(
        ProteinFeatureSettings(
            enabled=True,
            backend="biolib",
            license_accepted=True,
        )
    )

    readiness = client.readiness()
    for operation in (client.predict_topology, client.predict_signal_peptide):
        with pytest.raises(ModelServiceRequestError) as raised:
            operation("MKTLL")
        assert raised.value.blocker == ModelBlocker.MANAGED_ENDPOINT_MISSING.value

    assert readiness.to_dict()["ready"] is False
    assert readiness.blocker == ModelBlocker.MANAGED_ENDPOINT_MISSING.value


def test_capability_matrix_does_not_advertise_unpublished_deeploc() -> None:
    from bioagent.config import Settings
    from bioagent.research.execution import build_capability_status

    settings = Settings()
    settings.protein_features = ProteinFeatureSettings(
        enabled=True,
        backend="biolib",
        license_accepted=True,
        biolib_token="token",
    )
    status = build_capability_status(settings)

    assert status["protein_topology"]["ready"] is False
    assert status["protein_topology"]["blocker"] == ModelBlocker.MANAGED_ENDPOINT_MISSING.value
    assert status["signal_peptide"]["ready"] is False
    assert status["signal_peptide"]["blocker"] == ModelBlocker.MANAGED_ENDPOINT_MISSING.value
    assert status["subcellular_localization"]["ready"] is False
    assert status["subcellular_localization"]["blocker"] == ModelBlocker.DISABLED.value
