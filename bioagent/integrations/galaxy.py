from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any
import json
import urllib.error
import urllib.parse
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
    workflow_id: str | None = None
    metadata: dict[str, Any] | None = None


def resolve_galaxy_server(
    settings: Settings,
    *,
    requested: str | None = None,
    planner_selected: str | None = None,
    runtime_options: dict[str, object] | None = None,
) -> tuple[str, GalaxyServerSettings]:
    explicit = requested or _runtime_server(runtime_options)
    if explicit:
        if explicit == "base" and "base" in settings.galaxy_servers:
            return "base", settings.galaxy_servers["base"]
        raise GalaxyIntegrationError(f"Unknown Galaxy server profile '{explicit}'. Godsgate only supports the 'base' usegalaxy.org profile.")
    candidate = planner_selected or settings.default_galaxy_server or "base"
    if candidate != "base":
        candidate = "base"
    if candidate in settings.galaxy_servers:
        return candidate, settings.galaxy_servers[candidate]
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

    def workflow_catalog_probe(self) -> dict[str, Any]:
        if not self.is_configured():
            return {"ok": False, "detail": "Galaxy is not configured.", "workflow_count": 0, "server_name": self.server_name}
        if not self.settings.dynamic_workflow_discovery:
            return {"ok": False, "detail": "Dynamic workflow discovery is disabled.", "workflow_count": 0, "server_name": self.server_name}
        try:
            workflows = list(self._backend.list_workflows() or [])
        except Exception as exc:
            return {"ok": False, "detail": f"Workflow catalog probe failed: {exc}", "workflow_count": 0, "server_name": self.server_name}
        return {
            "ok": True,
            "detail": f"Workflow discovery is available with {len(workflows)} visible workflows.",
            "workflow_count": len(workflows),
            "server_name": self.server_name,
        }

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

    def check_workflow_compatibility(self, analysis_type: str) -> dict[str, Any]:
        if not self.is_configured():
            return {"ok": False, "reason": "Galaxy is not configured.", "server_name": self.server_name}
        mapping = dict(self.settings.workflow_mappings.get(analysis_type, {}) or {})
        workflow_id = str(mapping.get("workflow_id", "")).strip()
        if not workflow_id:
            return {
                "ok": False,
                "reason": f"No Galaxy workflow mapping is configured for analysis type '{analysis_type}'.",
                "server_name": self.server_name,
            }
        if not self._backend.workflow_exists(workflow_id):
            return {
                "ok": False,
                "reason": f"Galaxy server '{self.server_name}' does not expose workflow '{workflow_id}'.",
                "server_name": self.server_name,
                "workflow_id": workflow_id,
            }
        return {"ok": True, "server_name": self.server_name, "workflow_id": workflow_id, "mapping": mapping}

    def discover_workflow_candidates(self, analysis_type: str) -> list[dict[str, Any]]:
        if not self.is_configured():
            return []
        if not self.settings.dynamic_workflow_discovery:
            return []
        mapping = dict(self.settings.workflow_mappings.get(analysis_type, {}) or {})
        workflow_summaries = list(self._backend.list_workflows() or [])
        candidates: list[dict[str, Any]] = []
        for summary in workflow_summaries:
            workflow_id = str(summary.get("id", "")).strip()
            if not workflow_id:
                continue
            details = dict(self._backend.show_workflow(workflow_id) or {})
            steps = details.get("steps", {}) if isinstance(details, dict) else {}
            step_values = list(steps.values()) if isinstance(steps, dict) else list(steps or [])
            input_labels = [
                str(step.get("label") or step.get("name") or "").strip()
                for step in step_values
                if isinstance(step, dict) and str(step.get("type", "")).lower() == "data_input"
            ]
            candidate = {
                "id": workflow_id,
                "name": str(details.get("name") or summary.get("name") or "").strip(),
                "owner": str(details.get("owner") or summary.get("owner") or "").strip(),
                "published": bool(details.get("published", summary.get("published", False))),
                "importable": bool(details.get("importable", summary.get("importable", False))),
                "annotation": str(details.get("annotation") or summary.get("annotation") or "").strip(),
                "step_count": len(step_values),
                "input_labels": [item for item in input_labels if item],
                "configured_fallback_workflow_id": str(mapping.get("workflow_id", "")).strip(),
                "analysis_type": analysis_type,
            }
            candidates.append(candidate)
        return candidates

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
        if handle.invocation_id:
            payload = self._backend.show_invocation(handle.invocation_id)
            handle.state = str((payload or {}).get("state", handle.state))
            handle.metadata = {**(handle.metadata or {}), "invocation_status": payload}
            return handle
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

    def submit_workflow_run(
        self,
        *,
        analysis_type: str,
        input_paths: dict[str, str | Path],
        output_dir: str | Path,
        history_name: str | None = None,
        parameters: dict[str, Any] | None = None,
        workflow_resolution: dict[str, Any] | None = None,
    ) -> GalaxyJobHandle:
        resolution = dict(workflow_resolution or {})
        compatibility = self.check_workflow_compatibility(analysis_type)
        if not compatibility.get("ok"):
            raise GalaxyIntegrationError(str(compatibility.get("reason")))
        mapping = dict(compatibility.get("mapping", {}) or {})
        workflow_id = str(compatibility.get("workflow_id", ""))
        selected_workflow_id = str(resolution.get("selected_workflow_id", "")).strip()
        input_role_mapping = dict(resolution.get("input_role_mapping", {}) or {})
        if selected_workflow_id:
            if not self._backend.workflow_exists(selected_workflow_id):
                raise GalaxyIntegrationError(f"Galaxy server '{self.server_name}' does not expose workflow '{selected_workflow_id}'.")
            workflow_id = selected_workflow_id
        history_id = self._ensure_history(history_name)
        uploaded_inputs: dict[str, dict[str, str]] = {}
        input_roles = dict(mapping.get("input_roles", {}) or {})
        for local_role, file_path in input_paths.items():
            dataset_payload = self._backend.upload_file(history_id, Path(file_path))
            dataset_id = _extract_uploaded_dataset_id(dataset_payload)
            if not dataset_id:
                raise GalaxyIntegrationError(f"Galaxy upload for role '{local_role}' did not return a dataset id.")
            remote_role = str(input_role_mapping.get(local_role) or input_roles.get(local_role, local_role))
            uploaded_inputs[remote_role] = {"src": "hda", "id": dataset_id}
        response = self._backend.invoke_workflow(workflow_id, history_id, uploaded_inputs, parameters or {})
        artifact_dir = Path(output_dir)
        artifact_dir.mkdir(parents=True, exist_ok=True)
        handle = GalaxyJobHandle(
            history_id=history_id,
            job_id=str(_extract_first_job_id(response) or ""),
            tool_id="",
            state=str((response or {}).get("state", "new")),
            host=self.settings.url,
            server_name=self.server_name,
            output_path=str(artifact_dir / f"{analysis_type}_{history_id}.json"),
            invocation_id=str((response or {}).get("id", "")) or None,
            workflow_id=workflow_id,
            metadata={
                "analysis_type": analysis_type,
                "workflow_mapping": mapping,
                "workflow_resolution": resolution,
                "uploaded_inputs": uploaded_inputs,
                "response": response,
            },
        )
        return handle

    def collect_workflow_outputs(
        self,
        handle: GalaxyJobHandle,
        *,
        analysis_type: str,
        destination_dir: str | Path,
        workflow_resolution: dict[str, Any] | None = None,
    ) -> dict[str, str]:
        mapping = dict(self.settings.workflow_mappings.get(analysis_type, {}) or {})
        resolution = dict(workflow_resolution or {})
        output_roles = dict(resolution.get("output_role_mapping", {}) or mapping.get("output_roles", {}) or {})
        datasets = self._backend.list_history_datasets(handle.history_id)
        role_map = _match_output_roles(datasets, output_roles)
        downloaded: dict[str, str] = {}
        target_dir = Path(destination_dir)
        target_dir.mkdir(parents=True, exist_ok=True)
        for role, dataset in role_map.items():
            dataset_id = str(dataset.get("id", "")).strip()
            if not dataset_id:
                continue
            destination = target_dir / f"{role}.json"
            self._backend.download_dataset(handle.history_id, dataset_id, destination)
            downloaded[role] = str(destination)
        handle.metadata = {**(handle.metadata or {}), "downloaded_outputs": downloaded, "history_datasets": datasets}
        return downloaded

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

    def workflow_exists(self, workflow_id: str) -> bool:
        try:
            matches = self.instance.workflows.get_workflows(workflow_id=workflow_id)
        except TypeError:
            matches = self.instance.workflows.get_workflows()
        except Exception:
            matches = []
        if matches:
            return any(str(item.get("id", "")) == workflow_id for item in matches)
        try:
            payload = self.instance.workflows.show_workflow(workflow_id)
        except Exception:
            return False
        return bool(payload)

    def list_workflows(self) -> list[dict[str, Any]]:
        return list(self.instance.workflows.get_workflows() or [])

    def show_workflow(self, workflow_id: str) -> dict[str, Any]:
        return dict(self.instance.workflows.show_workflow(workflow_id))

    def upload_file(self, history_id: str, file_path: Path) -> dict[str, Any]:
        return dict(self.instance.tools.upload_file(str(file_path), history_id))

    def invoke_workflow(self, workflow_id: str, history_id: str, inputs: dict[str, Any], parameters: dict[str, Any]) -> dict[str, Any]:
        return dict(self.instance.workflows.invoke_workflow(workflow_id, inputs=inputs, history_id=history_id, params=parameters))

    def show_invocation(self, invocation_id: str) -> dict[str, Any]:
        return dict(self.instance.invocations.show_invocation(invocation_id))

    def list_history_datasets(self, history_id: str) -> list[dict[str, Any]]:
        return list(self.instance.histories.show_history(history_id, contents=True, deleted=False, visible=True) or [])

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
            payload = self._request_json(f"/api/tools/{urllib.parse.quote(tool_id, safe='')}")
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

    def workflow_exists(self, workflow_id: str) -> bool:
        try:
            payload = self._request_json(f"/api/workflows/{urllib.parse.quote(workflow_id, safe='')}")
        except GalaxyIntegrationError:
            payload = None
        if payload:
            return True
        try:
            workflows = self._request_json("/api/workflows")
        except GalaxyIntegrationError:
            return False
        return any(str(item.get("id", "")) == workflow_id for item in list(workflows or []))

    def list_workflows(self) -> list[dict[str, Any]]:
        payload = self._request_json("/api/workflows")
        return list(payload if isinstance(payload, list) else [])

    def show_workflow(self, workflow_id: str) -> dict[str, Any]:
        return dict(self._request_json(f"/api/workflows/{urllib.parse.quote(workflow_id, safe='')}"))

    def upload_file(self, history_id: str, file_path: Path) -> dict[str, Any]:
        raise GalaxyIntegrationError("Galaxy workflow file uploads require the BioBlend backend.")

    def invoke_workflow(self, workflow_id: str, history_id: str, inputs: dict[str, Any], parameters: dict[str, Any]) -> dict[str, Any]:
        return dict(self._request_json(f"/api/workflows/{urllib.parse.quote(workflow_id, safe='')}/invocations", method="POST", payload={"history": f"hist_id={history_id}", "inputs": inputs, "parameters": parameters}))

    def show_invocation(self, invocation_id: str) -> dict[str, Any]:
        return dict(self._request_json(f"/api/invocations/{urllib.parse.quote(invocation_id, safe='')}"))

    def list_history_datasets(self, history_id: str) -> list[dict[str, Any]]:
        payload = self._request_json(f"/api/histories/{urllib.parse.quote(history_id, safe='')}/contents")
        return list(payload if isinstance(payload, list) else [])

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
        workflow_mappings=dict(settings.workflow_mappings),
        poll_interval_seconds=settings.poll_interval_seconds,
        download_dir=settings.download_dir,
        browser_fallback=settings.browser_fallback,
        domains=["general_genomics"],
    )


def _extract_uploaded_dataset_id(payload: dict[str, Any]) -> str | None:
    outputs = list((payload or {}).get("outputs", []) or [])
    if outputs:
        return str(outputs[0].get("id", "")).strip() or None
    if payload.get("id"):
        return str(payload.get("id")).strip() or None
    return None


def _extract_first_job_id(payload: dict[str, Any]) -> str | None:
    jobs = list((payload or {}).get("jobs", []) or [])
    if jobs:
        return str(jobs[0].get("id", "")).strip() or None
    return None


def _match_output_roles(datasets: list[dict[str, Any]], output_roles: dict[str, Any]) -> dict[str, dict[str, Any]]:
    role_map: dict[str, dict[str, Any]] = {}
    normalized_datasets = [dict(item or {}) for item in datasets if str(dict(item or {}).get("deleted", "")).lower() not in {"true", "1"}]
    for role, expected_name in output_roles.items():
        needle = str(expected_name).strip().lower()
        match = next(
            (
                item
                for item in normalized_datasets
                if str(item.get("name", "")).strip().lower() == needle
                or needle in str(item.get("name", "")).strip().lower()
            ),
            None,
        )
        if match is not None:
            role_map[str(role)] = match
    return role_map
