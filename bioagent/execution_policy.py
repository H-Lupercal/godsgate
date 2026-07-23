from __future__ import annotations

from typing import TypeVar

from bioagent.integrations.model_service import ModelBlocker, ModelServiceRequestError


HostedGateway = TypeVar("HostedGateway")


class RemoteExecutionRequiredError(RuntimeError):
    """Raised when remote-only policy is asked to execute a local backend."""


def require_remote_provider(provider: str, *, operation: str) -> None:
    normalized = str(provider or "").strip().lower()
    if normalized in {"local", "process", "binary"}:
        raise RemoteExecutionRequiredError(
            f"{operation} selected a local provider while remote_only is active."
        )


def require_hosted_gateway(
    operation: str,
    gateway: HostedGateway | None,
) -> HostedGateway:
    """Return a configured gateway or fail before any local execution path."""

    if gateway is None:
        raise ModelServiceRequestError(
            f"Hosted worker '{operation}' requires the managed model gateway.",
            blocker=ModelBlocker.MANAGED_ENDPOINT_MISSING.value,
        )
    return gateway


def require_model_enabled(enabled: bool, *, operation: str) -> None:
    """Fail a model request at its explicit configuration gate."""

    if not enabled:
        raise ModelServiceRequestError(
            f"Hosted model operation '{operation}' is disabled.",
            blocker=ModelBlocker.DISABLED.value,
        )


def require_model_license(accepted: bool, *, operation: str) -> None:
    """Require recorded acceptance before contacting a hosted model worker."""

    if not accepted:
        raise ModelServiceRequestError(
            f"Hosted model operation '{operation}' requires license acceptance.",
            blocker=ModelBlocker.LICENSE_NOT_ACCEPTED.value,
        )
