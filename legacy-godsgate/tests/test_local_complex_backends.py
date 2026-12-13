from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
import yaml

from bioagent.config import LocalComplexSettings
from bioagent.integrations.boltz_local import BoltzLocalRunner
from bioagent.integrations.chai_local import ChaiLocalRunner, build_chai_fasta
from bioagent.integrations.process_runner import ProcessResult


CIF = "data_model\n_atom_site.id 1\n"


def test_boltz_writes_official_yaml_and_parses_ranked_affinity(tmp_path: Path) -> None:
    executable = tmp_path / "boltz"
    executable.write_text("#!/bin/sh\n", encoding="utf-8")
    executable.chmod(0o755)
    cache = tmp_path / "cache"
    cache.mkdir()
    settings = LocalComplexSettings(
        enabled=True,
        backend="boltz2",
        boltz2_bin=str(executable),
        boltz2_weights_dir=str(cache),
        boltz2_license_accepted=True,
        accelerator="cpu",
        needs_gpu=False,
    )
    captured: dict[str, object] = {}

    def fake_run(argv: list[str], **kwargs: object) -> ProcessResult:
        captured["argv"] = list(argv)
        spec_path = Path(argv[2])
        captured["spec"] = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
        out_dir = Path(argv[argv.index("--out_dir") + 1]) / "results" / "predictions" / "complex"
        out_dir.mkdir(parents=True)
        (out_dir / "complex_model_0.cif").write_text(CIF, encoding="utf-8")
        (out_dir / "confidence_complex_model_0.json").write_text(
            '{"confidence_score": 0.82}', encoding="utf-8"
        )
        (out_dir / "affinity_complex.json").write_text(
            json.dumps(
                {
                    "affinity_pred_value": -8.1,
                    "affinity_probability_binary": 0.7,
                }
            ),
            encoding="utf-8",
        )
        return ProcessResult(tuple(argv), 0, "", "", 0.1)

    with patch("bioagent.integrations.boltz_local.run_model_process", side_effect=fake_run):
        result = BoltzLocalRunner(settings).predict(
            [
                {"id": "A", "type": "protein", "sequence": "MKT"},
                {"id": "L", "type": "ligand", "smiles": "CCO"},
            ],
            predict_affinity=True,
            query_id="complex",
        )

    assert captured["spec"] == {
        "version": 1,
        "sequences": [
            {"protein": {"id": "A", "sequence": "MKT", "msa": "empty"}},
            {"ligand": {"id": "L", "smiles": "CCO"}},
        ],
        "properties": [{"affinity": {"binder": "L"}}],
    }
    assert "--override" in captured["argv"]
    assert result.mean_confidence == pytest.approx(0.82)
    assert result.affinity_pred_value == pytest.approx(-8.1)


class FakeScore:
    def __init__(self, value: float) -> None:
        self.aggregate_score = SimpleNamespace(item=lambda: value)


def test_chai_uses_typed_fasta_and_highest_ranked_candidate(tmp_path: Path) -> None:
    weights = tmp_path / "weights"
    weights.mkdir()
    seen: dict[str, object] = {}

    def infer(**kwargs: object) -> object:
        fasta = Path(str(kwargs["fasta_file"]))
        seen["fasta"] = fasta.read_text(encoding="utf-8")
        out = Path(str(kwargs["output_dir"]))
        low = out / "pred.model_idx_0.cif"
        high = out / "pred.model_idx_1.cif"
        low.write_text(CIF.replace("model", "low"), encoding="utf-8")
        high.write_text(CIF.replace("model", "high"), encoding="utf-8")
        return SimpleNamespace(
            cif_paths=[low, high],
            ranking_data=[FakeScore(0.2), FakeScore(0.9)],
        )

    runner = ChaiLocalRunner(
        LocalComplexSettings(
            enabled=True,
            backend="chai1",
            chai1_weights_dir=str(weights),
            chai1_license_accepted=True,
            accelerator="gpu",
            needs_gpu=False,
        ),
        inference_fn=infer,
        sdk_version="fixture",
    )
    components = [
        {"id": "A", "type": "protein", "sequence": "MKT"},
        {"id": "L", "type": "ligand", "smiles": "CCO"},
    ]

    result = runner.predict(components, predict_affinity=False, query_id="complex")

    assert seen["fasta"] == ">protein|name=A\nMKT\n>ligand|name=L\nCCO\n"
    assert "data_high" in result.structure_text
    assert result.mean_confidence == pytest.approx(0.9)
    assert result.model_version == "fixture"


def test_chai_rejects_affinity_and_unsupported_ccd() -> None:
    with pytest.raises(ValueError):
        build_chai_fasta([{"id": "L", "type": "ligand", "ccd": "ATP"}])
