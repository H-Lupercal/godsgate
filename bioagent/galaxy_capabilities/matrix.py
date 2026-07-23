from __future__ import annotations

from bioagent.config import Settings
from bioagent.galaxy_capabilities.planner import SUPPORTED_TOOL_TEMPLATES
from bioagent.galaxy_sources import TrustedSourceCatalog
from bioagent.galaxy_tools.registry import GalaxyToolRegistry
from bioagent.galaxy_workflows.registry import GalaxyWorkflowRegistry
from bioagent.integrations.galaxy import GalaxyClient
from bioagent.research.execution import build_capability_status


STATE_ORDER = (
    "trusted_source",
    "trusted_registry_entry",
    "planner_template",
    "live_visible",
    "workflow_imported",
    "end_to_end_smoke_tested",
)


def build_capability_matrix(settings: Settings, *, client: GalaxyClient | None = None) -> dict[str, object]:
    """Combine configured trust, planner, and live Galaxy visibility into one matrix."""

    active_client = client or _build_client(settings)
    galaxy_auth = _galaxy_auth(active_client)
    local_status = {} if client is not None else _safe_capability_status(settings)
    rows = [
        *_local_rows(local_status),
        *_galaxy_rows(settings, active_client, galaxy_auth),
    ]
    return {"rows": rows, "galaxy_auth": galaxy_auth}


def _galaxy_rows(settings: Settings, client: GalaxyClient | None, galaxy_auth: dict[str, object]) -> list[dict[str, object]]:
    source_catalog = TrustedSourceCatalog.load(settings.galaxy_tool_registry.trusted_sources_path)
    tool_registry = GalaxyToolRegistry.load(settings.galaxy_tool_registry.tool_registry_path)
    workflow_registry = GalaxyWorkflowRegistry.load(settings.galaxy_workflow_registry.workflow_registry_path)
    rows: dict[tuple[str, str, str], dict[str, object]] = {}

    for source in source_catalog.entries:
        for subtype in source.analysis_subtypes or ["unknown"]:
            capability_id = source.tool_id or source.workflow_trs_id or source.source_id
            key = (source.kind, subtype, capability_id)
            row = rows.setdefault(key, _empty_galaxy_row(kind=source.kind, task=subtype, capability_id=capability_id, source_id=source.source_id))
            states = _states(row)
            states["trusted_source"] = True
            row["description"] = row.get("description") or source.description
            row["local"] = "no"

    for entry in tool_registry.entries:
        for subtype in entry.analysis_subtypes or ["unknown"]:
            key = ("tool", subtype, entry.tool_id or entry.registry_id)
            row = rows.setdefault(key, _empty_galaxy_row(kind="tool", task=subtype, capability_id=entry.tool_id or entry.registry_id, source_id=entry.source_id))
            states = _states(row)
            states["trusted_registry_entry"] = bool(entry.trusted)
            states["planner_template"] = _tool_has_planner_template(subtype, entry)
            states["end_to_end_smoke_tested"] = entry.validated or _smoke_tested(entry.validation)
            if _authenticated(galaxy_auth):
                states["live_visible"] = _tool_live_visible(client, entry.tool_id)
            row["registry_id"] = entry.registry_id
            row["trust_tier"] = entry.trust_tier
            row["description"] = row.get("description") or entry.description

    for entry in workflow_registry.entries:
        for subtype in entry.analysis_subtypes or ["unknown"]:
            key = ("workflow", subtype, entry.workflow_id or entry.registry_id)
            row = rows.setdefault(key, _empty_galaxy_row(kind="workflow", task=subtype, capability_id=entry.workflow_id or entry.registry_id, source_id=entry.source_id))
            states = _states(row)
            states["trusted_registry_entry"] = bool(entry.trusted)
            states["planner_template"] = bool(entry.input_roles)
            states["workflow_imported"] = entry.source_type in {"account", "imported"}
            states["end_to_end_smoke_tested"] = entry.validated or bool(entry.last_verified_ok) or _smoke_tested(entry.validation)
            if _authenticated(galaxy_auth):
                states["live_visible"] = _workflow_live_visible(client, entry.workflow_id)
            row["registry_id"] = entry.registry_id
            row["trust_tier"] = entry.trust_tier
            row["description"] = row.get("description") or entry.description

    finalized = [_finalize_galaxy_row(row, galaxy_auth) for row in rows.values()]
    finalized.sort(key=lambda item: (str(item.get("task")), str(item.get("kind")), str(item.get("capability_id"))))
    return finalized


def _empty_galaxy_row(*, kind: str, task: str, capability_id: str, source_id: str = "") -> dict[str, object]:
    return {
        "category": "galaxy",
        "kind": kind,
        "task": task,
        "capability_id": capability_id,
        "source_id": source_id,
        "local": "no",
        "states": {state: False for state in STATE_ORDER},
        "state": "trusted_source",
        "runnable": "no",
        "blocker": None,
    }


def _finalize_galaxy_row(row: dict[str, object], galaxy_auth: dict[str, object]) -> dict[str, object]:
    states = _states(row)
    row["state"] = _highest_state(states)
    if not _authenticated(galaxy_auth):
        row["runnable"] = "no"
        row["blocker"] = str(galaxy_auth.get("blocker") or "galaxy_authentication_required")
        states["live_visible"] = False
        return row
    missing = _first_missing_for_runnable(states, bool(str(row.get("trust_tier") or "") == "validated"))
    row["runnable"] = "yes" if missing is None else "no"
    row["blocker"] = missing
    return row


def _first_missing_for_runnable(states: dict[str, bool], trusted_validated: bool) -> str | None:
    for state in ("planner_template", "live_visible"):
        if not states.get(state):
            return f"{state}_missing"
    if not (states.get("end_to_end_smoke_tested") or trusted_validated):
        return "end_to_end_smoke_tested_missing"
    return None


def _local_rows(status: dict[str, object]) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for key, payload in sorted(status.items()):
        if key == "galaxy":
            continue
        item = dict(payload or {}) if isinstance(payload, dict) else {}
        ready = bool(item.get("ready"))
        remote = bool(item.get("remote_data")) or str(item.get("provider") or "").lower() in {
            "biohub",
            "biolib",
            "foldseek",
            "galaxy",
            "modal",
            "nvidia",
        }
        rows.append(
            {
                "category": "hosted" if remote else "local",
                "kind": "hosted" if remote else "local",
                "task": key,
                "capability_id": key,
                "local": "no" if remote else ("yes" if ready else ("maybe" if item.get("configured") else "no")),
                "states": {state: False for state in STATE_ORDER},
                "state": "local_ready" if ready else "local_unavailable",
                "runnable": "yes" if ready else "no",
                "blocker": None if ready else str(item.get("blocker") or "local_capability_unavailable"),
                **({"dataset_status": item["dataset_status"]} if "dataset_status" in item else {}),
            }
        )
    return rows


def _build_client(settings: Settings) -> GalaxyClient | None:
    server_name = str(getattr(settings, "default_galaxy_server", "base") or "base")
    server = settings.galaxy_servers.get(server_name) if hasattr(settings, "galaxy_servers") else None
    if server is None:
        server = getattr(settings, "galaxy", None)
    if server is None:
        return None
    return GalaxyClient(server, server_name=server_name)


def _galaxy_auth(client: GalaxyClient | None) -> dict[str, object]:
    if client is None:
        return {
            "service_reachable": False,
            "authenticated": False,
            "blocker": "galaxy_unavailable",
            "status_code": None,
        }
    try:
        payload = dict(client.authenticated_probe(timeout=10.0) or {})
    except Exception as exc:
        return {
            "service_reachable": False,
            "authenticated": False,
            "blocker": "probe_error",
            "status_code": None,
            "detail": str(exc),
        }
    status_code = payload.get("status_code")
    blocker = payload.get("blocker")
    if status_code in {401, 403}:
        blocker = f"auth_required_{status_code}"
    return {
        "service_reachable": bool(payload.get("service_reachable") or payload.get("reachable")),
        "authenticated": bool(payload.get("authenticated")),
        "blocker": blocker,
        "status_code": status_code,
        "detail": payload.get("detail"),
    }


def _authenticated(galaxy_auth: dict[str, object]) -> bool:
    return bool(galaxy_auth.get("service_reachable") and galaxy_auth.get("authenticated") and not galaxy_auth.get("blocker"))


def _safe_capability_status(settings: Settings) -> dict[str, object]:
    try:
        return dict(build_capability_status(settings) or {})
    except Exception as exc:
        return {"capability_status": {"configured": False, "ready": False, "blocker": f"capability_status_error:{exc.__class__.__name__}"}}


def _tool_has_planner_template(analysis_subtype: str, entry: object) -> bool:
    haystack = " ".join(
        [
            str(getattr(entry, "registry_id", "")),
            str(getattr(entry, "tool_id", "")),
            str(getattr(entry, "description", "")),
            " ".join(list(getattr(entry, "selection_keywords", []) or [])),
        ]
    ).lower()
    if "deseq" in haystack:
        return "deseq2" in SUPPORTED_TOOL_TEMPLATES.get(str(analysis_subtype), set())
    if "bakta" in haystack:
        return "bakta" in SUPPORTED_TOOL_TEMPLATES.get(str(analysis_subtype), set())
    if "prokka" in haystack:
        return "prokka" in SUPPORTED_TOOL_TEMPLATES.get(str(analysis_subtype), set())
    if "busco" in haystack:
        return "busco" in SUPPORTED_TOOL_TEMPLATES.get(str(analysis_subtype), set())
    return False


def _tool_live_visible(client: GalaxyClient | None, tool_id: str) -> bool:
    if client is None or not str(tool_id or "").strip():
        return False
    try:
        payload = dict(client.show_tool(tool_id) or {})
    except Exception:
        return False
    return bool(payload.get("id") or payload.get("tool_id") or payload.get("name"))


def _workflow_live_visible(client: GalaxyClient | None, workflow_id: str) -> bool:
    if client is None or not str(workflow_id or "").strip():
        return False
    try:
        return bool(client.workflow_exists(workflow_id))
    except Exception:
        return False


def _smoke_tested(value: object) -> bool:
    payload = dict(value or {}) if isinstance(value, dict) else {}
    return bool(payload.get("end_to_end_smoke_tested") or payload.get("smoke_tested") or payload.get("last_smoke_test_ok"))


def _states(row: dict[str, object]) -> dict[str, bool]:
    states = row.setdefault("states", {state: False for state in STATE_ORDER})
    if not isinstance(states, dict):
        states = {state: False for state in STATE_ORDER}
        row["states"] = states
    return states  # type: ignore[return-value]


def _highest_state(states: dict[str, bool]) -> str:
    for state in reversed(STATE_ORDER):
        if states.get(state):
            return state
    return "trusted_source"
