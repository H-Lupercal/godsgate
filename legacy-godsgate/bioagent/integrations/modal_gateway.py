from __future__ import annotations

import hashlib
import json
import time
import urllib.error
from typing import Callable
from uuid import uuid4

from bioagent.config import ModalGatewaySettings
from bioagent.integrations.model_service import (
    CapabilityReadiness,
    ModelBlocker,
    ModelLifecycleState,
    ModelServiceAuthError,
    ModelServiceRequestError,
    redact_text,
)
from bioagent.utils import http_get_json, http_post_json


RequestJson = Callable[..., object]


class ModalGatewayClient:
    """Authenticated client for asynchronous hosted model jobs on Modal."""

    def __init__(
        self,
        settings: ModalGatewaySettings,
        *,
        request_json: RequestJson | None = None,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.settings = settings
        self._request_json = request_json or _request_json
        self._sleep = sleep
        self._monotonic = monotonic
        self.last_provenance: dict[str, object] = {}

    def readiness(self) -> CapabilityReadiness:
        if not self.settings.enabled:
            return CapabilityReadiness.blocked(
                ModelBlocker.DISABLED,
                detail="The hosted model gateway is disabled.",
                provider="modal",
                backend="model-gateway",
            )
        if not str(self.settings.base_url or "").strip():
            return CapabilityReadiness.blocked(
                ModelBlocker.MANAGED_ENDPOINT_MISSING,
                detail="Deploy the Modal model gateway and set GODSGATE_MODAL_GATEWAY_URL.",
                provider="modal",
                backend="model-gateway",
            )
        if not self._credentials_present():
            return CapabilityReadiness.blocked(
                ModelBlocker.CREDENTIAL_MISSING,
                detail="Set both Modal proxy token runtime variables.",
                provider="modal",
                backend="model-gateway",
            )
        return CapabilityReadiness(
            state=ModelLifecycleState.CONFIGURED,
            ready_local=False,
            configured=True,
            blocker=ModelBlocker.LIVE_PROBE_UNSUPPORTED.value,
            detail="Run a live gateway health probe before treating this endpoint as ready.",
            provider="modal",
            backend="model-gateway",
            remote_data=True,
            accelerator="provider-managed",
        )

    def probe(self) -> CapabilityReadiness:
        configured = self.readiness()
        if not configured.configured:
            return configured
        try:
            response = self._request(
                "GET",
                "/v1/health/ready",
                payload=None,
                timeout=10,
            )
            if (
                not isinstance(response, dict)
                or response.get("contract_version") != "v1"
                or response.get("status") not in {"ready", "blocked"}
            ):
                raise ModelServiceRequestError(
                    "Modal gateway health response violated the v1 contract.",
                    blocker=ModelBlocker.RESPONSE_SCHEMA_CHANGED.value,
                )
        except ModelServiceAuthError:
            return CapabilityReadiness.blocked(
                ModelBlocker.CREDENTIAL_REJECTED,
                detail="Modal proxy authentication was rejected.",
                provider="modal",
                backend="model-gateway",
            )
        except Exception as exc:
            blocker = getattr(exc, "blocker", ModelBlocker.PROVIDER_UNAVAILABLE.value)
            normalized = (
                ModelBlocker.RESPONSE_SCHEMA_CHANGED
                if blocker == ModelBlocker.RESPONSE_SCHEMA_CHANGED.value
                else ModelBlocker.PROVIDER_UNAVAILABLE
            )
            return CapabilityReadiness.blocked(
                normalized,
                detail="Modal gateway health probe failed.",
                provider="modal",
                backend="model-gateway",
            )
        return CapabilityReadiness.live_ready(provider="modal", backend="model-gateway")

    def operation_readiness(self, operation: str) -> CapabilityReadiness:
        value = self.readiness()
        return CapabilityReadiness(
            **{
                **value.__dict__,
                "backend": str(operation),
            }
        )

    def probe_operation(self, operation: str) -> CapabilityReadiness:
        operation_name = str(operation or "").strip().lower()
        gateway = self.probe()
        if not gateway.to_dict()["ready"]:
            return CapabilityReadiness(
                **{**gateway.__dict__, "backend": operation_name}
            )
        try:
            metadata = self._request("GET", "/v1/metadata", payload=None, timeout=10)
        except ModelServiceAuthError:
            return CapabilityReadiness.blocked(
                ModelBlocker.CREDENTIAL_REJECTED,
                detail="Modal proxy authentication was rejected during metadata probe.",
                provider="modal",
                backend=operation_name,
            )
        except Exception:
            return CapabilityReadiness.blocked(
                ModelBlocker.PROVIDER_UNAVAILABLE,
                detail="Modal gateway metadata probe failed.",
                provider="modal",
                backend=operation_name,
            )
        if not isinstance(metadata, dict):
            return CapabilityReadiness.blocked(
                ModelBlocker.RESPONSE_SCHEMA_CHANGED,
                detail="Modal gateway metadata response was not an object.",
                provider="modal",
                backend=operation_name,
            )
        readiness = metadata.get("operation_readiness")
        operations = metadata.get("operations")
        if not isinstance(readiness, dict) or not isinstance(operations, dict):
            return CapabilityReadiness.blocked(
                ModelBlocker.RESPONSE_SCHEMA_CHANGED,
                detail="Modal gateway metadata omitted operation readiness.",
                provider="modal",
                backend=operation_name,
            )
        if operation_name not in operations or readiness.get(operation_name) is not True:
            return CapabilityReadiness(
                state=ModelLifecycleState.BLOCKED,
                ready_local=False,
                live_verified=True,
                configured=True,
                reachable=True,
                authenticated=True,
                contract_verified=True,
                workload_verified=False,
                blocker=ModelBlocker.MANAGED_ENDPOINT_MISSING.value,
                detail=f"Hosted worker '{operation_name}' is not deployed and ready.",
                provider="modal",
                backend=operation_name,
                remote_data=True,
                accelerator="provider-managed",
            )
        return CapabilityReadiness.live_ready(
            provider="modal",
            backend=operation_name,
        )

    def execute(self, operation: str, payload: dict[str, object]) -> dict[str, object]:
        self._require_configuration()
        operation_name = str(operation).strip().lower()
        request_id = str(uuid4())
        input_sha256 = hashlib.sha256(_canonical_bytes(payload)).hexdigest()
        submitted = self._request(
            "POST",
            "/v1/jobs",
            payload={
                "operation": operation_name,
                "request_id": request_id,
                "payload": dict(payload),
            },
        )
        if not isinstance(submitted, dict) or not str(submitted.get("job_id") or ""):
            raise self._schema_error("submit response did not contain job_id")
        job_id = str(submitted["job_id"])
        self._validate_job_identity(
            submitted,
            stage="submit",
            job_id=job_id,
            request_id=request_id,
            operation=operation_name,
            input_sha256=input_sha256,
        )
        deadline = self._monotonic() + max(float(self.settings.timeout_seconds), 1.0)
        while True:
            status = self._request("GET", f"/v1/jobs/{job_id}/status", payload=None)
            if not isinstance(status, dict):
                raise self._schema_error("status response was not an object")
            self._validate_job_identity(
                status,
                stage="status",
                job_id=job_id,
                request_id=request_id,
                operation=operation_name,
                input_sha256=input_sha256,
            )
            state = str(status.get("state") or "").lower()
            if state == "succeeded":
                break
            if state in {"failed", "cancelled", "expired"}:
                error_code = str(status.get("error_code") or "")
                blocker = _job_failure_blocker(state, error_code)
                raise ModelServiceRequestError(
                    f"Hosted operation {operation} ended in state {state}"
                    + (f" ({error_code})." if error_code else "."),
                    blocker=blocker,
                )
            if state not in {"queued", "running"}:
                raise self._schema_error(f"status response contained unknown state '{state}'")
            if self._monotonic() >= deadline:
                raise ModelServiceRequestError(
                    f"Hosted operation {operation} exceeded its timeout.",
                    blocker=ModelBlocker.PROVIDER_UNAVAILABLE.value,
                )
            self._sleep(1.0)
        result = self._request("GET", f"/v1/jobs/{job_id}/result", payload=None)
        if not isinstance(result, dict) or not isinstance(result.get("output"), dict):
            raise self._schema_error("result response did not contain an output object")
        self._validate_job_identity(
            result,
            stage="result",
            job_id=job_id,
            request_id=request_id,
            operation=operation_name,
            input_sha256=input_sha256,
        )
        if result.get("contract_version") != "v1":
            raise self._schema_error("result contract version was not v1")
        if not str(result.get("model_version") or "").strip():
            raise self._schema_error("result omitted the model version")
        artifacts = result.get("artifacts")
        if not isinstance(artifacts, list) or not artifacts:
            raise self._schema_error("result response did not contain an artifact manifest")
        if not all(isinstance(item, dict) for item in artifacts):
            raise self._schema_error("result artifact manifest was invalid")
        output_bytes = _canonical_bytes(result["output"])
        result_artifact = next(
            (
                item
                for item in artifacts
                if item.get("name") == "result.json"
            ),
            None,
        )
        if (
            result_artifact is None
            or result_artifact.get("size_bytes") != len(output_bytes)
            or result_artifact.get("sha256")
            != hashlib.sha256(output_bytes).hexdigest()
        ):
            raise self._schema_error("result artifact manifest failed integrity verification")
        self.last_provenance = {
            "provider": "modal",
            "execution": "remote",
            "operation": result.get("operation", operation),
            "model_version": result.get("model_version", ""),
            "contract_version": result.get("contract_version", "v1"),
            "job_id": job_id,
            "input_sha256": result.get("input_sha256", ""),
            "artifacts": artifacts,
        }
        return dict(result["output"])

    def _validate_job_identity(
        self,
        value: dict[str, object],
        *,
        stage: str,
        job_id: str,
        request_id: str,
        operation: str,
        input_sha256: str,
    ) -> None:
        expected = {
            "job_id": job_id,
            "request_id": request_id,
            "operation": operation,
            "input_sha256": input_sha256,
        }
        for field, expected_value in expected.items():
            actual = str(value.get(field) or "")
            if field == "operation":
                actual = actual.strip().lower()
            if actual != expected_value:
                raise self._schema_error(
                    f"{stage} {field} did not match the submitted request"
                )

    def _request(
        self,
        method: str,
        path: str,
        *,
        payload: dict[str, object] | None,
        timeout: int | None = None,
    ) -> object:
        try:
            return self._request_json(
                method=method,
                url=self.settings.base_url.rstrip("/") + "/" + path.lstrip("/"),
                headers=self._headers(),
                payload=payload,
                timeout=int(timeout or self.settings.timeout_seconds),
            )
        except urllib.error.HTTPError as exc:
            if exc.code in {401, 403}:
                raise ModelServiceAuthError(
                    f"Modal proxy authentication failed with HTTP {exc.code}.",
                    blocker=ModelBlocker.CREDENTIAL_REJECTED.value,
                ) from exc
            blocker, detail = _http_error_detail(exc)
            raise ModelServiceRequestError(
                detail or f"Modal gateway request failed with HTTP {exc.code}.",
                status=exc.code,
                blocker=blocker,
            ) from exc
        except (ModelServiceAuthError, ModelServiceRequestError):
            raise
        except Exception as exc:
            message = redact_text(
                str(exc),
                (self.settings.proxy_token_id, self.settings.proxy_token_secret),
            )
            raise ModelServiceRequestError(
                f"Modal gateway request failed: {message}",
                blocker=ModelBlocker.PROVIDER_UNAVAILABLE.value,
            ) from exc

    def _headers(self) -> dict[str, str]:
        self._require_configuration()
        return {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Modal-Key": self.settings.proxy_token_id,
            "Modal-Secret": self.settings.proxy_token_secret,
        }

    def _require_configuration(self) -> None:
        if not self.settings.enabled or not str(self.settings.base_url or "").strip():
            raise ModelServiceRequestError(
                "Modal model gateway is not deployed/configured.",
                blocker=ModelBlocker.MANAGED_ENDPOINT_MISSING.value,
            )
        if not self._credentials_present():
            raise ModelServiceAuthError(
                "Modal gateway requires both proxy token credentials.",
                blocker=ModelBlocker.CREDENTIAL_MISSING.value,
            )

    def _credentials_present(self) -> bool:
        return bool(
            str(self.settings.proxy_token_id or "").strip()
            and str(self.settings.proxy_token_secret or "").strip()
        )

    @staticmethod
    def _schema_error(detail: str) -> ModelServiceRequestError:
        return ModelServiceRequestError(
            f"Modal gateway {detail}.",
            blocker=ModelBlocker.RESPONSE_SCHEMA_CHANGED.value,
        )


def _request_json(
    *,
    method: str,
    url: str,
    headers: dict[str, str],
    payload: dict[str, object] | None,
    timeout: int,
) -> object:
    if method == "GET":
        return http_get_json(url, timeout=timeout, headers=headers)
    return http_post_json(url, payload or {}, timeout=timeout, headers=headers)


def _canonical_bytes(value: object) -> bytes:
    try:
        return json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ModelServiceRequestError(
            "Modal gateway output was not finite JSON.",
            blocker=ModelBlocker.RESPONSE_SCHEMA_CHANGED.value,
        ) from exc


def _job_failure_blocker(state: str, error_code: str) -> str:
    if state == "expired":
        return ModelBlocker.OUTPUT_MISSING.value
    if error_code in {"worker_timeout", "worker_spawn_failed"} or state == "cancelled":
        return ModelBlocker.PROVIDER_UNAVAILABLE.value
    return ModelBlocker.OUTPUT_INVALID.value


def _http_error_detail(exc: urllib.error.HTTPError) -> tuple[str, str]:
    fallback = ModelBlocker.PROVIDER_UNAVAILABLE.value
    try:
        payload = json.loads(exc.read().decode("utf-8"))
    except Exception:
        return fallback, ""
    detail = payload.get("detail") if isinstance(payload, dict) else None
    if not isinstance(detail, dict):
        return fallback, ""
    blocker = str(detail.get("blocker") or "")
    if blocker not in ModelBlocker._value2member_map_:
        blocker = fallback
    return blocker, str(detail.get("message") or "")
