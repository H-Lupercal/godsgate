from __future__ import annotations


def safe_log_event(
    *,
    event: str,
    request_id: str,
    operation: str,
    input_sha256: str,
    payload: object | None = None,
) -> dict[str, str]:
    """Return the complete allowlisted gateway log shape.

    ``payload`` is deliberately accepted and discarded so callers cannot be
    tempted to merge arbitrary request fields into structured logs.
    """

    del payload
    return {
        "event": str(event),
        "request_id": str(request_id),
        "operation": str(operation),
        "input_sha256": str(input_sha256),
    }
