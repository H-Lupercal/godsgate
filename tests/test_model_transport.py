from __future__ import annotations

import pytest

from bioagent.integrations.model_service import (
    ModelServiceAuthError,
    ModelServiceRequestError,
)
from bioagent.integrations.model_transport import (
    HttpStatusError,
    RetryPolicy,
    call_json,
)


def _pop_or_raise(responses: list[object]) -> object:
    value = responses.pop(0)
    if isinstance(value, BaseException):
        raise value
    return value


def test_success_returns_immediately() -> None:
    calls = 0

    def operation() -> dict[str, bool]:
        nonlocal calls
        calls += 1
        return {"ok": True}

    assert call_json(operation, policy=RetryPolicy(max_attempts=3)) == {"ok": True}
    assert calls == 1


def test_unauthorized_does_not_retry_and_redacts_secrets() -> None:
    calls = 0

    def operation() -> dict[str, object]:
        nonlocal calls
        calls += 1
        raise HttpStatusError(401, "Bearer hidden-token")

    with pytest.raises(ModelServiceAuthError) as caught:
        call_json(
            operation,
            policy=RetryPolicy(max_attempts=3),
            secrets=("hidden-token",),
            sleep=lambda _: None,
        )

    assert calls == 1
    assert caught.value.blocker == "credential_rejected"
    assert "hidden-token" not in str(caught.value)
    assert "[REDACTED]" in str(caught.value)


def test_rate_limit_retries_then_returns_object() -> None:
    responses: list[object] = [HttpStatusError(429, "slow"), {"ok": True}]

    result = call_json(
        lambda: _pop_or_raise(responses),
        policy=RetryPolicy(max_attempts=2),
        sleep=lambda _: None,
    )

    assert result == {"ok": True}


def test_retry_after_and_exponential_delays_are_bounded() -> None:
    responses: list[object] = [
        HttpStatusError(429, "slow", retry_after=99),
        HttpStatusError(500, "again"),
        {"ok": True},
    ]
    delays: list[float] = []

    call_json(
        lambda: _pop_or_raise(responses),
        policy=RetryPolicy(
            max_attempts=3,
            base_delay_seconds=2,
            max_delay_seconds=3,
        ),
        sleep=delays.append,
    )

    assert delays == [3, 3]


def test_server_error_retries_and_exhaustion_is_typed() -> None:
    calls = 0

    def operation() -> dict[str, object]:
        nonlocal calls
        calls += 1
        raise HttpStatusError(503, "unavailable")

    with pytest.raises(ModelServiceRequestError) as caught:
        call_json(
            operation,
            policy=RetryPolicy(max_attempts=2),
            sleep=lambda _: None,
        )

    assert calls == 2
    assert caught.value.status == 503
    assert caught.value.blocker == "provider_unavailable"


def test_connection_error_retries() -> None:
    responses: list[object] = [ConnectionError("offline"), {"ok": True}]

    assert call_json(
        lambda: _pop_or_raise(responses),
        policy=RetryPolicy(max_attempts=2),
        sleep=lambda _: None,
    ) == {"ok": True}


@pytest.mark.parametrize("response", [[], "not-json-object", None])
def test_non_object_response_fails_as_schema_change(response: object) -> None:
    with pytest.raises(ModelServiceRequestError) as caught:
        call_json(lambda: response, policy=RetryPolicy())

    assert caught.value.blocker == "response_schema_changed"


def test_oversized_response_is_rejected() -> None:
    with pytest.raises(ModelServiceRequestError) as caught:
        call_json(
            lambda: {"sequence": "A" * 30},
            policy=RetryPolicy(),
            max_payload_bytes=10,
        )

    assert caught.value.blocker == "output_invalid"


@pytest.mark.parametrize(
    "policy",
    [
        RetryPolicy(max_attempts=0),
        RetryPolicy(base_delay_seconds=-1),
        RetryPolicy(max_delay_seconds=-1),
    ],
)
def test_invalid_retry_policy_is_rejected(policy: RetryPolicy) -> None:
    with pytest.raises(ValueError):
        call_json(lambda: {"ok": True}, policy=policy)


def test_non_retryable_http_error_returns_immediately() -> None:
    calls = 0

    def operation() -> dict[str, object]:
        nonlocal calls
        calls += 1
        raise HttpStatusError(422, "bad input")

    with pytest.raises(ModelServiceRequestError) as caught:
        call_json(
            operation,
            policy=RetryPolicy(max_attempts=3),
            sleep=lambda _: None,
        )

    assert calls == 1
    assert caught.value.status == 422

