from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
import json
import time
from typing import Any
from urllib.error import URLError

from bioagent.integrations.model_service import (
    ModelBlocker,
    ModelServiceAuthError,
    ModelServiceRequestError,
    redact_text,
)


class HttpStatusError(RuntimeError):
    """Provider-call failure with an HTTP status and optional retry delay."""

    def __init__(
        self,
        status: int,
        message: str,
        *,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(message)
        self.status = int(status)
        self.retry_after = retry_after


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 3
    base_delay_seconds: float = 0.25
    max_delay_seconds: float = 5.0

    def validate(self) -> None:
        if not isinstance(self.max_attempts, int) or isinstance(self.max_attempts, bool):
            raise ValueError("max_attempts must be an integer")
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be at least one")
        if self.base_delay_seconds < 0:
            raise ValueError("base_delay_seconds cannot be negative")
        if self.max_delay_seconds < 0:
            raise ValueError("max_delay_seconds cannot be negative")


def call_json(
    operation: Callable[[], object],
    *,
    policy: RetryPolicy,
    secrets: Sequence[str] = (),
    sleep: Callable[[float], Any] = time.sleep,
    max_payload_bytes: int = 10_000_000,
) -> dict[str, object]:
    """Run one injected provider operation under a bounded retry policy."""

    policy.validate()
    if max_payload_bytes < 1:
        raise ValueError("max_payload_bytes must be at least one")

    for attempt in range(1, policy.max_attempts + 1):
        try:
            response = operation()
        except HttpStatusError as exc:
            message = redact_text(str(exc), secrets)
            if exc.status in {401, 403}:
                raise ModelServiceAuthError(
                    message,
                    blocker=ModelBlocker.CREDENTIAL_REJECTED.value,
                ) from exc
            if exc.status == 429 or 500 <= exc.status <= 599:
                if attempt < policy.max_attempts:
                    sleep(_retry_delay(policy, attempt, exc.retry_after))
                    continue
                blocker = (
                    ModelBlocker.PROVIDER_RATE_LIMITED
                    if exc.status == 429
                    else ModelBlocker.PROVIDER_UNAVAILABLE
                )
                raise ModelServiceRequestError(
                    message,
                    status=exc.status,
                    blocker=blocker.value,
                ) from exc
            raise ModelServiceRequestError(
                message,
                status=exc.status,
                blocker=ModelBlocker.RESPONSE_SCHEMA_CHANGED.value,
            ) from exc
        except (ConnectionError, TimeoutError, URLError) as exc:
            message = redact_text(str(exc), secrets)
            if attempt < policy.max_attempts:
                sleep(_retry_delay(policy, attempt, None))
                continue
            raise ModelServiceRequestError(
                message,
                blocker=ModelBlocker.PROVIDER_UNAVAILABLE.value,
            ) from exc

        return _validated_object(response, max_payload_bytes=max_payload_bytes)

    raise AssertionError("validated retry policy exhausted without returning or raising")


def _retry_delay(
    policy: RetryPolicy,
    attempt: int,
    retry_after: float | None,
) -> float:
    delay = policy.base_delay_seconds * (2 ** (attempt - 1))
    if retry_after is not None:
        try:
            delay = max(0.0, float(retry_after))
        except (TypeError, ValueError):
            pass
    return min(delay, policy.max_delay_seconds)


def _validated_object(
    response: object,
    *,
    max_payload_bytes: int,
) -> dict[str, object]:
    if not isinstance(response, Mapping):
        raise ModelServiceRequestError(
            "Hosted model response was not a JSON object.",
            blocker=ModelBlocker.RESPONSE_SCHEMA_CHANGED.value,
        )
    try:
        encoded = json.dumps(
            response,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ModelServiceRequestError(
            "Hosted model response could not be serialized as canonical JSON.",
            blocker=ModelBlocker.RESPONSE_SCHEMA_CHANGED.value,
        ) from exc
    if len(encoded) > max_payload_bytes:
        raise ModelServiceRequestError(
            f"Hosted model response exceeded the {max_payload_bytes}-byte limit.",
            blocker=ModelBlocker.OUTPUT_INVALID.value,
        )
    return dict(response)
