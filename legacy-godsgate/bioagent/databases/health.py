from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any
import urllib.error
import urllib.request

from bioagent.config import Settings
from bioagent.databases.connectors import build_connectors


@dataclass(frozen=True)
class ConnectorHealthCheck:
    name: str
    url: str
    status: str
    http_status: int | None
    classification: str
    required: bool
    detail: str
    guidance: str


def classify_connector_error(
    *,
    status: int | None = None,
    error: BaseException | None = None,
) -> dict[str, str]:
    if status is not None and 200 <= status < 400:
        return {"classification": "reachable", "status": "ok"}
    if status in {401, 403}:
        return {"classification": "access_denied", "status": "warning"}
    if status == 404:
        return {"classification": "route_or_query_not_found", "status": "warning"}
    if status == 429:
        return {"classification": "rate_limited", "status": "warning"}
    if status is not None:
        return {"classification": "http_error", "status": "warning"}
    if error is not None:
        return {"classification": "connection_failed", "status": "warning"}
    return {"classification": "not_tested", "status": "skipped"}


def check_database_connectors(
    settings: Settings,
    *,
    query: str = "TP53",
    timeout_seconds: int = 5,
) -> dict[str, Any]:
    if not settings.databases.enabled:
        return {
            "summary": {"ok": 0, "warning": 0, "failed": 0, "skipped": 1},
            "checks": [
                asdict(
                    ConnectorHealthCheck(
                        name="databases",
                        url="",
                        status="skipped",
                        http_status=None,
                        classification="not_tested",
                        required=False,
                        detail="Database connectors are disabled.",
                        guidance="Enable [databases] to run connector health checks.",
                    )
                )
            ],
        }

    enabled = set(settings.databases.enabled_connectors or [])
    disabled = set(settings.databases.disabled_connectors or [])
    checks: list[ConnectorHealthCheck] = []
    for connector in build_connectors(settings):
        if connector.name not in enabled or connector.name in disabled:
            continue
        url = connector.build_url(query)
        checks.append(_check_url(connector.name, url, timeout_seconds=timeout_seconds))
    return _health_payload(checks)


def _check_url(name: str, url: str, *, timeout_seconds: int) -> ConnectorHealthCheck:
    http_status: int | None = None
    error: BaseException | None = None
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "godsgate/1.0 connector-health"})
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            http_status = int(getattr(response, "status", 200) or 200)
    except urllib.error.HTTPError as exc:
        http_status = int(exc.code)
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        error = exc
    classified = classify_connector_error(status=http_status, error=error)
    classification = classified["classification"]
    status = classified["status"]
    return ConnectorHealthCheck(
        name=name,
        url=url,
        status=status,
        http_status=http_status,
        classification=classification,
        required=False,
        detail=_detail(name, classification, http_status=http_status, error=error),
        guidance=_guidance(classification),
    )


def _health_payload(checks: list[ConnectorHealthCheck]) -> dict[str, Any]:
    summary = {
        "ok": sum(1 for check in checks if check.status == "ok"),
        "warning": sum(1 for check in checks if check.status == "warning"),
        "failed": sum(1 for check in checks if check.status == "failed"),
        "skipped": sum(1 for check in checks if check.status == "skipped"),
    }
    return {"summary": summary, "checks": [asdict(check) for check in checks]}


def _detail(
    name: str,
    classification: str,
    *,
    http_status: int | None,
    error: BaseException | None,
) -> str:
    if classification == "reachable":
        return f"{name} connector health check reached the configured URL."
    if classification == "access_denied":
        return f"{name} connector reached the host, but access was denied with HTTP {http_status}."
    if classification == "route_or_query_not_found":
        return f"{name} connector reached the host, but the configured route or query returned HTTP 404."
    if classification == "http_error":
        return f"{name} connector returned HTTP {http_status}."
    if classification == "connection_failed":
        return f"{name} connector connection failed: {error}."
    return f"{name} connector was not tested."


def _guidance(classification: str) -> str:
    if classification == "reachable":
        return "Connector can be used as configured."
    if classification == "access_denied":
        return "Treat this optional connector as unavailable from this environment unless an API route, credentials, or access policy is configured."
    if classification == "route_or_query_not_found":
        return "Update the connector URL template or mark this connector as unavailable until a stable route is configured."
    if classification == "http_error":
        return "Prefer a typed API query or retry later; do not count this source as resolved evidence while it returns errors."
    if classification == "connection_failed":
        return "Treat this optional connector as unavailable until DNS, TLS, endpoint, or network compatibility is fixed."
    return "No connector health guidance available."
