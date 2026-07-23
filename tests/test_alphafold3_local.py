from __future__ import annotations

import json
from pathlib import Path

import pytest

from bioagent.config import AlphaFold3Settings
from bioagent.integrations.alphafold3 import (
    AlphaFold3Client,
    build_alphafold3_input,
    parse_alphafold3_output,
)
from bioagent.integrations.model_service import (
    ModelBlocker,
    ModelServiceRequestError,
)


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


def test_client_requires_hosted_gateway_even_when_local_paths_exist(
    tmp_path: Path,
) -> None:
    client = AlphaFold3Client(
        AlphaFold3Settings(
            enabled=True,
            weights_dir=str(tmp_path / "weights"),
            weights_terms_accepted=True,
            non_commercial_ack=True,
            databases_dir=str(tmp_path / "databases"),
            run_bin=str(tmp_path / "run_alphafold.py"),
            needs_gpu=False,
            model_seeds=[5],
        )
    )

    with pytest.raises(ModelServiceRequestError) as caught:
        client.predict_complex(
            [{"id": "A", "type": "protein", "sequence": "MKT"}],
            query_id="job",
        )

    assert caught.value.blocker == ModelBlocker.MANAGED_ENDPOINT_MISSING.value


def test_terms_remain_mandatory() -> None:
    client = AlphaFold3Client(AlphaFold3Settings(enabled=True))
    ready, blocker = client.readiness()
    assert ready is False
    assert blocker == ModelBlocker.LICENSE_NOT_ACCEPTED.value
