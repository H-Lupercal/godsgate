from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import ANY, patch

import pytest

from bioagent.config import AlphaFold3Settings
from bioagent.integrations.alphafold3 import (
    AlphaFold3Client,
    build_alphafold3_input,
    parse_alphafold3_output,
)
from bioagent.integrations.model_service import ModelBlocker, ModelServiceRequestError
from bioagent.integrations.process_runner import ProcessResult


def test_build_alphafold3_input_uses_official_v4_schema() -> None:
    result = build_alphafold3_input(
        [
            {"id": "A", "type": "protein", "sequence": "MKT"},
            {"id": "B", "type": "rna", "sequence": "ACGU"},
            {"id": "C", "type": "dna", "sequence": "ACGT"},
            {"id": "L", "type": "ligand", "smiles": "CCO"},
            {"id": "M", "type": "ion", "ccd": "MG"},
        ],
        "job 1",
        [7, 11],
    )

    assert result == {
        "name": "job-1",
        "modelSeeds": [7, 11],
        "sequences": [
            {"protein": {"id": "A", "sequence": "MKT"}},
            {"rna": {"id": "B", "sequence": "ACGU"}},
            {"dna": {"id": "C", "sequence": "ACGT"}},
            {"ligand": {"id": "L", "smiles": "CCO"}},
            {"ligand": {"id": "M", "ccdCodes": ["MG"]}},
        ],
        "dialect": "alphafold3",
        "version": 4,
    }


@pytest.mark.parametrize(
    "component",
    [
        {"id": "A", "type": "protein", "sequence": "MKT", "modifications": []},
        {"id": "L", "type": "ligand", "smiles": "CCO", "ccd": "ATP"},
        {"id": "A", "type": "carbohydrate", "sequence": "ABC"},
    ],
)
def test_build_alphafold3_input_rejects_unsupported_or_ambiguous_fields(
    component: dict,
) -> None:
    with pytest.raises(ValueError):
        build_alphafold3_input([component], "job", [1])


def test_parse_alphafold3_output_selects_highest_ranking_score(tmp_path: Path) -> None:
    for sample, score in (("seed-1_sample-0", 0.3), ("seed-1_sample-1", 0.9)):
        sample_dir = tmp_path / "job" / sample
        sample_dir.mkdir(parents=True)
        (sample_dir / "model.cif").write_text(
            f"data_{sample}\n_atom_site.id 1\n", encoding="utf-8"
        )
        (sample_dir / "summary_confidences.json").write_text(
            json.dumps({"ranking_score": score, "ptm": score - 0.1}),
            encoding="utf-8",
        )

    result = parse_alphafold3_output(tmp_path, query_id="job", components=[])

    assert "sample-1" in result.structure_text
    assert result.mean_confidence == pytest.approx(0.9)
    assert result.model_version == "input-v4"


def test_client_invokes_official_flags_and_records_input(tmp_path: Path) -> None:
    executable = tmp_path / "run_alphafold.py"
    executable.write_text("#!/bin/sh\n", encoding="utf-8")
    executable.chmod(0o755)
    weights = tmp_path / "weights"
    databases = tmp_path / "databases"
    weights.mkdir()
    databases.mkdir()
    client = AlphaFold3Client(
        AlphaFold3Settings(
            enabled=True,
            weights_dir=str(weights),
            weights_terms_accepted=True,
            non_commercial_ack=True,
            databases_dir=str(databases),
            run_bin=str(executable),
            needs_gpu=False,
            model_seeds=[5],
        )
    )
    captured: dict[str, object] = {}

    def fake_run(argv: list[str], **kwargs: object) -> ProcessResult:
        captured["argv"] = list(argv)
        input_path = Path(argv[argv.index("--json_path") + 1])
        captured["input"] = json.loads(input_path.read_text(encoding="utf-8"))
        output_dir = Path(argv[argv.index("--output_dir") + 1])
        sample_dir = output_dir / "job" / "seed-5_sample-0"
        sample_dir.mkdir(parents=True)
        (sample_dir / "model.cif").write_text(
            "data_model\n_atom_site.id 1\n", encoding="utf-8"
        )
        (sample_dir / "summary_confidences.json").write_text(
            '{"ranking_score": 0.8}', encoding="utf-8"
        )
        return ProcessResult(tuple(argv), 0, "", "", 0.1)

    with patch("bioagent.integrations.alphafold3.run_model_process", side_effect=fake_run):
        result = client.predict_complex(
            [{"id": "A", "type": "protein", "sequence": "MKT"}],
            query_id="job",
        )

    assert captured["argv"] == [
        str(executable),
        "--json_path",
        ANY,
        "--model_dir",
        str(weights),
        "--db_dir",
        str(databases),
        "--output_dir",
        ANY,
    ]
    assert captured["input"]["modelSeeds"] == [5]
    assert result.mean_confidence == pytest.approx(0.8)


def test_terms_remain_mandatory() -> None:
    client = AlphaFold3Client(AlphaFold3Settings(enabled=True))
    ready, blocker = client.readiness()
    assert ready is False
    assert blocker == ModelBlocker.LICENSE_NOT_ACCEPTED.value
