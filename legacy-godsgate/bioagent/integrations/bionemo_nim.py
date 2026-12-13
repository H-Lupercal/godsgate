from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Callable
import urllib.error

from bioagent.config import BioNeMoSettings, NimEndpointSettings
from bioagent.integrations.alphafold import validate_structure_text
from bioagent.integrations.model_service import (
    ModelBlocker,
    ModelLifecycleState,
    ModelServiceAuthError,
    ModelServiceDisabledError,
    ModelServiceRequestError,
    CapabilityReadiness,
    auth_blocker,
    bearer_headers,
    require_credential,
)
from bioagent.models import ComplexPrediction, GenomicScore, PredictedStructure
from bioagent.utils import http_get_json, http_post_json


@dataclass(frozen=True)
class NimOperation:
    """A single verified synchronous NVIDIA NIM operation contract."""

    name: str
    endpoint_name: str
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
                "molecules": [
                    {
                        "type": "protein",
                        "id": "A",
                        "sequence": sequence,
                        "msa": {
                            "main": {
                                "a3m": {
                                    "alignment": f">query\n{sequence}",
                                    "format": "a3m",
                                }
                            }
                        },
                    }
                ],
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
    endpoint_name="boltz2",
    request_builder=_build_boltz2_request,
    response_parser=_parse_boltz2_operation,
)
OPENFOLD3_OPERATION = NimOperation(
    name="OpenFold3",
    endpoint_name="openfold3",
    request_builder=_build_openfold3_request,
    response_parser=_parse_openfold3_operation,
)


@dataclass
class BioNeMoClient:
    settings: BioNeMoSettings

    def available(self) -> bool:
        ready, _ = self.readiness()
        return ready

    def readiness(self) -> CapabilityReadiness:
        """Compatibility readiness for the primary Boltz-2 operation.

        Exact capability rows call :meth:`operation_readiness` with their own
        operation name so one healthy NIM can never make another appear ready.
        """

        return self.operation_readiness("boltz2")

    def operation_readiness(
        self,
        operation_name: str,
        *,
        live: bool = False,
        request_json: Callable[..., object] | None = None,
    ) -> CapabilityReadiness:
        endpoint = self._endpoint(operation_name)
        if not self.settings.enabled or not endpoint.enabled:
            return CapabilityReadiness.blocked(
                ModelBlocker.DISABLED,
                detail=f"NVIDIA NIM operation {operation_name} is disabled.",
                provider="nvidia",
                backend=operation_name,
            )
        if not str(endpoint.base_url or "").strip():
            blocker = (
                ModelBlocker.MANAGED_ENDPOINT_MISSING
                if endpoint.deployment_kind == "managed"
                else ModelBlocker.PROVIDER_UNAVAILABLE
            )
            return CapabilityReadiness.blocked(
                blocker,
                detail=(
                    f"Deploy {operation_name} to the hosted model gateway and configure its HTTPS URL."
                    if blocker == ModelBlocker.MANAGED_ENDPOINT_MISSING
                    else f"Configure the hosted endpoint URL for {operation_name}."
                ),
                provider="nvidia" if endpoint.deployment_kind == "hosted" else "modal",
                backend=operation_name,
            )
        if endpoint.auth_mode == "bearer" and not str(self.settings.api_key or "").strip():
            return CapabilityReadiness.blocked(
                ModelBlocker.CREDENTIAL_MISSING,
                detail=f"Set {endpoint.credential_env} for NVIDIA {operation_name}.",
                provider="nvidia",
                backend=operation_name,
            )
        if not live:
            return CapabilityReadiness(
                state=ModelLifecycleState.CONFIGURED,
                ready_local=False,
                configured=True,
                blocker=ModelBlocker.LIVE_PROBE_UNSUPPORTED.value,
                detail="Run the hosted doctor to probe this exact NIM endpoint.",
                provider="nvidia" if endpoint.deployment_kind == "hosted" else "modal",
                backend=operation_name,
                model=endpoint.model_version,
                remote_data=True,
                accelerator="provider-managed",
            )
        if not str(endpoint.health_path or "").strip():
            return CapabilityReadiness(
                state=ModelLifecycleState.CONFIGURED,
                ready_local=False,
                configured=True,
                blocker=ModelBlocker.LIVE_PROBE_UNSUPPORTED.value,
                detail=(
                    "NVIDIA does not document a zero-workload health route for this "
                    "hosted operation; run its explicit workload smoke test."
                ),
                provider="nvidia" if endpoint.deployment_kind == "hosted" else "modal",
                backend=operation_name,
                model=endpoint.model_version,
                remote_data=True,
                accelerator="provider-managed",
            )
        requester = request_json or _health_request
        headers = self._headers(endpoint)
        url = endpoint.base_url.rstrip("/") + "/" + endpoint.health_path.lstrip("/")
        try:
            response = requester(
                method="GET",
                url=url,
                headers=headers,
                payload=None,
                timeout=self.settings.timeout_seconds,
            )
            if not isinstance(response, dict):
                raise ModelServiceRequestError(
                    f"NVIDIA {operation_name} readiness response was not a JSON object.",
                    blocker=ModelBlocker.RESPONSE_SCHEMA_CHANGED.value,
                )
        except urllib.error.HTTPError as exc:
            blocker = ModelBlocker.CREDENTIAL_REJECTED if exc.code in {401, 403} else ModelBlocker.PROVIDER_UNAVAILABLE
            return CapabilityReadiness.blocked(
                blocker,
                detail=f"NVIDIA {operation_name} health probe failed with HTTP {exc.code}.",
                provider="nvidia",
                backend=operation_name,
            )
        except Exception as exc:
            return CapabilityReadiness.blocked(
                ModelBlocker.RESPONSE_SCHEMA_CHANGED
                if getattr(exc, "blocker", "") == ModelBlocker.RESPONSE_SCHEMA_CHANGED.value
                else ModelBlocker.PROVIDER_UNAVAILABLE,
                detail=f"NVIDIA {operation_name} health probe failed.",
                provider="nvidia",
                backend=operation_name,
            )
        return CapabilityReadiness.live_ready(
            provider="nvidia" if endpoint.deployment_kind == "hosted" else "modal",
            backend=operation_name,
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
        endpoint = self._endpoint(operation.endpoint_name)
        if not endpoint.enabled:
            raise ModelServiceDisabledError(f"NVIDIA NIM {operation.name} is disabled.")
        if not endpoint.base_url.strip():
            raise ModelServiceRequestError(
                f"NVIDIA NIM {operation.name} requires a deployed hosted endpoint.",
                blocker=ModelBlocker.MANAGED_ENDPOINT_MISSING.value,
            )
        url = endpoint.base_url.rstrip("/") + "/" + endpoint.operation_path.lstrip("/")
        payload = operation.request_builder(inputs)
        try:
            response = http_post_json(
                url,
                payload,
                timeout=self.settings.timeout_seconds,
                headers=self._headers(endpoint, token=token),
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
        result = operation.response_parser(response, inputs)
        if hasattr(result, "model_version"):
            result.model_version = endpoint.model_version
        if hasattr(result, "source_url"):
            result.source_url = url
        return result

    def _endpoint(self, operation_name: str) -> NimEndpointSettings:
        endpoint = getattr(self.settings, str(operation_name or "").strip().lower(), None)
        if not isinstance(endpoint, NimEndpointSettings):
            raise ValueError(f"Unknown NVIDIA NIM operation '{operation_name}'.")
        return endpoint

    def _headers(self, endpoint: NimEndpointSettings, *, token: str | None = None) -> dict[str, str]:
        if endpoint.auth_mode == "none":
            return {"Accept": "application/json", "Content-Type": "application/json"}
        return bearer_headers(str(token if token is not None else self.settings.api_key))


def _health_request(
    *,
    method: str,
    url: str,
    headers: dict[str, str],
    payload: dict | None,
    timeout: int,
) -> object:
    del payload
    if method != "GET":
        raise ValueError("NIM health probes only support GET.")
    return http_get_json(url, timeout=timeout, headers=headers)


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
