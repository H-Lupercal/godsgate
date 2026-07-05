from __future__ import annotations

from dataclasses import dataclass
import csv
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
from typing import Any

from bioagent.config import ProteinFeatureSettings
from bioagent.integrations.local_models import LocalModelUnavailableError
from bioagent.integrations.model_service import ModelServiceAuthError, ModelServiceNotFoundError, ModelServiceRequestError
from bioagent.models import LocalizationPrediction, SignalPeptidePrediction, TopologyPrediction
from bioagent.utils import normalize_sequence


@dataclass
class ProteinFeatureClient:
    settings: ProteinFeatureSettings

    def available(self) -> bool:
        return bool(
            self.settings.enabled
            and self.settings.license_accepted
            and str(self.settings.backend or "").lower() == "biolib"
            and _module_available("biolib")
        )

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

    def predict_topology(self, sequence: str, sequence_id: str = "query") -> TopologyPrediction:
        _validate_protein_sequence(sequence)
        output = self._run_biolib_app(self.settings.deeptmhmm_app, sequence, sequence_id)
        return parse_topology_output(output, sequence_id=sequence_id)

    def predict_signal_peptide(self, sequence: str, sequence_id: str = "query") -> SignalPeptidePrediction:
        _validate_protein_sequence(sequence)
        output = self._run_biolib_app(self.settings.signalp_app, sequence, sequence_id)
        return parse_signalp_output(output, sequence_id=sequence_id)

    def predict_localization(self, sequence: str, sequence_id: str = "query") -> LocalizationPrediction:
        _validate_protein_sequence(sequence)
        output = self._run_biolib_app(self.settings.deeploc_app, sequence, sequence_id)
        return parse_localization_output(output, sequence_id=sequence_id)

    def _run_biolib_app(self, app_id: str, sequence: str, sequence_id: str) -> str:
        self._ensure()
        try:
            import biolib  # type: ignore

            with tempfile.TemporaryDirectory(prefix="bioagent-protein-features-") as tempdir:
                fasta = Path(tempdir) / "query.fasta"
                fasta.write_text(f">{sequence_id}\n{normalize_sequence(sequence)}\n", encoding="utf-8")
                app = biolib.load(app_id)
                result = app.cli(args=f"--fasta {fasta}")
                return _result_to_text(result)
        except ModelServiceAuthError:
            raise
        except LocalModelUnavailableError:
            raise
        except Exception as exc:
            message = str(exc)
            if "401" in message or "unauthorized" in message.lower() or "token" in message.lower():
                raise ModelServiceAuthError("BioLib authentication failed. Set GODSGATE_BIOLIB_TOKEN if required.", blocker="auth_required") from exc
            raise ModelServiceRequestError(f"BioLib app '{app_id}' failed: {exc}") from exc


def parse_topology_output(text: str, *, sequence_id: str = "query") -> TopologyPrediction:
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
        return SignalPeptidePrediction(
            sequence_id=sequence_id,
            predicted_type=predicted_type,
            has_signal_peptide=predicted_type.upper() not in {"OTHER", "NO_SP", "NONE", "NON_SP"},
            cleavage_site=_to_int(_first(row, "cleavage_site", "cs_position", "cleavage")),
            probability=_to_float(_first(row, "probability", "score", "confidence")),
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


def _result_to_text(result: Any) -> str:
    if result is None:
        return ""
    if isinstance(result, str):
        return result
    if isinstance(result, bytes):
        return result.decode("utf-8")
    if isinstance(result, dict):
        return json.dumps(result)
    for name in ("stdout", "output", "text"):
        value = getattr(result, name, None)
        if value:
            return str(value)
    return str(result)


def _json_payload(text: str) -> dict[str, Any]:
    try:
        payload = json.loads(str(text or "").strip())
    except Exception:
        return {}
    return dict(payload) if isinstance(payload, dict) else {}


def _tabular_rows(text: str) -> list[dict[str, str]]:
    content = "\n".join(line for line in str(text or "").splitlines() if line.strip() and not line.startswith("#"))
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
