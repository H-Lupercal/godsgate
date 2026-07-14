from __future__ import annotations

from dataclasses import dataclass
import csv
import importlib.metadata
import math
from pathlib import Path
import re
import sys
import tempfile

from bioagent.config import FunctionPredictionSettings
from bioagent.integrations.local_models import LocalModelUnavailableError, gpu_available
from bioagent.integrations.model_service import ModelBlocker, ModelServiceRequestError
from bioagent.integrations.process_runner import run_model_process
from bioagent.models import EnzymeFunctionPrediction


@dataclass
class DeepFriLocalRunner:
    settings: FunctionPredictionSettings

    def readiness(self) -> tuple[bool, str | None]:
        if not self.settings.enabled:
            return False, ModelBlocker.DISABLED.value
        if not self.settings.license_accepted:
            return False, ModelBlocker.LICENSE_NOT_ACCEPTED.value
        repo = Path(str(self.settings.deepfri_repo_path or ""))
        if not (repo / "predict.py").is_file():
            return False, ModelBlocker.REPOSITORY_MISSING.value
        if not Path(str(self.settings.deepfri_model_dir or "")).is_dir():
            return False, ModelBlocker.WEIGHTS_MISSING.value
        if not Path(str(self.settings.deepfri_model_config or "")).is_file():
            return False, ModelBlocker.WEIGHTS_MISSING.value
        if str(self.settings.deepfri_ontology or "").lower() not in {"ec", "mf", "bp", "cc"}:
            return False, ModelBlocker.UNSUPPORTED_MODEL_VERSION.value
        if self.settings.needs_gpu and not gpu_available():
            return False, ModelBlocker.GPU_UNAVAILABLE.value
        return True, None

    def predict(self, sequence: str, sequence_id: str) -> EnzymeFunctionPrediction:
        ready, blocker = self.readiness()
        if not ready:
            raise LocalModelUnavailableError(
                f"DeepFRI is unavailable ({blocker}).", blocker=str(blocker)
            )
        repo = Path(self.settings.deepfri_repo_path)
        ontology = str(self.settings.deepfri_ontology).lower()
        with tempfile.TemporaryDirectory(prefix="bioagent-deepfri-") as tempdir:
            prefix = Path(tempdir) / "prediction"
            command = [
                sys.executable,
                str(repo / "predict.py"),
                "--seq",
                sequence,
                "-ont",
                ontology,
                "--model_config",
                self.settings.deepfri_model_config,
                "--output_fn_prefix",
                str(prefix),
                "--verbose",
            ]
            run_model_process(
                command,
                cwd=repo,
                timeout_seconds=self.settings.timeout_seconds,
            )
            suffix = ontology.upper()
            output = prefix.parent / f"{prefix.name}_{suffix}_predictions.csv"
            if not output.is_file():
                raise ModelServiceRequestError(
                    "DeepFRI produced no documented predictions CSV.",
                    blocker=ModelBlocker.OUTPUT_MISSING.value,
                )
            return parse_deepfri_predictions(
                output,
                sequence_id=sequence_id,
                ontology=ontology,
                max_predictions=self.settings.max_ec_predictions,
            )


def parse_deepfri_predictions(
    path: str | Path,
    *,
    sequence_id: str,
    ontology: str,
    max_predictions: int,
) -> EnzymeFunctionPrediction:
    scored: list[tuple[str, float]] = []
    with Path(path).open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            label = str(row.get("GO-term/EC-number") or "").strip()
            score = _finite_score(row.get("Score"))
            if score is None or not _valid_label(label, ontology):
                continue
            scored.append((label.removeprefix("EC:"), score))
    scored.sort(key=lambda item: item[1], reverse=True)
    selected = scored[: max(int(max_predictions), 1)]
    if not selected:
        raise ModelServiceRequestError(
            "DeepFRI returned no valid finite ontology predictions.",
            blocker=ModelBlocker.OUTPUT_INVALID.value,
        )
    scores = dict(selected)
    return EnzymeFunctionPrediction(
        sequence_id=sequence_id,
        ec_numbers=[label for label, _ in selected] if ontology == "ec" else [],
        go_terms=[label for label, _ in selected] if ontology != "ec" else [],
        scores=scores,
        top_score=selected[0][1],
        model="DeepFRI",
        model_version=_deepfri_version(),
        source_url="https://github.com/flatironinstitute/DeepFRI",
    )


def _valid_label(label: str, ontology: str) -> bool:
    if ontology == "ec":
        return bool(re.fullmatch(r"(?:EC:)?\d+(?:\.(?:\d+|-)){3}", label))
    return bool(re.fullmatch(r"GO:\d{7}", label))


def _finite_score(value: object) -> float | None:
    try:
        score = float(value)
    except (TypeError, ValueError):
        return None
    return score if math.isfinite(score) and 0 <= score <= 1 else None


def _deepfri_version() -> str:
    try:
        return importlib.metadata.version("deepfrier")
    except importlib.metadata.PackageNotFoundError:
        return "repository-checkout"
