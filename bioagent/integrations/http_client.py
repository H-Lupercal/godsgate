from __future__ import annotations

import json
import re
import threading
import time
from typing import Any, Callable
import urllib.error


RETRYABLE_STATUS: frozenset[int] = frozenset({429, 500, 502, 503, 504})
DEFAULT_MIN_INTERVAL_SECONDS: float = 0.5
NCBI_MIN_INTERVAL_SECONDS: float = 0.35
NCBI_MIN_INTERVAL_SECONDS_WITH_KEY: float = 0.11

_PLACEHOLDER_EMAIL_RE = re.compile(r"@example\.(com|org|net)$", re.IGNORECASE)
_LIMITERS: dict[str, RateLimiter] = {}
_LIMITERS_LOCK = threading.Lock()


class ConnectorRequestError(RuntimeError):
    """Raised when an opt-in connector request exhausts retries."""

    def __init__(self, status: int | None = None, error: BaseException | None = None) -> None:
        super().__init__(f"connector request failed (status={status})")
        self.status = status
        self.error = error


def is_placeholder_email(value: str | None) -> bool:
    normalized = str(value or "").strip()
    if not normalized:
        return True
    lowered = normalized.lower()
    return bool(lowered == "you@example.com" or "localhost" in lowered or _PLACEHOLDER_EMAIL_RE.search(lowered))


class RateLimiter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._last_ts = 0.0

    def acquire(self, min_interval: float) -> None:
        with self._lock:
            now = time.monotonic()
            wait = self._last_ts + float(min_interval) - now
            if self._last_ts and wait > 0:
                time.sleep(wait)
                now = time.monotonic()
            self._last_ts = now


def get_host_limiter(host: str) -> RateLimiter:
    key = str(host or "").strip().lower()
    with _LIMITERS_LOCK:
        if key not in _LIMITERS:
            _LIMITERS[key] = RateLimiter()
        return _LIMITERS[key]


def reset_rate_limiters() -> None:
    with _LIMITERS_LOCK:
        _LIMITERS.clear()


def request_json(
    call: Callable[[], Any],
    *,
    host: str,
    min_interval: float,
    attempts: int = 3,
    base_backoff: float = 1.0,
    raise_on_error: bool = False,
) -> Any | None:
    return _request(
        call,
        host=host,
        min_interval=min_interval,
        attempts=attempts,
        base_backoff=base_backoff,
        raise_on_error=raise_on_error,
    )


def request_text(
    call: Callable[[], str],
    *,
    host: str,
    min_interval: float,
    attempts: int = 3,
    base_backoff: float = 1.0,
    raise_on_error: bool = False,
) -> str | None:
    return _request(
        call,
        host=host,
        min_interval=min_interval,
        attempts=attempts,
        base_backoff=base_backoff,
        raise_on_error=raise_on_error,
    )


def _request(
    call: Callable[[], Any],
    *,
    host: str,
    min_interval: float,
    attempts: int,
    base_backoff: float,
    raise_on_error: bool = False,
) -> Any | None:
    total_attempts = max(1, int(attempts))
    last_status: int | None = None
    last_error: BaseException | None = None
    for attempt in range(1, total_attempts + 1):
        get_host_limiter(host).acquire(min_interval)
        try:
            return call()
        except urllib.error.HTTPError as exc:
            last_status, last_error = exc.code, exc
            if exc.code in RETRYABLE_STATUS and attempt < total_attempts:
                time.sleep(_retry_after(exc) or base_backoff * 2 ** (attempt - 1))
                continue
            break
        except (urllib.error.URLError, TimeoutError, ValueError, json.JSONDecodeError) as exc:
            last_status, last_error = None, exc
            if attempt < total_attempts:
                time.sleep(base_backoff * 2 ** (attempt - 1))
                continue
            break
    if raise_on_error:
        raise ConnectorRequestError(status=last_status, error=last_error)
    return None


def _retry_after(exc: urllib.error.HTTPError) -> int | None:
    headers = getattr(exc, "headers", None)
    value = headers.get("Retry-After") if headers is not None else None
    text = str(value or "").strip()
    return int(text) if text.isdigit() else None
