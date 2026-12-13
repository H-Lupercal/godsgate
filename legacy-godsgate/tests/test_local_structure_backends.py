from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from bioagent.config import StructurePredictionSettings
from bioagent.integrations.colabfold_local import ColabFoldLocalRunner
from bioagent.integrations.esmfold_local import EsmFoldLocalRunner
from bioagent.integrations.process_runner import ProcessResult


PDB = (
    "ATOM      1  CA  ALA A   1      11.000  12.000  13.000  1.00 80.00           C\n"
    "ATOM      2  CA  GLY A   2      12.000  13.000  14.000  1.00 90.00           C\n"
)


class FakeEsmFoldModel:
    def __init__(self) -> None:
        self.device = ""
        self.evaluated = False

    def eval(self) -> "FakeEsmFoldModel":
        self.evaluated = True
        return self

    def cpu(self) -> "FakeEsmFoldModel":
        self.device = "cpu"
        return self

    def infer_pdb(self, sequence: str) -> str:
        assert sequence == "MKT"
        return PDB


def test_esmfold_uses_official_sdk_model_and_pdb_confidence(tmp_path: Path) -> None:
    model = FakeEsmFoldModel()
    runner = EsmFoldLocalRunner(
        StructurePredictionSettings(
            enabled=True,
            backend="esmfold_local",
            esmfold_weights_dir=str(tmp_path),
            license_accepted=True,
            needs_gpu=False,
        ),
        model_factory=lambda: model,
        sdk_version="fixture",
    )

    result = runner.fold("MKT", "seq1")

    assert model.evaluated is True
    assert model.device == "cpu"
    assert result.structure_format == "pdb"
    assert result.mean_plddt == pytest.approx(0.85)
    assert result.model == "ESMFold v1"
    assert result.model_version == "fixture"


def test_colabfold_invokes_explicit_single_sequence_contract_and_rank_one(
    tmp_path: Path,
) -> None:
    executable = tmp_path / "colabfold_batch"
    executable.write_text("#!/bin/sh\n", encoding="utf-8")
    executable.chmod(0o755)
    settings = StructurePredictionSettings(
        enabled=True,
        backend="colabfold",
        colabfold_bin=str(executable),
        colabfold_model_type="alphafold2_ptm",
        colabfold_msa_mode="single_sequence",
        license_accepted=True,
        needs_gpu=False,
    )
    captured: dict[str, object] = {}

    def fake_run(argv: list[str], **kwargs: object) -> ProcessResult:
        captured["argv"] = list(argv)
        output_dir = Path(argv[2])
        output_dir.mkdir(parents=True)
        (output_dir / "seq1_unrelaxed_rank_002_model_b.pdb").write_text(
            PDB.replace("80.00", "40.00"), encoding="utf-8"
        )
        (output_dir / "seq1_unrelaxed_rank_001_model_a.pdb").write_text(
            PDB, encoding="utf-8"
        )
        (output_dir / "seq1_scores_rank_001_model_a.json").write_text(
            json.dumps({"plddt": [80, 90]}), encoding="utf-8"
        )
        return ProcessResult(tuple(argv), 0, "", "", 0.1)

    with patch(
        "bioagent.integrations.colabfold_local.run_model_process",
        side_effect=fake_run,
    ):
        result = ColabFoldLocalRunner(settings).fold("MKT", "seq1")

    assert captured["argv"][0] == str(executable)
    assert captured["argv"][3:] == [
        "--model-type",
        "alphafold2_ptm",
        "--msa-mode",
        "single_sequence",
    ]
    assert "80.00" in result.structure_text
    assert result.mean_plddt == pytest.approx(0.85)


def test_colabfold_rejects_missing_ranked_output(tmp_path: Path) -> None:
    executable = tmp_path / "colabfold_batch"
    executable.write_text("#!/bin/sh\n", encoding="utf-8")
    executable.chmod(0o755)
    settings = StructurePredictionSettings(
        enabled=True,
        backend="colabfold",
        colabfold_bin=str(executable),
        license_accepted=True,
        needs_gpu=False,
    )

    with patch(
        "bioagent.integrations.colabfold_local.run_model_process",
        return_value=ProcessResult((), 0, "", "", 0.1),
    ):
        with pytest.raises(Exception) as raised:
            ColabFoldLocalRunner(settings).fold("MKT", "seq1")
    assert getattr(raised.value, "blocker", "") == "output_missing"
