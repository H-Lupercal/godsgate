from __future__ import annotations

import os

import pytest

from bioagent.config import EsmSettings, StructurePredictionSettings
from bioagent.integrations.esm_embeddings import EsmClient
from bioagent.integrations.structure_prediction import StructurePredictionClient


pytestmark = pytest.mark.skipif(
    os.environ.get("GODSGATE_LIVE_MODELS") != "1",
    reason="set GODSGATE_LIVE_MODELS=1 to submit hosted model workloads",
)


def _token() -> str:
    token = os.environ.get("GODSGATE_BIOHUB_API_TOKEN", "").strip()
    assert token, "GODSGATE_BIOHUB_API_TOKEN is required for the Biohub live smoke"
    return token


def test_biohub_esmc_and_esmfold2_live(tmp_path) -> None:
    sequence = "MKTAYIAKQRQISFVKSHFSRQ"
    embedding = EsmClient(
        EsmSettings(
            enabled=True,
            token=_token(),
            model="esmc-600m-2024-12",
            embedding_store_dir=str(tmp_path),
        )
    ).embed(sequence, "hosted-smoke")
    structure = StructurePredictionClient(
        StructurePredictionSettings(
            enabled=True,
            backend="biohub_structure",
            forge_token=_token(),
            biohub_model="esmfold2-fast-2026-05",
        )
    ).predict_structure(sequence, "hosted-smoke")

    assert embedding.model_version == "esmc-600m-2024-12"
    assert embedding.dimensions > 0
    assert structure.model_version == "esmfold2-fast-2026-05"
    assert structure.structure_format in {"pdb", "mmcif"}
