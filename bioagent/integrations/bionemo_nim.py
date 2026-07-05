from __future__ import annotations

from dataclasses import dataclass
import time
import urllib.error
import urllib.parse

from bioagent.config import BioNeMoSettings
from bioagent.integrations.model_service import (
    ModelServiceAuthError,
    ModelServiceDisabledError,
    ModelServiceNotFoundError,
    ModelServiceRequestError,
    auth_blocker,
    bearer_headers,
    remote_readiness,
    require_credential,
)
from bioagent.models import ComplexPrediction, GenomicScore, PredictedStructure
from bioagent.utils import http_get_json, http_post_json


@dataclass
class BioNeMoClient:
    settings: BioNeMoSettings

    def available(self) -> bool:
        ready, _ = self.readiness()
        return ready

    def readiness(self) -> tuple[bool, str | None]:
        return remote_readiness(enabled=self.settings.enabled, has_credential=bool(str(self.settings.api_key or "").strip()))

    def predict_complex(
        self,
        components: list[dict],
        *,
        predict_affinity: bool = True,
        query_id: str = "complex",
    ) -> ComplexPrediction:
        payload = {
            "polymers": [dict(item) for item in components if str(dict(item).get("sequence") or "").strip()],
            "ligands": [dict(item) for item in components if str(dict(item).get("smiles") or "").strip()],
            "predict_affinity": bool(predict_affinity),
            "output_format": "mmcif",
        }
        response = self._post(self.settings.boltz2_path, payload)
        return parse_complex_response(response, query_id=query_id, components=components)

    def fold(self, sequence: str, *, query_id: str = "query") -> PredictedStructure:
        if not str(sequence or "").strip():
            raise ValueError("protein sequence is required.")
        response = self._post(self.settings.openfold3_path, {"sequence": str(sequence).strip(), "output_format": "mmcif"})
        return parse_structure_response(response, query_id=query_id, model="OpenFold3")

    def score_genomic(self, sequence: str, *, query_id: str = "variant") -> GenomicScore:
        if not str(sequence or "").strip():
            raise ValueError("sequence is required.")
        response = self._post(self.settings.evo2_path, {"sequence": str(sequence).strip()})
        return parse_genomic_response(response, query_id=query_id)

    def _post(self, path: str, payload: dict) -> dict:
        if not self.settings.enabled:
            raise ModelServiceDisabledError("BioNeMo NIM is disabled.")
        token = require_credential(
            self.settings.api_key,
            service="NVIDIA BioNeMo NIM",
            env_var="GODSGATE_NGC_API_KEY",
            console_url="https://build.nvidia.com/explore/biology",
        )
        url = self.settings.base_url.rstrip("/") + "/" + str(path or "").lstrip("/")
        try:
            response = http_post_json(url, payload, timeout=self.settings.timeout_seconds, headers=bearer_headers(token))
        except urllib.error.HTTPError as exc:
            blocker = auth_blocker(exc.code)
            if exc.code in {401, 403}:
                raise ModelServiceAuthError(f"BioNeMo NIM authentication failed with HTTP {exc.code}.", blocker=blocker) from exc
            raise ModelServiceRequestError(f"BioNeMo NIM request failed with HTTP {exc.code}.", status=exc.code) from exc
        except Exception as exc:
            raise ModelServiceRequestError(f"BioNeMo NIM request failed: {exc}") from exc
        if isinstance(response, dict) and _is_async_envelope(response):
            return self._poll(response, token)
        if not isinstance(response, dict):
            raise ModelServiceRequestError("BioNeMo NIM returned a non-object JSON response.")
        return response

    def _poll(self, response: dict, token: str) -> dict:
        status_url = str(response.get("status_url") or response.get("statusUrl") or response.get("poll_url") or response.get("pollUrl") or "")
        if not status_url:
            raise ModelServiceRequestError("BioNeMo NIM async response did not include a status URL.")
        if status_url.startswith("/"):
            status_url = self.settings.base_url.rstrip("/") + status_url
        deadline = time.monotonic() + self.settings.timeout_seconds
        last_state = str(response.get("status") or response.get("state") or "")
        while time.monotonic() < deadline:
            time.sleep(max(int(self.settings.poll_interval_seconds), 1))
            try:
                payload = http_get_json(status_url, timeout=self.settings.timeout_seconds, headers=bearer_headers(token))
            except urllib.error.HTTPError as exc:
                blocker = auth_blocker(exc.code)
                if exc.code in {401, 403}:
                    raise ModelServiceAuthError(f"BioNeMo NIM polling authentication failed with HTTP {exc.code}.", blocker=blocker) from exc
                raise ModelServiceRequestError(f"BioNeMo NIM polling failed with HTTP {exc.code}.", status=exc.code) from exc
            except Exception:
                continue
            if not isinstance(payload, dict):
                continue
            last_state = str(payload.get("status") or payload.get("state") or "")
            normalized = last_state.upper()
            if normalized in {"COMPLETE", "COMPLETED", "SUCCEEDED", "SUCCESS", "DONE"}:
                result_url = str(payload.get("result_url") or payload.get("resultUrl") or "")
                if result_url:
                    if result_url.startswith("/"):
                        result_url = self.settings.base_url.rstrip("/") + result_url
                    result = http_get_json(result_url, timeout=self.settings.timeout_seconds, headers=bearer_headers(token))
                    if isinstance(result, dict):
                        return result
                return dict(payload.get("result") or payload)
            if normalized in {"ERROR", "FAILED", "CANCELLED"}:
                raise ModelServiceRequestError(f"BioNeMo NIM async job failed (status={last_state}).")
        raise ModelServiceRequestError(f"BioNeMo NIM async job timed out (last_status={last_state}).")


def parse_complex_response(payload: dict, *, query_id: str = "complex", components: list[dict] | None = None) -> ComplexPrediction:
    structures = list(payload.get("structures", []) or [])
    structure = dict(structures[0] or {}) if structures else {}
    structure_text = str(structure.get("structure") or structure.get("text") or payload.get("structure") or "")
    if not structure_text:
        raise ModelServiceNotFoundError("BioNeMo Boltz-2 response contained no structure.")
    confidence = _mean_confidence(payload.get("confidence_scores") or payload.get("confidence") or payload.get("plddt"))
    return ComplexPrediction(
        query_id=query_id,
        structure_format=str(structure.get("format") or payload.get("structure_format") or "mmcif"),
        structure_text=structure_text,
        mean_confidence=confidence,
        affinity_pred_value=_to_float(payload.get("affinity_pred_value")),
        affinity_probability_binary=_to_float(payload.get("affinity_probability_binary")),
        components=[dict(item) for item in list(components or [])],
        model=str(payload.get("model") or "Boltz-2"),
        model_version=str(payload.get("model_version") or payload.get("version") or ""),
        source_url=str(payload.get("source_url") or "https://build.nvidia.com/mit/boltz2/modelcard"),
    )


def parse_structure_response(payload: dict, *, query_id: str = "query", model: str = "OpenFold3") -> PredictedStructure:
    structures = list(payload.get("structures", []) or [])
    structure = dict(structures[0] or {}) if structures else {}
    structure_text = str(structure.get("structure") or structure.get("text") or payload.get("structure") or "")
    if not structure_text:
        raise ModelServiceNotFoundError(f"{model} response contained no structure.")
    confidence = _mean_confidence(payload.get("confidence_scores") or payload.get("mean_plddt") or payload.get("plddt"))
    return PredictedStructure(
        query_id=query_id,
        structure_format=str(structure.get("format") or payload.get("structure_format") or "mmcif"),
        structure_text=structure_text,
        mean_plddt=confidence,
        model=str(payload.get("model") or model),
        model_version=str(payload.get("model_version") or payload.get("version") or ""),
        source_url=str(payload.get("source_url") or ""),
    )


def parse_genomic_response(payload: dict, *, query_id: str = "variant") -> GenomicScore:
    score_name = str(payload.get("score_name") or payload.get("metric") or "model_score")
    score_value = _to_float(payload.get("score_value") or payload.get("score") or payload.get("delta_likelihood"))
    if score_value is None and not payload:
        raise ModelServiceNotFoundError("Evo 2 response contained no score.")
    return GenomicScore(
        query_id=query_id,
        score_name=score_name,
        score_value=score_value,
        detail=dict(payload),
        model=str(payload.get("model") or "Evo 2"),
        model_version=str(payload.get("model_version") or payload.get("version") or ""),
        source_url=str(payload.get("source_url") or "https://build.nvidia.com/explore/biology"),
    )


def _is_async_envelope(payload: dict) -> bool:
    status = str(payload.get("status") or payload.get("state") or "").upper()
    return bool(status in {"PENDING", "RUNNING", "QUEUED", "SUBMITTED"} or payload.get("status_url") or payload.get("poll_url"))


def _mean_confidence(value: object) -> float | None:
    if isinstance(value, list):
        values = [_to_float(item.get("score") if isinstance(item, dict) else item) for item in value]
        numeric = [item for item in values if item is not None]
        if not numeric:
            return None
        mean = sum(numeric) / len(numeric)
    else:
        mean = _to_float(value)
    if mean is None:
        return None
    return mean / 100.0 if mean > 1.0 else mean


def _to_float(value: object) -> float | None:
    try:
        if value in (None, ""):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None
