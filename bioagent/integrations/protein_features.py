from __future__ import annotations

from dataclasses import dataclass
import csv
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any

from bioagent.config import ProteinFeatureSettings
from bioagent.integrations.local_models import LocalModelUnavailableError
from bioagent.integrations.model_service import (
    ModelBlocker,
    ModelServiceAuthError,
    ModelServiceNotFoundError,
    ModelServiceRequestError,
    resolve_credential,
)
from bioagent.integrations.process_runner import run_model_process
from bioagent.models import LocalizationPrediction, SignalPeptidePrediction, TopologyPrediction
from bioagent.utils import normalize_sequence


@dataclass
class ProteinFeatureClient:
    settings: ProteinFeatureSettings

    def available(self) -> bool:
        ready, _ = self.readiness()
        return ready

    def readiness(self) -> tuple[bool, str | None]:
        if not self.settings.enabled:
            return False, ModelBlocker.DISABLED.value
        if not self.settings.license_accepted:
            return False, ModelBlocker.LICENSE_NOT_ACCEPTED.value
        if str(self.settings.backend or "").lower() != "biolib":
            return False, ModelBlocker.UNSUPPORTED_MODEL_VERSION.value
        if not _module_available("biolib"):
            return False, ModelBlocker.SDK_MISSING.value
        if not self._token():
            return False, ModelBlocker.CREDENTIAL_MISSING.value
        return True, None

    def localization_readiness(self) -> tuple[bool, str | None]:
        if not self.settings.enabled:
            return False, ModelBlocker.DISABLED.value
        return False, ModelBlocker.UNSUPPORTED_MODEL_VERSION.value

    def _ensure(self) -> None:
        if not self.settings.enabled:
            raise LocalModelUnavailableError(
                "Protein-feature prediction is disabled. Enable protein_features.enabled to use DeepTMHMM/SignalP/DeepLoc.",
                blocker="disabled",
            )
        if not self.settings.license_accepted:
            raise LocalModelUnavailableError(
                "Protein-feature prediction requires acknowledging the current BioLib/DTU runner license in protein_features.license_accepted.",
                blocker="biolib_license_not_accepted",
            )
        if str(self.settings.backend or "").lower() != "biolib":
            raise LocalModelUnavailableError(
                f"Unsupported protein-feature backend '{self.settings.backend}'. Only 'biolib' is implemented.",
                blocker="unsupported_backend",
            )
        if not _module_available("biolib"):
            raise LocalModelUnavailableError(
                "BioLib protein-feature backend is not installed. Install pybiolib and re-run.",
                blocker="pybiolib_not_installed",
            )
        if not self._token():
            raise ModelServiceAuthError(
                "BioLib authentication requires GODSGATE_BIOLIB_TOKEN, BIOLIB_TOKEN, "
                "or protein_features.biolib_token.",
                blocker=ModelBlocker.CREDENTIAL_MISSING.value,
            )

    def predict_topology(self, sequence: str, sequence_id: str = "query") -> TopologyPrediction:
        _validate_protein_sequence(sequence)
        payload = self._run_biolib_operation("deeptmhmm", sequence, sequence_id)
        prediction = parse_topology_output(payload["output_text"], sequence_id=sequence_id)
        return _annotate_prediction(prediction, payload)

    def predict_signal_peptide(self, sequence: str, sequence_id: str = "query") -> SignalPeptidePrediction:
        _validate_protein_sequence(sequence)
        payload = self._run_biolib_operation("signalp", sequence, sequence_id)
        prediction = parse_signalp_output(payload["output_text"], sequence_id=sequence_id)
        return _annotate_prediction(prediction, payload)

    def predict_localization(self, sequence: str, sequence_id: str = "query") -> LocalizationPrediction:
        _validate_protein_sequence(sequence)
        raise ModelServiceRequestError(
            "DeepLoc 2.1 is not published as the configured DTU/DeepLoc-2.1 BioLib app. "
            "No biologically different substitute will be selected automatically.",
            blocker=ModelBlocker.UNSUPPORTED_MODEL_VERSION.value,
        )

    def _run_biolib_operation(
        self,
        operation: str,
        sequence: str,
        sequence_id: str,
    ) -> dict[str, str]:
        self._ensure()
        token = self._token()
        with tempfile.TemporaryDirectory(prefix="bioagent-protein-features-") as tempdir:
            temp_root = Path(tempdir)
            fasta = temp_root / "query.fasta"
            output = temp_root / "result.json"
            fasta_id = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(sequence_id)).strip("_")
            fasta.write_text(
                f">{fasta_id or 'query'}\n{normalize_sequence(sequence)}\n",
                encoding="utf-8",
            )
            worker_env = dict(os.environ)
            worker_env.pop("GODSGATE_BIOLIB_TOKEN", None)
            worker_env["BIOLIB_TOKEN"] = token
            argv = [
                sys.executable,
                "-m",
                "bioagent.integrations.biolib_worker",
                "--operation",
                operation,
                "--input-fasta",
                str(fasta),
                "--output-json",
                str(output),
            ]
            try:
                run_model_process(
                    argv,
                    cwd=Path(__file__).resolve().parents[2],
                    timeout_seconds=self.settings.timeout_seconds,
                    env=worker_env,
                    secrets=(token,),
                    required_outputs=(output,),
                )
            except ModelServiceRequestError as exc:
                message = str(exc)
                lowered = message.lower()
                if any(marker in lowered for marker in ("401", "403", "unauthorized")):
                    raise ModelServiceAuthError(
                        "BioLib authentication was rejected. Refresh BIOLIB_TOKEN or "
                        "GODSGATE_BIOLIB_TOKEN.",
                        blocker=ModelBlocker.CREDENTIAL_REJECTED.value,
                    ) from exc
                raise
            try:
                payload = json.loads(output.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ModelServiceRequestError(
                    "BioLib worker returned an invalid result envelope.",
                    blocker=ModelBlocker.OUTPUT_INVALID.value,
                ) from exc
            if (
                not isinstance(payload, dict)
                or payload.get("operation") != operation
                or not str(payload.get("output_text") or "").strip()
            ):
                raise ModelServiceRequestError(
                    "BioLib worker result did not match the requested operation.",
                    blocker=ModelBlocker.OUTPUT_INVALID.value,
                )
            return {str(key): str(value) for key, value in payload.items()}

    def _token(self) -> str:
        return resolve_credential(
            self.settings.biolib_token,
            ("GODSGATE_BIOLIB_TOKEN", "BIOLIB_TOKEN"),
        )


def parse_topology_output(text: str, *, sequence_id: str = "query") -> TopologyPrediction:
    three_line = _parse_deeptmhmm_three_line(text)
    if three_line is not None:
        predicted_type, topology = three_line
        return TopologyPrediction(
            sequence_id=sequence_id,
            predicted_type=predicted_type,
            topology=topology,
            n_transmembrane_regions=_count_topology_regions(topology),
            probability=None,
            model="DeepTMHMM",
            source_url="https://biolib.com/DTU/DeepTMHMM/",
        )
    payload = _json_payload(text)
    if payload:
        predicted_type = str(_first(payload, "predicted_type", "type", "prediction", "class") or "")
        topology = str(_first(payload, "topology", "topology_string") or "")
        probability = _to_float(_first(payload, "probability", "score", "confidence"))
        n_regions = _to_int(_first(payload, "n_transmembrane_regions", "tm_regions", "n_tm"))
        if n_regions is None:
            n_regions = topology.upper().count("TM")
        if predicted_type:
            return TopologyPrediction(
                sequence_id=sequence_id,
                predicted_type=predicted_type,
                topology=topology,
                n_transmembrane_regions=int(n_regions or 0),
                probability=probability,
                model=str(payload.get("model") or "DeepTMHMM"),
                model_version=str(payload.get("model_version") or ""),
                source_url=str(payload.get("source_url") or ""),
            )
    rows = _tabular_rows(text)
    for row in rows:
        predicted_type = str(_first(row, "predicted_type", "type", "prediction", "class") or "")
        if not predicted_type:
            continue
        topology = str(_first(row, "topology", "topology_string") or "")
        probability = _to_float(_first(row, "probability", "score", "confidence"))
        n_regions = _to_int(_first(row, "n_transmembrane_regions", "tm_regions", "n_tm"))
        return TopologyPrediction(sequence_id=sequence_id, predicted_type=predicted_type, topology=topology, n_transmembrane_regions=int(n_regions or 0), probability=probability)
    raise ModelServiceNotFoundError("DeepTMHMM returned no parseable topology prediction.")


def parse_signalp_output(text: str, *, sequence_id: str = "query") -> SignalPeptidePrediction:
    payload = _json_payload(text)
    if payload:
        predicted_type = str(_first(payload, "predicted_type", "type", "prediction", "class") or "")
        probability = _to_float(_first(payload, "probability", "score", "confidence"))
        cleavage = _to_int(_first(payload, "cleavage_site", "cs_position", "cleavage"))
        if predicted_type:
            return SignalPeptidePrediction(
                sequence_id=sequence_id,
                predicted_type=predicted_type,
                has_signal_peptide=predicted_type.upper() not in {"OTHER", "NO_SP", "NONE", "NON_SP"},
                cleavage_site=cleavage,
                probability=probability,
                model=str(payload.get("model") or "SignalP-6.0"),
                model_version=str(payload.get("model_version") or ""),
                source_url=str(payload.get("source_url") or ""),
            )
    for row in _tabular_rows(text):
        predicted_type = str(_first(row, "predicted_type", "type", "prediction", "class") or "")
        if not predicted_type:
            continue
        probability = _to_float(_first(row, "probability", "score", "confidence"))
        if probability is None:
            probability = _signalp_class_probability(row, predicted_type)
        return SignalPeptidePrediction(
            sequence_id=sequence_id,
            predicted_type=predicted_type,
            has_signal_peptide=predicted_type.upper() not in {"OTHER", "NO_SP", "NONE", "NON_SP"},
            cleavage_site=_cleavage_position(
                _first(
                    row,
                    "cleavage_site",
                    "cs_position",
                    "CS Position",
                    "cleavage",
                )
            ),
            probability=probability,
            model="SignalP-6.0",
            source_url="https://biolib.com/DTU/SignalP-6/",
        )
    raise ModelServiceNotFoundError("SignalP returned no parseable signal peptide prediction.")


def parse_localization_output(text: str, *, sequence_id: str = "query") -> LocalizationPrediction:
    payload = _json_payload(text)
    if payload:
        likelihoods = {str(key): float(value) for key, value in dict(payload.get("likelihoods") or {}).items() if _to_float(value) is not None}
        top = str(_first(payload, "top_localization", "localization", "prediction", "class") or "")
        if not top and likelihoods:
            top = max(likelihoods, key=likelihoods.get)
        probability = _to_float(_first(payload, "probability", "score", "confidence")) or (likelihoods.get(top) if top else None)
        if top:
            return LocalizationPrediction(
                sequence_id=sequence_id,
                top_localization=top,
                likelihoods=likelihoods,
                signals=[str(item) for item in list(payload.get("signals", []) or [])],
                probability=probability,
                model=str(payload.get("model") or "DeepLoc-2.1"),
                model_version=str(payload.get("model_version") or ""),
                source_url=str(payload.get("source_url") or ""),
            )
    for row in _tabular_rows(text):
        top = str(_first(row, "top_localization", "localization", "prediction", "class") or "")
        likelihoods = {
            str(key): float(value)
            for key, value in row.items()
            if key not in {"sequence_id", "id", "top_localization", "localization", "prediction", "class", "signals"}
            and _to_float(value) is not None
        }
        if not top and likelihoods:
            top = max(likelihoods, key=likelihoods.get)
        if top:
            return LocalizationPrediction(
                sequence_id=sequence_id,
                top_localization=top,
                likelihoods=likelihoods,
                signals=[item.strip() for item in str(row.get("signals", "")).split(";") if item.strip()],
                probability=_to_float(_first(row, "probability", "score", "confidence")) or likelihoods.get(top),
            )
    raise ModelServiceNotFoundError("DeepLoc returned no parseable localization prediction.")


def _module_available(name: str) -> bool:
    if name in sys.modules:
        return True
    return importlib.util.find_spec(name) is not None


def _validate_protein_sequence(sequence: str) -> str:
    normalized = normalize_sequence(sequence)
    if not normalized:
        raise ValueError("protein sequence is required.")
    if any(char not in "ABCDEFGHIKLMNPQRSTVWXYZJUO*" for char in normalized):
        raise ValueError("protein sequence contains unsupported characters.")
    return normalized


def _json_payload(text: str) -> dict[str, Any]:
    try:
        payload = json.loads(str(text or "").strip())
    except Exception:
        return {}
    return dict(payload) if isinstance(payload, dict) else {}


def _tabular_rows(text: str) -> list[dict[str, str]]:
    lines: list[str] = []
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            candidate = line.lstrip("# ")
            if not lines and ("\t" in candidate or "," in candidate):
                lines.append(candidate)
            continue
        lines.append(line)
    content = "\n".join(lines)
    if not content:
        return []
    sample = content.splitlines()[0]
    dialect = "excel-tab" if "\t" in sample else "excel"
    try:
        return [dict(row) for row in csv.DictReader(io.StringIO(content), dialect=dialect)]
    except Exception:
        return []


def _first(payload: dict[str, Any], *names: str) -> Any:
    lowered = {str(key).lower(): value for key, value in payload.items()}
    for name in names:
        if name in payload:
            return payload[name]
        if name.lower() in lowered:
            return lowered[name.lower()]
    return None


def _to_float(value: Any) -> float | None:
    try:
        if value in (None, ""):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_int(value: Any) -> int | None:
    try:
        if value in (None, ""):
            return None
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _parse_deeptmhmm_three_line(text: str) -> tuple[str, str] | None:
    lines = [line.strip() for line in str(text or "").splitlines() if line.strip()]
    if len(lines) < 3 or not lines[0].startswith(">"):
        return None
    topology = lines[2]
    if not topology or not re.fullmatch(r"[A-Za-z]+", topology):
        return None
    header = lines[0][1:]
    predicted_type = header.rsplit("|", 1)[-1].strip() if "|" in header else ""
    if not predicted_type:
        return None
    return predicted_type, topology


def _count_topology_regions(topology: str) -> int:
    normalized = str(topology or "").upper()
    return len(re.findall(r"M+", normalized))


def _signalp_class_probability(row: dict[str, Any], predicted_type: str) -> float | None:
    predicted = predicted_type.upper()
    for key, value in row.items():
        normalized = str(key).upper()
        if predicted == "OTHER" and normalized == "OTHER":
            return _to_float(value)
        if predicted != "OTHER" and normalized.startswith(predicted):
            return _to_float(value)
    return None


def _cleavage_position(value: Any) -> int | None:
    numeric = _to_int(value)
    if numeric is not None:
        return numeric
    match = re.search(r"(?:CS\s+pos:\s*)?(\d+)(?:-\d+)?", str(value or ""), re.I)
    return int(match.group(1)) if match else None


def _annotate_prediction(prediction: Any, payload: dict[str, str]) -> Any:
    prediction.model_version = str(payload.get("app_version") or "")
    app_id = str(payload.get("app_id") or "")
    if app_id:
        prediction.source_url = f"https://biolib.com/{app_id}/"
    return prediction
