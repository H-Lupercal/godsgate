from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Callable
import urllib.error

from bioagent.config import BioNeMoSettings
from bioagent.integrations.alphafold import validate_structure_text
from bioagent.integrations.model_service import (
    ModelBlocker,
    ModelServiceAuthError,
    ModelServiceDisabledError,
    ModelServiceRequestError,
    auth_blocker,
    bearer_headers,
    remote_readiness,
    require_credential,
)
from bioagent.models import ComplexPrediction, GenomicScore, PredictedStructure
from bioagent.utils import http_post_json


@dataclass(frozen=True)
class NimOperation:
    """A single verified synchronous NVIDIA NIM operation contract."""

    name: str
    path_setting: str
    request_builder: Callable[[dict], dict]
    response_parser: Callable[[dict, dict], object]
    async_mode: bool = False


def _safe_request_id(value: object, *, fallback: str) -> str:
    normalized = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(value or "").strip()).strip("-")
    return (normalized or fallback)[:128]


def _build_boltz2_request(inputs: dict) -> dict:
    components = list(inputs.get("components") or [])
    polymers: list[dict] = []
    ligands: list[dict] = []
    predict_affinity = bool(inputs.get("predict_affinity", True))
    for raw in components:
        item = dict(raw)
        if str(item.get("sequence") or "").strip():
            polymer = {
                "id": str(item.get("id") or chr(ord("A") + len(polymers))),
                "sequence": str(item["sequence"]).strip(),
                "molecule_type": str(item.get("molecule_type") or "protein").lower(),
            }
            polymers.append(polymer)
            continue
        if str(item.get("smiles") or item.get("ccd") or "").strip():
            ligand = {"id": str(item.get("id") or f"L{len(ligands) + 1}")}
            if str(item.get("smiles") or "").strip():
                ligand["smiles"] = str(item["smiles"]).strip()
            else:
                ligand["ccd"] = str(item["ccd"]).strip()
            ligand["predict_affinity"] = predict_affinity
            ligands.append(ligand)
    if not polymers:
        raise ValueError("Boltz-2 requires at least one polymer sequence.")
    return {"polymers": polymers, "ligands": ligands, "output_format": "mmcif"}


def _build_openfold3_request(inputs: dict) -> dict:
    sequence = str(inputs.get("sequence") or "").strip()
    if not sequence:
        raise ValueError("protein sequence is required.")
    query_id = _safe_request_id(inputs.get("query_id"), fallback="query")
    return {
        "request_id": query_id,
        "inputs": [
            {
                "input_id": query_id,
                "molecules": [{"type": "protein", "id": "A", "sequence": sequence}],
                "output_format": "cif",
            }
        ],
    }


def _parse_boltz2_operation(payload: dict, inputs: dict) -> ComplexPrediction:
    return parse_complex_response(
        payload,
        query_id=str(inputs.get("query_id") or "complex"),
        components=list(inputs.get("components") or []),
    )


def _parse_openfold3_operation(payload: dict, inputs: dict) -> PredictedStructure:
    return parse_structure_response(
        payload,
        query_id=str(inputs.get("query_id") or "query"),
        model="OpenFold3",
    )


BOLTZ2_OPERATION = NimOperation(
    name="Boltz-2",
    path_setting="boltz2_path",
    request_builder=_build_boltz2_request,
    response_parser=_parse_boltz2_operation,
)
OPENFOLD3_OPERATION = NimOperation(
    name="OpenFold3",
    path_setting="openfold3_path",
    request_builder=_build_openfold3_request,
    response_parser=_parse_openfold3_operation,
)


@dataclass
class BioNeMoClient:
    settings: BioNeMoSettings

    def available(self) -> bool:
        ready, _ = self.readiness()
        return ready

    def readiness(self) -> tuple[bool, str | None]:
        return remote_readiness(
            enabled=self.settings.enabled,
            has_credential=bool(str(self.settings.api_key or "").strip()),
        )

    def genomic_scoring_readiness(self) -> tuple[bool, str | None]:
        if not self.settings.enabled:
            return False, ModelBlocker.DISABLED.value
        return False, ModelBlocker.UNSUPPORTED_MODEL_VERSION.value

    def predict_complex(
        self,
        components: list[dict],
        *,
        predict_affinity: bool = True,
        query_id: str = "complex",
    ) -> ComplexPrediction:
        result = self._execute(
            BOLTZ2_OPERATION,
            {
                "components": [dict(item) for item in components],
                "predict_affinity": predict_affinity,
                "query_id": query_id,
            },
        )
        assert isinstance(result, ComplexPrediction)
        return result

    def fold(self, sequence: str, *, query_id: str = "query") -> PredictedStructure:
        result = self._execute(
            OPENFOLD3_OPERATION,
            {"sequence": sequence, "query_id": query_id},
        )
        assert isinstance(result, PredictedStructure)
        return result

    def score_genomic(self, sequence: str, *, query_id: str = "variant") -> GenomicScore:
        if not str(sequence or "").strip():
            raise ValueError("sequence is required.")
        raise ModelServiceRequestError(
            "Evo 2's documented generate and forward endpoints do not define a genomic "
            "variant scoring contract. Choose and validate a scientific scoring method "
            "before enabling this operation.",
            blocker=ModelBlocker.UNSUPPORTED_MODEL_VERSION.value,
        )

    def _execute(self, operation: NimOperation, inputs: dict) -> object:
        if not self.settings.enabled:
            raise ModelServiceDisabledError("NVIDIA NIM is disabled.")
        if operation.async_mode:
            raise ModelServiceRequestError(
                f"{operation.name} is not configured with a verified synchronous contract.",
                blocker=ModelBlocker.UNSUPPORTED_MODEL_VERSION.value,
            )
        token = require_credential(
            self.settings.api_key,
            service="NVIDIA NIM",
            env_var="GODSGATE_NGC_API_KEY",
            console_url="https://build.nvidia.com/explore/biology",
        )
        path = str(getattr(self.settings, operation.path_setting) or "")
        url = self.settings.base_url.rstrip("/") + "/" + path.lstrip("/")
        payload = operation.request_builder(inputs)
        try:
            response = http_post_json(
                url,
                payload,
                timeout=self.settings.timeout_seconds,
                headers=bearer_headers(token),
            )
        except urllib.error.HTTPError as exc:
            blocker = auth_blocker(exc.code)
            if exc.code in {401, 403}:
                raise ModelServiceAuthError(
                    f"NVIDIA NIM authentication failed with HTTP {exc.code}.",
                    blocker=blocker,
                ) from exc
            raise ModelServiceRequestError(
                f"NVIDIA NIM {operation.name} request failed with HTTP {exc.code}.",
                status=exc.code,
                blocker=blocker,
            ) from exc
        except Exception as exc:
            raise ModelServiceRequestError(
                f"NVIDIA NIM {operation.name} request failed: {exc}",
                blocker=ModelBlocker.PROVIDER_UNAVAILABLE.value,
            ) from exc
        if not isinstance(response, dict):
            raise ModelServiceRequestError(
                f"NVIDIA NIM {operation.name} returned a non-object JSON response.",
                blocker=ModelBlocker.RESPONSE_SCHEMA_CHANGED.value,
            )
        return operation.response_parser(response, inputs)


def parse_complex_response(
    payload: dict,
    *,
    query_id: str = "complex",
    components: list[dict] | None = None,
) -> ComplexPrediction:
    if not isinstance(payload, dict) or "structures" not in payload:
        raise _schema_error("Boltz-2 response did not contain the documented structures field.")
    structures = payload.get("structures")
    if not isinstance(structures, list) or not structures or not isinstance(structures[0], dict):
        raise _schema_error("Boltz-2 response structures field was malformed or empty.")
    structure = dict(structures[0])
    structure_text = str(structure.get("structure") or "")
    structure_format = str(structure.get("format") or "mmcif").lower()
    if not structure_text:
        raise _schema_error("Boltz-2 response structure did not include coordinate text.")
    validate_structure_text(structure_text, structure_format)

    affinity_value = _to_float(payload.get("affinity_pred_value"))
    affinity_probability = _to_float(payload.get("affinity_probability_binary"))
    affinities = payload.get("affinities")
    if affinities is not None:
        if not isinstance(affinities, dict):
            raise _schema_error("Boltz-2 response affinities field was not an object.")
        affinity_record = next(
            (value for value in affinities.values() if isinstance(value, dict)),
            None,
        )
        if affinity_record is not None:
            affinity_value = _first_float(affinity_record.get("affinity_pred_value"))
            affinity_probability = _first_float(
                affinity_record.get("affinity_probability_binary")
            )

    return ComplexPrediction(
        query_id=query_id,
        structure_format=structure_format,
        structure_text=structure_text,
        mean_confidence=_mean_confidence(payload.get("confidence_scores")),
        affinity_pred_value=affinity_value,
        affinity_probability_binary=affinity_probability,
        components=[dict(item) for item in list(components or [])],
        model="Boltz-2",
        model_version="2.2.1",
        source_url="https://build.nvidia.com/mit/boltz2/modelcard",
    )


def parse_structure_response(
    payload: dict,
    *,
    query_id: str = "query",
    model: str = "OpenFold3",
) -> PredictedStructure:
    if not isinstance(payload, dict) or "outputs" not in payload:
        raise _schema_error("OpenFold3 response did not contain the documented outputs field.")
    outputs = payload.get("outputs")
    if not isinstance(outputs, list) or not outputs or not isinstance(outputs[0], dict):
        raise _schema_error("OpenFold3 response outputs field was malformed or empty.")
    output = dict(outputs[0])
    ranked = output.get("structures_with_scores")
    if not isinstance(ranked, list) or not ranked or not isinstance(ranked[0], dict):
        raise _schema_error(
            "OpenFold3 response did not include a ranked structures_with_scores result."
        )
    structure = dict(ranked[0])
    structure_text = str(structure.get("structure") or "")
    structure_format = str(structure.get("format") or "").lower()
    if not structure_text or structure_format not in {"cif", "mmcif", "pdb"}:
        raise _schema_error("OpenFold3 result did not include valid structure and format fields.")
    validate_structure_text(structure_text, structure_format)
    confidence = _unit_confidence(structure.get("complex_plddt_score"))
    return PredictedStructure(
        query_id=query_id,
        structure_format=structure_format,
        structure_text=structure_text,
        mean_plddt=confidence,
        model=model,
        model_version="1.5.0",
        source_url="https://build.nvidia.com/openfold/openfold3/modelcard",
    )


def parse_genomic_response(payload: dict, *, query_id: str = "variant") -> GenomicScore:
    del payload, query_id
    raise ModelServiceRequestError(
        "Evo 2 generation output is not a documented genomic scoring response.",
        blocker=ModelBlocker.UNSUPPORTED_MODEL_VERSION.value,
    )


def _schema_error(message: str) -> ModelServiceRequestError:
    return ModelServiceRequestError(
        message,
        blocker=ModelBlocker.RESPONSE_SCHEMA_CHANGED.value,
    )


def _mean_confidence(value: object) -> float | None:
    if not isinstance(value, list):
        return _unit_confidence(value)
    numeric = [_unit_confidence(item.get("score") if isinstance(item, dict) else item) for item in value]
    present = [item for item in numeric if item is not None]
    return sum(present) / len(present) if present else None


def _unit_confidence(value: object) -> float | None:
    number = _to_float(value)
    if number is None or not math.isfinite(number):
        return None
    return number / 100.0 if number > 1.0 else number


def _first_float(value: object) -> float | None:
    if isinstance(value, list):
        return _to_float(value[0]) if value else None
    return _to_float(value)


def _to_float(value: object) -> float | None:
    try:
        if value in (None, "") or isinstance(value, bool):
            return None
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None
