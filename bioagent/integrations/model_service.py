from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
import os
from typing import Mapping, Sequence


class ModelLifecycleState(str, Enum):
    DISABLED = "disabled"
    CONFIGURED = "configured"
    READY = "ready"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    BLOCKED = "blocked"
    FAILED = "failed"


class ModelBlocker(str, Enum):
    DISABLED = "disabled"
    CREDENTIAL_MISSING = "credential_missing"
    CREDENTIAL_REJECTED = "credential_rejected"
    LICENSE_NOT_ACCEPTED = "license_not_accepted"
    SDK_MISSING = "sdk_missing"
    BINARY_MISSING = "binary_missing"
    REPOSITORY_MISSING = "repository_missing"
    WEIGHTS_MISSING = "weights_missing"
    DATABASE_MISSING = "database_missing"
    GPU_UNAVAILABLE = "gpu_unavailable"
    INSUFFICIENT_GPU_MEMORY = "insufficient_gpu_memory"
    PROVIDER_RATE_LIMITED = "provider_rate_limited"
    PROVIDER_QUOTA_EXHAUSTED = "provider_quota_exhausted"
    PROVIDER_UNAVAILABLE = "provider_unavailable"
    UNSUPPORTED_MODEL_VERSION = "unsupported_model_version"
    RESPONSE_SCHEMA_CHANGED = "response_schema_changed"
    OUTPUT_MISSING = "output_missing"
    OUTPUT_INVALID = "output_invalid"
    UNSAFE_DESIGN_MODE_DISABLED = "unsafe_design_mode_disabled"
    LIVE_PROBE_UNSUPPORTED = "live_probe_unsupported"
    MANAGED_ENDPOINT_MISSING = "managed_endpoint_missing"


@dataclass(frozen=True)
class CapabilityReadiness:
    state: ModelLifecycleState
    ready_local: bool
    live_verified: bool = False
    configured: bool = False
    reachable: bool = False
    authenticated: bool = False
    contract_verified: bool = False
    workload_verified: bool = False
    blocker: str | None = None
    detail: str = ""
    provider: str = ""
    backend: str = ""
    model: str = ""
    remote_data: bool = False
    license_required: bool = False
    accelerator: str = "unspecified"

    @classmethod
    def configured_ready(
        cls,
        *,
        provider: str = "",
        backend: str = "",
    ) -> "CapabilityReadiness":
        return cls(
            ModelLifecycleState.READY,
            True,
            False,
            True,
            False,
            False,
            False,
            False,
            provider=provider,
            backend=backend,
        )

    @classmethod
    def live_ready(
        cls,
        *,
        provider: str,
        backend: str = "",
        workload_verified: bool = False,
    ) -> "CapabilityReadiness":
        return cls(
            state=ModelLifecycleState.READY,
            ready_local=True,
            live_verified=True,
            configured=True,
            reachable=True,
            authenticated=True,
            contract_verified=True,
            workload_verified=workload_verified,
            provider=provider,
            backend=backend,
            remote_data=True,
            accelerator="provider-managed",
        )

    @classmethod
    def blocked(
        cls,
        blocker: ModelBlocker,
        *,
        detail: str,
        provider: str = "",
        backend: str = "",
    ) -> "CapabilityReadiness":
        return cls(
            state=ModelLifecycleState.BLOCKED,
            ready_local=False,
            live_verified=False,
            configured=blocker not in {ModelBlocker.DISABLED, ModelBlocker.CREDENTIAL_MISSING},
            blocker=blocker.value,
            detail=detail,
            provider=provider,
            backend=backend,
        )

    def to_dict(self) -> dict[str, object]:
        payload = asdict(self)
        payload["state"] = self.state.value
        payload["ready"] = bool(
            self.state is ModelLifecycleState.READY
            and self.reachable
            and self.authenticated
            and self.contract_verified
        )
        return payload


def readiness_ready(
    value: CapabilityReadiness | tuple[bool, str | None],
) -> bool:
    """Read the ready flag from either typed or legacy readiness results."""

    if isinstance(value, CapabilityReadiness):
        return bool(value.to_dict()["ready"])
    return bool(value[0])


class ModelServiceDisabledError(RuntimeError):
    """Raised when a hosted model service is disabled in config."""


class ModelServiceAuthError(RuntimeError):
    """Raised when a hosted model service is missing valid credentials."""

    def __init__(
        self,
        message: str,
        *,
        blocker: str = ModelBlocker.CREDENTIAL_MISSING.value,
    ) -> None:
        super().__init__(message)
        self.blocker = blocker


class ModelServiceRequestError(RuntimeError):
    """Raised when a hosted model service request fails after retries."""

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        blocker: str = ModelBlocker.PROVIDER_UNAVAILABLE.value,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.blocker = blocker


class ModelServiceNotFoundError(RuntimeError):
    """Raised when a model service cleanly returns no result."""


def auth_blocker(status: int | None) -> str:
    """Translate a hosted-service HTTP state into the stable blocker vocabulary."""

    if status in {401, 403}:
        return ModelBlocker.CREDENTIAL_REJECTED.value
    if status == 429:
        return ModelBlocker.PROVIDER_RATE_LIMITED.value
    if status is None:
        return ModelBlocker.PROVIDER_UNAVAILABLE.value
    if status >= 500:
        return ModelBlocker.PROVIDER_UNAVAILABLE.value
    return ModelBlocker.RESPONSE_SCHEMA_CHANGED.value


_HISTORICAL_BLOCKERS: dict[str, str] = {
    "af3_terms_not_accepted": ModelBlocker.LICENSE_NOT_ACCEPTED.value,
    "alphamissense_predictions_missing": ModelBlocker.DATABASE_MISSING.value,
    "auth_required": ModelBlocker.CREDENTIAL_MISSING.value,
    "auth_required_401": ModelBlocker.CREDENTIAL_REJECTED.value,
    "auth_required_403": ModelBlocker.CREDENTIAL_REJECTED.value,
    "backend_not_installed": ModelBlocker.BINARY_MISSING.value,
    "biolib_license_not_accepted": ModelBlocker.LICENSE_NOT_ACCEPTED.value,
    "biosecurity_ack_required": ModelBlocker.UNSAFE_DESIGN_MODE_DISABLED.value,
    "design_mode_disabled": ModelBlocker.UNSAFE_DESIGN_MODE_DISABLED.value,
    "esmatlas_unavailable": ModelBlocker.PROVIDER_UNAVAILABLE.value,
    "esm_not_installed": ModelBlocker.SDK_MISSING.value,
    "function_backend_not_installed": ModelBlocker.REPOSITORY_MISSING.value,
    "function_model_license_not_accepted": ModelBlocker.LICENSE_NOT_ACCEPTED.value,
    "function_model_weights_missing": ModelBlocker.WEIGHTS_MISSING.value,
    "off_mission_track_only": ModelBlocker.DISABLED.value,
    "pybiolib_not_installed": ModelBlocker.SDK_MISSING.value,
    "service_unconfigured": ModelBlocker.PROVIDER_UNAVAILABLE.value,
    "service_unreachable": ModelBlocker.PROVIDER_UNAVAILABLE.value,
    "unsupported_backend": ModelBlocker.UNSUPPORTED_MODEL_VERSION.value,
}


def normalize_model_blocker(blocker: str | ModelBlocker | None) -> str | None:
    """Read legacy blocker strings while emitting stable values for new records."""

    if blocker is None:
        return None
    if isinstance(blocker, ModelBlocker):
        return blocker.value
    value = str(blocker).strip()
    if not value:
        return None
    if value in ModelBlocker._value2member_map_:
        return value
    if value == "http_error_429":
        return ModelBlocker.PROVIDER_RATE_LIMITED.value
    if value.startswith("http_error_5"):
        return ModelBlocker.PROVIDER_UNAVAILABLE.value
    return _HISTORICAL_BLOCKERS.get(value, value)


def resolve_credential(
    setting_value: str,
    env_names: Sequence[str],
    *,
    environ: Mapping[str, str] | None = None,
) -> str:
    source = os.environ if environ is None else environ
    for name in env_names:
        value = str(source.get(name, "") or "").strip()
        if value:
            return value
    return str(setting_value or "").strip()


def redact_text(text: str, secrets: Sequence[str]) -> str:
    redacted = str(text or "")
    values = {str(item) for item in secrets if item is not None and str(item)}
    for secret in sorted(values, key=len, reverse=True):
        redacted = redacted.replace(secret, "[REDACTED]")
    return redacted


def bearer_headers(token: str, *, accept: str = "application/json") -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": accept,
        "Content-Type": "application/json",
    }


def require_credential(token: str, *, service: str, env_var: str, console_url: str) -> str:
    value = str(token or "").strip()
    if value:
        return value
    raise ModelServiceAuthError(
        f"{service} requires an API key. Create one at {console_url} and set {env_var} "
        "or the corresponding config key.",
        blocker=ModelBlocker.CREDENTIAL_MISSING.value,
    )


def remote_readiness(
    *, enabled: bool, has_credential: bool, extra_ready: bool = True
) -> tuple[bool, str | None]:
    if not enabled:
        return False, ModelBlocker.DISABLED.value
    if not has_credential:
        return False, ModelBlocker.CREDENTIAL_MISSING.value
    if not extra_ready:
        return False, ModelBlocker.PROVIDER_UNAVAILABLE.value
    return True, None
