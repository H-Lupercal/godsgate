from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from bioagent.config import FunctionPredictionSettings
from bioagent.integrations.deepfri_local import DeepFriLocalRunner
from bioagent.integrations.function_prediction import FunctionPredictionClient
from bioagent.integrations.process_runner import ProcessResult


def test_deepfri_uses_official_sequence_contract_and_validates_ec_output(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "DeepFRI"
    repo.mkdir()
    predict = repo / "predict.py"
    predict.write_text("", encoding="utf-8")
    models = repo / "trained_models"
    models.mkdir()
    config = models / "model_config.json"
    config.write_text("{}", encoding="utf-8")
    settings = FunctionPredictionSettings(
        enabled=True,
        backend="deepfri",
        deepfri_repo_path=str(repo),
        deepfri_model_dir=str(models),
        deepfri_model_config=str(config),
        deepfri_ontology="ec",
        license_accepted=True,
        needs_gpu=False,
    )
    captured: dict[str, object] = {}

    def fake_run(argv: list[str], **kwargs: object) -> ProcessResult:
        captured["argv"] = list(argv)
        prefix = Path(argv[argv.index("--output_fn_prefix") + 1])
        output = prefix.parent / f"{prefix.name}_EC_predictions.csv"
        output.write_text(
            "Protein,GO-term/EC-number,Score,GO-term/EC-number name\n"
            "seq1,1.1.1.1,0.91,enzyme\n"
            "seq1,not-an-ec,0.99,bad\n",
            encoding="utf-8",
        )
        return ProcessResult(tuple(argv), 0, "", "", 0.1)

    with patch("bioagent.integrations.deepfri_local.run_model_process", side_effect=fake_run):
        result = DeepFriLocalRunner(settings).predict("MKT", "seq1")

    assert captured["argv"][1:5] == [str(predict), "--seq", "MKT", "-ont"]
    assert "--model_config" in captured["argv"]
    assert result.ec_numbers == ["1.1.1.1"]
    assert result.top_score == pytest.approx(0.91)
    assert result.model == "DeepFRI"


def test_clean_is_blocked_instead_of_misreporting_distance_as_confidence(
    tmp_path: Path,
) -> None:
    settings = FunctionPredictionSettings(
        enabled=True,
        backend="clean",
        clean_repo_path=str(tmp_path),
        clean_weights_path=str(tmp_path),
        license_accepted=True,
    )
    client = FunctionPredictionClient(settings)

    ready, blocker = client.readiness()

    assert ready is False
    assert blocker == "unsupported_model_version"
    with pytest.raises(Exception) as raised:
        client.predict_function("MKT", "seq1")
    assert getattr(raised.value, "blocker", "") == "unsupported_model_version"
