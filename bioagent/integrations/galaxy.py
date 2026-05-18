from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any
import json
import urllib.error
import urllib.request

from bioagent.config import GalaxyServerSettings, GalaxySettings, Settings

try:
    from bioblend.galaxy import GalaxyInstance
except ImportError:  # pragma: no cover - optional dependency at test time
    GalaxyInstance = None  # type: ignore[assignment]


class GalaxyIntegrationError(RuntimeError):
    pass


@dataclass
class GalaxyJobHandle:
    history_id: str
    job_id: str
    tool_id: str
    state: str
    host: str
    server_name: str = "base"
    output_path: str | None = None
    invocation_id: str | None = None
    metadata: dict[str, Any] | None = None


def resolve_galaxy_server(
    settings: Settings,
    *,
    requested: str | None = None,
    planner_selected: str | None = None,
    runtime_options: dict[str, object] | None = None,
) -> tuple[str, GalaxyServerSettings]:
    candidate = requested or _runtime_server(runtime_options) or planner_selected or settings.default_galaxy_server or "base"
    if candidate in settings.galaxy_servers:
        return candidate, settings.galaxy_servers[candidate]
    if requested or planner_selected or _runtime_server(runtime_options):
        raise GalaxyIntegrationError(f"Unknown Galaxy server profile '{candidate}'.")
    return "legacy", _legacy_to_server(settings.galaxy)


class GalaxyClient:
    def __init__(self, settings: GalaxyServerSettings | GalaxySettings, server_name: str = "base") -> None:
        self.settings = _coerce_server_settings(settings)
        self.server_name = server_name
        self._backend = _BioBlendBackend(self.settings) if GalaxyInstance is not None else _HttpGalaxyBackend(self.settings)

    def is_configured(self) -> bool:
        return bool(self.settings.enabled and self.settings.api_key.strip())

    def readiness_probe(self) -> dict[str, Any]:
        if not self.settings.enabled:
            return {"ok": False, "provider": "galaxy", "detail": "Galaxy integration is disabled.", "server_name": self.server_name}
        if not self.settings.api_key.strip():
            return {"ok": False, "provider": "galaxy", "detail": "Galaxy API key is not configured.", "server_name": self.server_name}
        try:
            payload = self._backend.version()
        except Exception as exc:
            return {"ok": False, "provider": "galaxy", "detail": f"Galaxy API probe failed: {exc}", "server_name": self.server_name}
        version = str((payload or {}).get("version_major") or (payload or {}).get("version", "unknown"))
        return {
            "ok": True,
            "provider": "galaxy",
            "detail": f"Galaxy API reachable at {self.settings.url} (version {version}).",
            "server_name": self.server_name,
        }

    def inspect_histories(self) -> list[dict[str, Any]]:
        if not self.is_configured():
            return []
        payload = self._backend.list_histories()
        return list(payload if isinstance(payload, list) else [])

    def check_job_compatibility(self, job_type: str) -> dict[str, Any]:
        if not self.is_configured():
            return {"ok": False, "reason": "Galaxy is not configured.", "server_name": self.server_name}
        tool_id = self.settings.default_tools.get(job_type)
        if not tool_id:
            return {
                "ok": False,
                "reason": f"No Galaxy tool mapping is configured for job type '{job_type}'.",
                "server_name": self.server_name,
            }
        if not self._backend.tool_exists(tool_id):
            return {
                "ok": False,
                "reason": f"Galaxy server '{self.server_name}' does not expose tool '{tool_id}'.",
                "server_name": self.server_name,
                "tool_id": tool_id,
            }
        return {"ok": True, "server_name": self.server_name, "tool_id": tool_id}

    def submit_job(
        self,
        *,
        job_type: str,
        inputs: dict[str, Any],
        output_dir: str | Path,
        history_name: str | None = None,
    ) -> GalaxyJobHandle:
        if not self.is_configured():
            raise GalaxyIntegrationError("Galaxy is not configured.")
        compatibility = self.check_job_compatibility(job_type)
        if not compatibility.get("ok"):
            raise GalaxyIntegrationError(str(compatibility.get("reason")))
        tool_id = str(compatibility["tool_id"])
        history_id = self._ensure_history(history_name)
        response = self._backend.run_tool(history_id, tool_id, inputs)
        outputs = list((response or {}).get("outputs", []) or [])
        jobs = list((response or {}).get("jobs", []) or [])
        job_id = str(jobs[0].get("id") if jobs else "")
        output_path = None
        if outputs:
            artifact_dir = Path(output_dir)
            artifact_dir.mkdir(parents=True, exist_ok=True)
            output_path = str(artifact_dir / f"{job_type}_{job_id or 'pending'}.json")
        return GalaxyJobHandle(
            history_id=history_id,
            job_id=job_id,
            tool_id=tool_id,
            state=str((jobs[0] if jobs else {}).get("state", "new")),
            host=self.settings.url,
            server_name=self.server_name,
            output_path=output_path,
            metadata={"outputs": outputs, "request": {"history_id": history_id, "tool_id": tool_id, "inputs": inputs}, "response": response},
        )

    def poll_job(self, handle: GalaxyJobHandle) -> GalaxyJobHandle:
        if not handle.job_id:
            return handle
        payload = self._backend.show_job(handle.job_id)
        handle.state = str((payload or {}).get("state", handle.state))
        handle.metadata = {**(handle.metadata or {}), "job_status": payload}
        return handle

    def download_artifact(self, handle: GalaxyJobHandle, dataset_id: str, destination: str | Path | None = None) -> str:
        target = Path(destination or handle.output_path or f"{dataset_id}.dat")
        target.parent.mkdir(parents=True, exist_ok=True)
        self._backend.download_dataset(handle.history_id, dataset_id, target)
        handle.output_path = str(target)
        return str(target)

    def _ensure_history(self, history_name: str | None = None) -> str:
        name = history_name or f"{self.settings.history_name_prefix}-run"
        payload = self._backend.create_history(name)
        history_id = str((payload or {}).get("id", ""))
        if not history_id:
            raise GalaxyIntegrationError("Galaxy did not return a history id.")
        return history_id

    def _request_json(self, path: str, *, method: str = "GET", payload: dict[str, Any] | None = None) -> Any:
        if isinstance(self._backend, _HttpGalaxyBackend):
            return self._backend._request_json(path, method=method, payload=payload)
        raise GalaxyIntegrationError("Low-level JSON requests are only available through the HTTP fallback backend.")


class GalaxyService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def client_for(
        self,
        *,
        requested: str | None = None,
        planner_selected: str | None = None,
        runtime_options: dict[str, object] | None = None,
    ) -> tuple[str, GalaxyClient]:
        server_name, server_settings = resolve_galaxy_server(
            self.settings,
            requested=requested,
            planner_selected=planner_selected,
            runtime_options=runtime_options,
        )
        return server_name, GalaxyClient(server_settings, server_name=server_name)

    def readiness_probes(self) -> dict[str, dict[str, Any]]:
        probes: dict[str, dict[str, Any]] = {}
        for server_name, server_settings in self.settings.galaxy_servers.items():
            probes[server_name] = GalaxyClient(server_settings, server_name=server_name).readiness_probe()
        if not probes:
            probes["legacy"] = GalaxyClient(self.settings.galaxy, server_name="legacy").readiness_probe()
        return probes


class _BioBlendBackend:
    def __init__(self, settings: GalaxyServerSettings) -> None:
        self.settings = settings
        self.instance = GalaxyInstance(url=settings.url, key=settings.api_key)

    def version(self) -> dict[str, Any]:
        return dict(self.instance.config.get_version())

    def list_histories(self) -> list[dict[str, Any]]:
        return list(self.instance.histories.get_histories())

    def create_history(self, name: str) -> dict[str, Any]:
        return dict(self.instance.histories.create_history(name=name))

    def tool_exists(self, tool_id: str) -> bool:
        try:
            matches = self.instance.tools.get_tools(tool_id=tool_id)
        except TypeError:
            matches = self.instance.tools.get_tools()
        except Exception:
            matches = []
        if matches:
            return any(str(item.get("id", "")) == tool_id for item in matches)
        try:
            payload = self.instance.tools.show_tool(tool_id, io_details=False, link_details=False)
        except Exception:
            return False
        return bool(payload)

    def run_tool(self, history_id: str, tool_id: str, inputs: dict[str, Any]) -> dict[str, Any]:
        return dict(self.instance.tools.run_tool(history_id, tool_id, inputs))

    def show_job(self, job_id: str) -> dict[str, Any]:
        return dict(self.instance.jobs.show_job(job_id))

    def download_dataset(self, history_id: str, dataset_id: str, destination: Path) -> None:
        self.instance.datasets.download_dataset(dataset_id, file_path=str(destination), use_default_filename=False, wait_for_completion=False)


class _HttpGalaxyBackend:
    def __init__(self, settings: GalaxyServerSettings) -> None:
        self.settings = settings

    def version(self) -> dict[str, Any]:
        return dict(self._request_json("/api/version"))

    def list_histories(self) -> list[dict[str, Any]]:
        payload = self._request_json("/api/histories")
        return list(payload if isinstance(payload, list) else [])

    def create_history(self, name: str) -> dict[str, Any]:
        return dict(self._request_json("/api/histories", method="POST", payload={"name": name}))

    def tool_exists(self, tool_id: str) -> bool:
        try:
            payload = self._request_json(f"/api/tools/{tool_id}")
        except GalaxyIntegrationError:
            payload = None
        if payload:
            return True
        try:
            tools = self._request_json("/api/tools?in_panel=false")
        except GalaxyIntegrationError:
            return False
        return any(str(item.get("id", "")) == tool_id for item in list(tools or []))

    def run_tool(self, history_id: str, tool_id: str, inputs: dict[str, Any]) -> dict[str, Any]:
        return dict(
            self._request_json(
                "/api/tools",
                method="POST",
                payload={"history_id": history_id, "tool_id": tool_id, "inputs": inputs},
            )
        )

    def show_job(self, job_id: str) -> dict[str, Any]:
        return dict(self._request_json(f"/api/jobs/{job_id}"))

    def download_dataset(self, history_id: str, dataset_id: str, destination: Path) -> None:
        url = self._build_url(f"/api/histories/{history_id}/contents/{dataset_id}/display")
        request = urllib.request.Request(url, headers=self._headers())
        with urllib.request.urlopen(request, timeout=60) as response:
            destination.write_bytes(response.read())

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.settings.api_key.strip():
            headers["x-api-key"] = self.settings.api_key.strip()
        return headers

    def _build_url(self, path: str) -> str:
        return f"{self.settings.url.rstrip('/')}/{path.lstrip('/')}"

    def _request_json(self, path: str, *, method: str = "GET", payload: dict[str, Any] | None = None) -> Any:
        data = None
        headers = self._headers()
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(self._build_url(path), data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            raise GalaxyIntegrationError(f"Galaxy request failed ({exc.code}): {detail or exc.reason}") from exc
        except urllib.error.URLError as exc:
            raise GalaxyIntegrationError(f"Galaxy request failed: {exc.reason}") from exc
        if not raw:
            return {}
        return json.loads(raw)


def _runtime_server(runtime_options: dict[str, object] | None) -> str | None:
    value = (runtime_options or {}).get("galaxy_server")
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _coerce_server_settings(settings: GalaxyServerSettings | GalaxySettings) -> GalaxyServerSettings:
    if isinstance(settings, GalaxyServerSettings):
        return settings
    return _legacy_to_server(settings)


def _legacy_to_server(settings: GalaxySettings) -> GalaxyServerSettings:
    return GalaxyServerSettings(
        enabled=settings.enabled,
        url=settings.base_url,
        api_key=settings.api_key,
        history_name_prefix=settings.history_name_prefix,
        default_tools=dict(settings.default_tools),
        poll_interval_seconds=settings.poll_interval_seconds,
        download_dir=settings.download_dir,
        browser_fallback=settings.browser_fallback,
        domains=["general_genomics"],
    )
