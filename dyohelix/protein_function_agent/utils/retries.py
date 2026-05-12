from __future__ import annotations

import time
from collections.abc import Callable
from typing import TypeVar


T = TypeVar("T")


def retry(
    func: Callable[[], T],
    *,
    attempts: int = 3,
    initial_delay_seconds: float = 0.5,
    backoff: float = 2.0,
    retry_exceptions: tuple[type[BaseException], ...] = (OSError, TimeoutError),
) -> T:
    delay = initial_delay_seconds
    last_error: BaseException | None = None
    for attempt in range(attempts):
        try:
            return func()
        except retry_exceptions as exc:
            last_error = exc
            if attempt == attempts - 1:
                break
            time.sleep(delay)
            delay *= backoff
    assert last_error is not None
    raise last_error

