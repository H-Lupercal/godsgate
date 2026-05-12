from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from protein_function_agent.app.config import AgentConfig
from protein_function_agent.utils.retries import retry


class HttpError(RuntimeError):
    pass


def build_url(url: str, params: dict[str, Any] | None = None) -> str:
    params = {k: v for k, v in (params or {}).items() if v is not None}
    if not params:
        return url
    separator = "&" if "?" in url else "?"
    return f"{url}{separator}{urllib.parse.urlencode(params, doseq=True)}"


def request_text(
    url: str,
    *,
    params: dict[str, Any] | None = None,
    method: str = "GET",
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
    config: AgentConfig | None = None,
    timeout: float | None = None,
    attempts: int = 3,
) -> str:
    config = config or AgentConfig.from_env()
    final_url = build_url(url, params)
    request_headers = {
        "User-Agent": config.user_agent,
        "Accept": "*/*",
    }
    request_headers.update(headers or {})

    def do_request() -> str:
        request = urllib.request.Request(
            final_url,
            data=data,
            method=method,
            headers=request_headers,
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout or config.http_timeout_seconds) as response:
                encoding = response.headers.get_content_charset() or "utf-8"
                return response.read().decode(encoding, errors="replace")
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise HttpError(f"HTTP {exc.code} from {final_url}: {body[:500]}") from exc
        except urllib.error.URLError as exc:
            raise HttpError(f"network error calling {final_url}: {exc}") from exc

    return retry(do_request, attempts=attempts, retry_exceptions=(HttpError, TimeoutError, OSError))


def request_json(
    url: str,
    *,
    params: dict[str, Any] | None = None,
    config: AgentConfig | None = None,
    timeout: float | None = None,
    attempts: int = 3,
) -> dict[str, Any]:
    text = request_text(
        url,
        params=params,
        headers={"Accept": "application/json"},
        config=config,
        timeout=timeout,
        attempts=attempts,
    )
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise HttpError(f"response was not valid JSON from {url}: {text[:300]}") from exc


def post_form(
    url: str,
    *,
    data: dict[str, Any],
    config: AgentConfig | None = None,
    timeout: float | None = None,
    attempts: int = 3,
) -> str:
    encoded = urllib.parse.urlencode({k: v for k, v in data.items() if v is not None}).encode("utf-8")
    return request_text(
        url,
        method="POST",
        data=encoded,
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "text/plain, application/json, */*",
        },
        config=config,
        timeout=timeout,
        attempts=attempts,
    )

