from __future__ import annotations

from dataclasses import dataclass
import urllib.error
from typing import Callable
from uuid import uuid4

from bioagent.config import HostedEndpointSettings, ModalGatewaySettings
from bioagent.integrations.model_service import (
    ModelBlocker,
    ModelServiceAuthError,
    ModelServiceRequestError,
    auth_blocker,
    redact_text,
)
from bioagent.utils import http_get_json, http_post_json


@dataclass(frozen=True)
class RemoteOperation:
    name: str
    submit_path: str
    status_path: str | None = None
    result_path: str | None = None
    request_schema: str = "v1"
    response_schema: str = "v1"
    idempotent: bool = True


RequestJson = Callable[..., object]


class HostedEndpointClient:
    def __init__(
        self,
        settings: HostedEndpointSettings | ModalGatewaySettings,
        *,
        bearer_token: str = "",
        request_json: RequestJson | None = None,
    ) -> None:
        self.settings = settings
        self._bearer_token = str(bearer_token or "").strip()
        self._request_json = request_json or _request_json

    def probe(self) -> dict[str, object]:
        configured = bool(self.settings.enabled and str(self.settings.base_url or "").strip())
        if not configured:
            return _readiness(False, blocker=ModelBlocker.DISABLED.value)
        try:
            headers = self._auth_headers()
            response = self._request_json(
                method="GET",
                url=self._url(self.settings.health_path),
                headers=headers,
                payload=None,
                timeout=self.settings.timeout_seconds,
            )
            _require_object(response, operation="health probe")
        except ModelServiceAuthError as exc:
            return _readiness(True, reachable=False, authenticated=False, blocker=exc.blocker)
        except Exception as exc:
            blocker = getattr(exc, "blocker", ModelBlocker.PROVIDER_UNAVAILABLE.value)
            return _readiness(True, reachable=False, authenticated=False, blocker=str(blocker))
        return _readiness(
            True,
            reachable=True,
            authenticated=True,
            contract_verified=True,
        )

    def execute(
        self,
        operation: RemoteOperation,
        payload: dict[str, object],
        *,
        request_id: str | None = None,
    ) -> dict[str, object]:
        if not self.settings.enabled:
            raise ModelServiceRequestError(
                "Hosted endpoint is disabled.",
                blocker=ModelBlocker.DISABLED.value,
            )
        if not str(self.settings.base_url or "").strip():
            raise ModelServiceRequestError(
                "Hosted endpoint URL is not configured.",
                blocker=ModelBlocker.PROVIDER_UNAVAILABLE.value,
            )
        headers = self._auth_headers()
        if operation.idempotent:
            headers["Idempotency-Key"] = str(request_id or uuid4())
        try:
            response = self._request_json(
                method="POST",
                url=self._url(operation.submit_path),
                headers=headers,
                payload=dict(payload),
                timeout=self.settings.timeout_seconds,
            )
            return _require_object(response, operation=operation.name)
        except ModelServiceAuthError:
            raise
        except urllib.error.HTTPError as exc:
            blocker = auth_blocker(exc.code)
            if exc.code in {401, 403}:
                raise ModelServiceAuthError(
                    f"Hosted endpoint authentication failed with HTTP {exc.code}.",
                    blocker=blocker,
                ) from exc
            raise ModelServiceRequestError(
                f"Hosted endpoint {operation.name} failed with HTTP {exc.code}.",
                status=exc.code,
                blocker=blocker,
            ) from exc
        except ModelServiceRequestError:
            raise
        except Exception as exc:
            message = redact_text(str(exc), self._secrets())
            raise ModelServiceRequestError(
                f"Hosted endpoint {operation.name} failed: {message}",
                blocker=ModelBlocker.PROVIDER_UNAVAILABLE.value,
            ) from exc

    def _auth_headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if isinstance(self.settings, ModalGatewaySettings):
            token_id = str(self.settings.proxy_token_id or "").strip()
            token_secret = str(self.settings.proxy_token_secret or "").strip()
            if not token_id or not token_secret:
                raise ModelServiceAuthError(
                    "Modal gateway requires proxy token credentials.",
                    blocker=ModelBlocker.CREDENTIAL_MISSING.value,
                )
            headers.update({"Modal-Key": token_id, "Modal-Secret": token_secret})
            return headers
        if str(self.settings.auth_scheme or "bearer").lower() == "none":
            return headers
        if not self._bearer_token:
            raise ModelServiceAuthError(
                "Hosted endpoint requires a bearer credential.",
                blocker=ModelBlocker.CREDENTIAL_MISSING.value,
            )
        headers["Authorization"] = f"Bearer {self._bearer_token}"
        return headers

    def _url(self, path: str) -> str:
        return str(self.settings.base_url).rstrip("/") + "/" + str(path).lstrip("/")

    def _secrets(self) -> tuple[str, ...]:
        if isinstance(self.settings, ModalGatewaySettings):
            return (self.settings.proxy_token_id, self.settings.proxy_token_secret)
        return (self._bearer_token,)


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


def _require_object(response: object, *, operation: str) -> dict[str, object]:
    if not isinstance(response, dict):
        raise ModelServiceRequestError(
            f"Hosted endpoint {operation} returned a non-object JSON response.",
            blocker=ModelBlocker.RESPONSE_SCHEMA_CHANGED.value,
        )
    return dict(response)


def _readiness(
    configured: bool,
    *,
    reachable: bool = False,
    authenticated: bool = False,
    contract_verified: bool = False,
    blocker: str | None = None,
) -> dict[str, object]:
    return {
        "configured": configured,
        "reachable": reachable,
        "authenticated": authenticated,
        "contract_verified": contract_verified,
        "workload_verified": False,
        "ready": bool(reachable and authenticated and contract_verified),
        "blocker": blocker,
    }
