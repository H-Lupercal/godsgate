from __future__ import annotations


class ModelServiceDisabledError(RuntimeError):
    """Raised when a hosted model service is disabled in config."""


class ModelServiceAuthError(RuntimeError):
    """Raised when a hosted model service is missing valid credentials."""

    def __init__(self, message: str, *, blocker: str = "auth_required") -> None:
        super().__init__(message)
        self.blocker = blocker


class ModelServiceRequestError(RuntimeError):
    """Raised when a hosted model service request fails after retries."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class ModelServiceNotFoundError(RuntimeError):
    """Raised when a model service cleanly returns no result."""


def auth_blocker(status: int | None) -> str:
    if status == 401:
        return "auth_required_401"
    if status == 403:
        return "auth_required_403"
    if status is None:
        return "service_unreachable"
    return f"http_error_{status}"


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
        blocker="auth_required",
    )


def remote_readiness(
    *, enabled: bool, has_credential: bool, extra_ready: bool = True
) -> tuple[bool, str | None]:
    if not enabled:
        return False, "disabled"
    if not has_credential:
        return False, "auth_required"
    if not extra_ready:
        return False, "service_unconfigured"
    return True, None
