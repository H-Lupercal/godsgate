from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from bioagent.config import GalaxyServerSettings, GalaxySettings, Settings
from bioagent.galaxy_workflows import is_placeholder_workflow_id

try:
    from bioblend.galaxy import GalaxyInstance
except ImportError:  # pragma: no cover - optional dependency at test time
    GalaxyInstance = None  # type: ignore[assignment]


class GalaxyIntegrationError(RuntimeError):
    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class GalaxyWorkflowReviewRequired(GalaxyIntegrationError):
    def __init__(self, review_payload: dict[str, Any]) -> None:
        self.review_payload = dict(review_payload or {})
        message = str(self.review_payload.get("message") or "Galaxy workflow review is required before auto-run.")
        super().__init__(message)


class GalaxyToolReviewRequired(GalaxyIntegrationError):
    def __init__(self, review_payload: dict[str, Any]) -> None:
        self.review_payload = dict(review_payload or {})
        message = str(self.review_payload.get("message") or "Galaxy tool review is required before auto-run.")
        super().__init__(message)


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

    def authenticated_probe(self, *, timeout: float = 10.0) -> dict[str, Any]:
        if not self.settings.enabled:
            return {
                "server_name": self.server_name,
                "service_reachable": False,
                "authenticated": False,
                "status_code": None,
                "blocker": "galaxy_disabled",
                "detail": "Galaxy integration is disabled.",
            }
        try:
            try:
                self._backend.version(timeout=timeout)
            except TypeError:
                self._backend.version()
        except Exception as exc:
            return {
                "server_name": self.server_name,
                "service_reachable": False,
                "authenticated": False,
                "status_code": _http_status_from_exception(exc),
                "blocker": "service_unreachable",
                "detail": f"Galaxy API probe failed: {exc}",
            }

        if not self.settings.api_key.strip():
            return {
                "server_name": self.server_name,
                "service_reachable": True,
                "authenticated": False,
                "status_code": None,
                "blocker": "api_key_missing",
                "detail": "Galaxy API key is not configured.",
            }

        try:
            try:
                identity = dict(self._backend.whoami(timeout=timeout) or {})
            except TypeError:
                identity = dict(self._backend.whoami() or {})
        except Exception as exc:
            code = _http_status_from_exception(exc)
            if code in {401, 403}:
                blocker = f"auth_required_{code}"
            else:
                blocker = "auth_probe_failed"
            return {
                "server_name": self.server_name,
                "service_reachable": True,
                "authenticated": False,
                "status_code": code,
                "blocker": blocker,
                "detail": str(exc),
            }

        identity_label = str(identity.get("username") or identity.get("email") or identity.get("id") or "").strip()
        if identity_label:
            if identity.get("active") is False:
                return {
                    "server_name": self.server_name,
                    "service_reachable": True,
                    "authenticated": True,
                    "status_code": 403,
                    "blocker": "account_activation_required_403",
                    "detail": "Galaxy account is authenticated but not activated.",
                }
            return {
                "server_name": self.server_name,
                "service_reachable": True,
                "authenticated": True,
                "status_code": None,
                "blocker": None,
                "detail": f"Authenticated as {identity_label}.",
            }
        return {
            "server_name": self.server_name,
            "service_reachable": True,
            "authenticated": False,
            "status_code": None,
            "blocker": "auth_required_401",
            "detail": "Galaxy /api/whoami returned no identity (anonymous).",
        }

    def inspect_histories(self) -> list[dict[str, Any]]:
        if not self.is_configured():
            return []
        payload = self._backend.list_histories()
        return list(payload if isinstance(payload, list) else [])

    def list_tools(self) -> list[dict[str, Any]]:
        if not self.is_configured():
            return []
        return list(self._backend.list_tools() or [])

    def show_tool(self, tool_id: str) -> dict[str, Any]:
        if not self.is_configured():
            return {}
        return dict(self._backend.show_tool(tool_id) or {})

    def discover_tool_candidates(self, analysis_type: str) -> list[dict[str, Any]]:
        if not self.is_configured():
            return []
        candidates: list[dict[str, Any]] = []
        for summary in self.list_tools():
            tool_id = str(summary.get("id") or summary.get("tool_id") or "").strip()
            if not tool_id or not _tool_summary_matches_analysis(summary, analysis_type):
                continue
            try:
                details = self.show_tool(tool_id)
            except Exception:
                details = {}
            merged = {**dict(summary), **dict(details or {})}
            if not _tool_summary_matches_analysis(merged, analysis_type):
                continue
            merged["id"] = tool_id
            merged["analysis_type"] = analysis_type
            candidates.append(merged)
        candidates.sort(key=lambda item: _tool_candidate_score(item, analysis_type), reverse=True)
        return candidates

    def workflow_catalog_probe(self) -> dict[str, Any]:
        if not self.is_configured():
            return {"ok": False, "detail": "Galaxy is not configured.", "workflow_count": 0, "server_name": self.server_name}
        if not self.settings.dynamic_workflow_discovery:
            return {"ok": False, "detail": "Dynamic workflow discovery is disabled.", "workflow_count": 0, "server_name": self.server_name}
        try:
            workflows = list(self._backend.list_workflows() or [])
        except Exception as exc:
            return {"ok": False, "detail": f"Workflow catalog probe failed: {exc}", "workflow_count": 0, "server_name": self.server_name}
        workflow_count = len(_dedupe_workflow_summaries(workflows))
        return {
            "ok": True,
            "detail": f"Workflow discovery is available with {workflow_count} account-visible workflows; published workflow search is deferred until execution.",
            "workflow_count": workflow_count,
            "account_workflow_count": len(workflows),
            "published_workflow_count": 0,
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
        if is_placeholder_workflow_id(workflow_id, [analysis_type]):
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

    def workflow_exists(self, workflow_id: str) -> bool:
        if not self.is_configured():
            return False
        return bool(self._backend.workflow_exists(workflow_id))

    def show_workflow(self, workflow_id: str) -> dict[str, Any]:
        if not self.is_configured():
            return {}
        return dict(self._backend.show_workflow(workflow_id) or {})

    def discover_workflow_candidates(self, analysis_type: str) -> list[dict[str, Any]]:
        if not self.is_configured():
            return []
        if not self.settings.dynamic_workflow_discovery:
            return []
        mapping = dict(self.settings.workflow_mappings.get(analysis_type, {}) or {})
        account_summaries = [dict(item, _godsgate_source="account") for item in list(self._backend.list_workflows() or [])]
        raw_published = self._discover_published_workflow_summaries(mapping, analysis_type)
        published_summaries = [dict(item, _godsgate_source="published") for item in raw_published]
        workflow_summaries = _prefilter_workflow_summaries(
            _dedupe_workflow_summaries([*account_summaries, *published_summaries]),
            mapping,
            analysis_type,
        )
        candidates: list[dict[str, Any]] = []
        for summary in workflow_summaries:
            workflow_id = str(summary.get("id", "")).strip()
            if not workflow_id:
                continue
            try:
                details = dict(self._backend.show_workflow(workflow_id) or {})
            except Exception:
                details = {}
            steps = details.get("steps", {}) if isinstance(details, dict) else {}
            step_values = [
                {**dict(step), "_step_key": str(step_id)}
                for step_id, step in steps.items()
                if isinstance(step, dict)
            ] if isinstance(steps, dict) else list(steps or [])
            input_steps = _workflow_input_steps(details, step_values)
            source = str(summary.get("_godsgate_source") or "account")
            candidate = {
                "id": workflow_id,
                "name": str(details.get("name") or summary.get("name") or "").strip(),
                "owner": str(details.get("owner") or summary.get("owner") or "").strip(),
                "published": bool(details.get("published", summary.get("published", False))),
                "importable": bool(details.get("importable", summary.get("importable", False))),
                "annotation": str(details.get("annotation") or summary.get("annotation") or "").strip(),
                "step_count": len(step_values),
                "input_labels": [str(item.get("label", "")).strip() for item in input_steps if str(item.get("label", "")).strip()],
                "input_steps": input_steps,
                "configured_fallback_workflow_id": str(mapping.get("workflow_id", "")).strip(),
                "analysis_type": analysis_type,
                "source": source,
                "requires_import": source != "account",
                "missing_tools": list(details.get("missing_tools", summary.get("missing_tools", [])) or []),
            }
            candidates.append(candidate)
        return candidates

    def _discover_published_workflow_summaries(self, mapping: dict[str, Any], analysis_type: str) -> list[dict[str, Any]]:
        summaries: list[dict[str, Any]] = []
        for search_term in _published_workflow_search_terms(mapping, analysis_type):
            try:
                summaries.extend(list(self._backend.list_published_workflows(search=search_term, limit=10) or []))
            except Exception:
                continue
        return _dedupe_workflow_summaries(summaries)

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

    def submit_tool_run(
        self,
        *,
        tool_id: str,
        input_paths: dict[str, str | Path],
        input_bindings: dict[str, str],
        parameter_bindings: dict[str, Any] | None = None,
        output_dir: str | Path,
        history_name: str | None = None,
    ) -> GalaxyJobHandle:
        if not self.is_configured():
            raise GalaxyIntegrationError("Galaxy is not configured.")
        if not self._backend.tool_exists(tool_id):
            raise GalaxyIntegrationError(f"Galaxy server '{self.server_name}' does not expose tool '{tool_id}'.")
        history_id = self._ensure_history(history_name)
        tool_inputs: dict[str, Any] = dict(parameter_bindings or {})
        uploaded_inputs: dict[str, dict[str, str]] = {}
        for local_role, file_path in input_paths.items():
            remote_role = str(input_bindings.get(local_role, local_role)).strip()
            if not remote_role:
                raise GalaxyIntegrationError(f"Galaxy tool input binding is missing for role '{local_role}'.")
            dataset_payload = self._backend.upload_file(history_id, Path(file_path))
            dataset_id = _extract_uploaded_dataset_id(dataset_payload)
            if not dataset_id:
                raise GalaxyIntegrationError(f"Galaxy upload for role '{local_role}' did not return a dataset id.")
            uploaded = {"src": "hda", "id": dataset_id}
            uploaded_inputs[local_role] = uploaded
            tool_inputs[remote_role] = uploaded
        response = self._backend.run_tool(history_id, tool_id, tool_inputs)
        outputs = list((response or {}).get("outputs", []) or [])
        jobs = list((response or {}).get("jobs", []) or [])
        job_id = str(jobs[0].get("id") if jobs else "")
        artifact_dir = Path(output_dir)
        artifact_dir.mkdir(parents=True, exist_ok=True)
        return GalaxyJobHandle(
            history_id=history_id,
            job_id=job_id,
            tool_id=tool_id,
            state=str((jobs[0] if jobs else {}).get("state", "new")),
            host=self.settings.url,
            server_name=self.server_name,
            output_path=str(artifact_dir / f"tool_{_safe_filename(tool_id)}_{job_id or 'pending'}.json"),
            metadata={
                "execution_kind": "tool",
                "tool_id": tool_id,
                "input_bindings": dict(input_bindings),
                "parameter_bindings": dict(parameter_bindings or {}),
                "uploaded_inputs": uploaded_inputs,
                "request": {"history_id": history_id, "tool_id": tool_id, "inputs": tool_inputs},
                "response": response,
                "outputs": outputs,
            },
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

    def wait_for_completion(self, handle: GalaxyJobHandle, timeout_seconds: int | None = None) -> GalaxyJobHandle:
        timeout = int(timeout_seconds if timeout_seconds is not None else self.settings.workflow_timeout_seconds)
        interval = max(int(self.settings.poll_interval_seconds), 0)
        deadline = time.monotonic() + max(timeout, 0)
        terminal_ok = {"ok"}
        terminal_error = {"error", "failed", "cancelled", "canceled", "deleted", "discarded"}
        while True:
            handle = self.poll_job(handle)
            state = str(handle.state or "").lower()
            if state in terminal_ok:
                return handle
            if state in terminal_error:
                raise GalaxyIntegrationError(f"Galaxy workflow did not complete successfully; terminal state was '{handle.state}'.")
            if time.monotonic() >= deadline:
                raise GalaxyIntegrationError(f"Galaxy workflow timed out after {timeout} seconds; last state was '{handle.state}'.")
            if interval:
                time.sleep(interval)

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
        mapping = dict(self.settings.workflow_mappings.get(analysis_type, {}) or {})
        selected_workflow_id = str(resolution.get("selected_workflow_id", "")).strip()
        input_role_mapping = dict(resolution.get("input_role_mapping", {}) or {})
        inputs_by = str(resolution.get("inputs_by") or mapping.get("inputs_by") or "").strip() or None
        workflow_import: dict[str, Any] | None = None
        if selected_workflow_id and resolution.get("selection_mode") != "fallback_configured_mapping":
            workflow_id, workflow_import = self._resolve_selected_workflow(selected_workflow_id, resolution)
        else:
            compatibility = self.check_workflow_compatibility(analysis_type)
            if not compatibility.get("ok"):
                raise GalaxyIntegrationError(str(compatibility.get("reason")))
            mapping = dict(compatibility.get("mapping", {}) or {})
            workflow_id = str(compatibility.get("workflow_id", ""))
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
        response = self._backend.invoke_workflow(workflow_id, history_id, uploaded_inputs, parameters or {}, inputs_by=inputs_by)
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
                "workflow_import": workflow_import,
                "inputs_by": inputs_by,
                "uploaded_inputs": uploaded_inputs,
                "response": response,
            },
        )
        return handle

    def _resolve_selected_workflow(self, workflow_id: str, resolution: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
        if self._backend.workflow_exists(workflow_id):
            return workflow_id, None
        selected_candidate = dict(resolution.get("selected_candidate", {}) or {})
        if not bool(selected_candidate.get("requires_import")) and not bool(selected_candidate.get("importable")):
            raise GalaxyIntegrationError(f"Galaxy server '{self.server_name}' does not expose workflow '{workflow_id}'.")
        if not bool(selected_candidate.get("importable", selected_candidate.get("published", False))):
            raise GalaxyIntegrationError(f"Galaxy workflow '{workflow_id}' is not importable on server '{self.server_name}'.")
        imported = dict(self._backend.import_workflow(workflow_id) or {})
        imported_id = str(imported.get("id", "")).strip()
        if not imported_id:
            raise GalaxyIntegrationError(f"Galaxy import for workflow '{workflow_id}' did not return a workflow id.")
        if not self._backend.workflow_exists(imported_id):
            raise GalaxyIntegrationError(f"Imported Galaxy workflow '{imported_id}' is not visible on server '{self.server_name}'.")
        return imported_id, {"source_workflow_id": workflow_id, "imported_workflow_id": imported_id, "response": imported}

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

    def collect_tool_outputs(
        self,
        handle: GalaxyJobHandle,
        *,
        destination_dir: str | Path,
        output_expectations: dict[str, Any] | None = None,
    ) -> dict[str, str]:
        datasets = self._backend.list_history_datasets(handle.history_id)
        expectations = dict(output_expectations or {})
        role_map = _match_tool_output_keys(
            datasets,
            expectations,
            dict((handle.metadata or {}).get("job_status", {}) or {}),
        )
        display_name_matches = _match_output_roles(datasets, expectations)
        for role, dataset in display_name_matches.items():
            role_map.setdefault(role, dataset)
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

    def version(self, timeout: float = 60.0) -> dict[str, Any]:
        # BioBlend manages its own transport; the timeout parameter is accepted for a common backend API.
        return dict(self.instance.config.get_version())

    def whoami(self) -> dict[str, Any]:
        try:
            return dict(self.instance.users.get_current_user() or {})
        except Exception as exc:
            raise GalaxyIntegrationError(f"Galaxy whoami failed: {exc}", status_code=_http_status_from_exception(exc)) from exc

    def list_histories(self) -> list[dict[str, Any]]:
        return list(self.instance.histories.get_histories())

    def list_tools(self) -> list[dict[str, Any]]:
        return list(self.instance.tools.get_tools() or [])

    def show_tool(self, tool_id: str) -> dict[str, Any]:
        try:
            return dict(self.instance.tools.show_tool(tool_id, io_details=True, link_details=False))
        except TypeError:
            return dict(self.instance.tools.show_tool(tool_id))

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
        return dict(self.instance.jobs.show_job(job_id, full_details=True))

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

    def list_published_workflows(self, *, search: str | None = None, limit: int = 25) -> list[dict[str, Any]]:
        try:
            return list(self.instance.workflows.get_workflows(show_published=True, search=search, limit=limit) or [])
        except TypeError:
            try:
                return list(self.instance.workflows.get_workflows(published=True) or [])[:limit]
            except TypeError:
                pass
        try:
            params = {"show_published": "true", "limit": str(limit)}
            if search:
                params["search"] = search
            response = self.instance.make_get_request(f"{self.instance.base_url}/workflows", params=params)
            payload = response.json()
        except TypeError:
            return []
        except Exception:
            return []
        return list(payload if isinstance(payload, list) else [])

    def show_workflow(self, workflow_id: str) -> dict[str, Any]:
        return dict(self.instance.workflows.show_workflow(workflow_id))

    def import_workflow(self, workflow_id: str) -> dict[str, Any]:
        try:
            return dict(self.instance.workflows.import_shared_workflow(workflow_id))
        except AttributeError:
            response = self.instance.make_post_request(
                f"{self.instance.base_url}/workflows/import",
                payload={"workflow_id": workflow_id},
            )
            payload = response.json()
            return dict(payload if isinstance(payload, dict) else {})

    def upload_file(self, history_id: str, file_path: Path) -> dict[str, Any]:
        return dict(self.instance.tools.upload_file(str(file_path), history_id))

    def invoke_workflow(self, workflow_id: str, history_id: str, inputs: dict[str, Any], parameters: dict[str, Any], *, inputs_by: str | None = None) -> dict[str, Any]:
        kwargs = {"inputs": inputs, "history_id": history_id, "params": parameters}
        if inputs_by:
            kwargs["inputs_by"] = inputs_by
        try:
            return dict(self.instance.workflows.invoke_workflow(workflow_id, **kwargs))
        except TypeError:
            kwargs.pop("inputs_by", None)
            return dict(self.instance.workflows.invoke_workflow(workflow_id, **kwargs))

    def show_invocation(self, invocation_id: str) -> dict[str, Any]:
        return dict(self.instance.invocations.show_invocation(invocation_id))

    def list_history_datasets(self, history_id: str) -> list[dict[str, Any]]:
        return list(self.instance.histories.show_history(history_id, contents=True, deleted=False, visible=True) or [])

    def download_dataset(self, history_id: str, dataset_id: str, destination: Path) -> None:
        try:
            self.instance.datasets.download_dataset(
                dataset_id,
                file_path=str(destination),
                use_default_filename=False,
                wait_for_completion=False,
            )
        except TypeError:
            self.instance.datasets.download_dataset(
                dataset_id,
                file_path=str(destination),
                use_default_filename=False,
            )


class _HttpGalaxyBackend:
    def __init__(self, settings: GalaxyServerSettings) -> None:
        self.settings = settings

    def version(self, timeout: float = 60.0) -> dict[str, Any]:
        return dict(self._request_json("/api/version", timeout=timeout))

    def whoami(self, *, timeout: float = 60.0) -> dict[str, Any]:
        return dict(self._request_json("/api/whoami", timeout=timeout) or {})

    def list_histories(self) -> list[dict[str, Any]]:
        payload = self._request_json("/api/histories")
        return list(payload if isinstance(payload, list) else [])

    def list_tools(self) -> list[dict[str, Any]]:
        payload = self._request_json("/api/tools?in_panel=false")
        return list(payload if isinstance(payload, list) else [])

    def show_tool(self, tool_id: str) -> dict[str, Any]:
        encoded = urllib.parse.quote(tool_id, safe="")
        return dict(
            self._request_json(
                f"/api/tools/{encoded}?io_details=true&link_details=false"
            )
        )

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

    def list_published_workflows(self, *, search: str | None = None, limit: int = 25) -> list[dict[str, Any]]:
        query = {"show_published": "true", "limit": str(max(limit, 1))}
        if search:
            query["search"] = search
        payload = self._request_json(f"/api/workflows?{urllib.parse.urlencode(query)}")
        return list(payload if isinstance(payload, list) else [])

    def show_workflow(self, workflow_id: str) -> dict[str, Any]:
        return dict(self._request_json(f"/api/workflows/{urllib.parse.quote(workflow_id, safe='')}"))

    def import_workflow(self, workflow_id: str) -> dict[str, Any]:
        return dict(
            self._request_json(
                "/api/workflows/import",
                method="POST",
                payload={"workflow_id": workflow_id},
            )
        )

    def upload_file(self, history_id: str, file_path: Path) -> dict[str, Any]:
        raise GalaxyIntegrationError("Galaxy workflow file uploads require the BioBlend backend.")

    def invoke_workflow(self, workflow_id: str, history_id: str, inputs: dict[str, Any], parameters: dict[str, Any], *, inputs_by: str | None = None) -> dict[str, Any]:
        payload = {"history": f"hist_id={history_id}", "inputs": inputs, "parameters": parameters}
        if inputs_by:
            payload["inputs_by"] = inputs_by
        return dict(self._request_json(f"/api/workflows/{urllib.parse.quote(workflow_id, safe='')}/invocations", method="POST", payload=payload))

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

    def _request_json(self, path: str, *, method: str = "GET", payload: dict[str, Any] | None = None, timeout: float = 60.0) -> Any:
        data = None
        headers = self._headers()
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(self._build_url(path), data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            raise GalaxyIntegrationError(f"Galaxy request failed ({exc.code}): {detail or exc.reason}", status_code=exc.code) from exc
        except urllib.error.URLError as exc:
            raise GalaxyIntegrationError(f"Galaxy request failed: {exc.reason}") from exc
        if not raw:
            return {}
        return json.loads(raw)


GALAXY_TERMINAL_OK = {"ok"}


def _http_status_from_exception(exc: Exception) -> int | None:
    code = getattr(exc, "status_code", None)
    if isinstance(code, int):
        return code
    match = re.search(r"\b(40\d|41\d|5\d\d)\b", str(exc))
    return int(match.group(1)) if match else None


def galaxy_work_executed(galaxy_jobs: list[dict] | None) -> bool:
    """Return true only for completed Galaxy work with downloaded outputs."""

    for raw_job in list(galaxy_jobs or []):
        job = dict(raw_job or {})
        metadata = dict(job.get("metadata", {}) or {})
        state = str(job.get("state") or metadata.get("state") or "").strip().lower()
        downloaded = job.get("downloaded_outputs", metadata.get("downloaded_outputs"))
        if state in GALAXY_TERMINAL_OK and bool(downloaded):
            return True
    return False


def classify_galaxy_execution_status(probe: dict | None, galaxy_jobs: list[dict] | None) -> dict[str, object]:
    payload = dict(probe or {})
    work_executed = galaxy_work_executed(galaxy_jobs)
    has_probe_keys = any(key in payload for key in ("service_reachable", "reachable", "authenticated"))
    service_reachable = bool(payload.get("service_reachable", payload.get("reachable")))
    authenticated = bool(payload.get("authenticated"))
    blocker = payload.get("blocker")
    detail = str(payload.get("detail") or "")
    status_code = payload.get("status_code")

    if not has_probe_keys:
        if work_executed:
            service_reachable = True
            authenticated = True
            status = "completed"
            blocker = None
        else:
            status = "blocked"
            blocker = blocker or "galaxy_status_unknown"
    elif not service_reachable:
        status = "blocked"
        blocker = blocker or "service_unreachable"
    elif blocker and not work_executed:
        status = "blocked"
    elif not authenticated:
        status = "blocked"
        if blocker is None:
            blocker = "auth_required_403" if status_code == 403 else "auth_required_401"
    elif work_executed:
        status = "completed"
        blocker = None
    else:
        status = "ready"
        blocker = None

    status_obj = {
        "service_reachable": service_reachable,
        "authenticated": authenticated,
        "work_executed": work_executed,
        "status": status,
        "blocker": blocker,
        "detail": detail,
        "status_code": status_code,
    }
    status_obj["message"] = galaxy_status_message(status_obj)
    return status_obj


def galaxy_status_message(status_obj: dict) -> str:
    status = str(status_obj.get("status") or "unknown")
    blocker = str(status_obj.get("blocker") or "")
    detail = str(status_obj.get("detail") or "")
    if blocker == "auth_required_401":
        return "Galaxy service was reachable, but no Galaxy work was performed because authentication failed with HTTP 401."
    if blocker == "auth_required_403":
        return "Galaxy service was reachable, but no Galaxy work was performed because authentication failed with HTTP 403."
    if blocker == "api_key_missing":
        return "Galaxy service was reachable, but no Galaxy work was performed because no API key is configured."
    if blocker == "account_activation_required_403":
        return "Galaxy service was reachable and the API key identified an account, but no Galaxy work can run because the account must be activated."
    if blocker == "service_unreachable":
        return f"Galaxy service was not reachable: {detail}".rstrip(": ")
    if blocker == "galaxy_disabled":
        return "Galaxy integration is disabled."
    if blocker == "galaxy_status_unknown":
        return "Galaxy status could not be determined from recorded artifacts; treating it as not executed."
    if status == "ready":
        return "Galaxy is reachable and authenticated, but no Galaxy work has been executed yet."
    if status == "completed":
        return "Galaxy executed at least one job to completion and produced downloaded outputs."
    return f"Galaxy status: {status}."


def _runtime_server(runtime_options: dict[str, object] | None) -> str | None:
    value = (runtime_options or {}).get("galaxy_server")
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _tool_summary_matches_analysis(item: dict[str, Any], analysis_type: str) -> bool:
    haystack = " ".join(
        str(item.get(key, "")).lower()
        for key in ("id", "tool_id", "name", "section", "panel_section_name", "description", "help")
    )
    if analysis_type == "bulk_rnaseq_count_matrix":
        return any(term in haystack for term in ("deseq2", "edger", "limma", "voom", "featurecounts", "fastqc", "multiqc"))
    return False


def _tool_candidate_score(item: dict[str, Any], analysis_type: str) -> float:
    haystack = " ".join(
        str(item.get(key, "")).lower()
        for key in ("id", "tool_id", "name", "section", "panel_section_name", "description", "help")
    )
    if analysis_type != "bulk_rnaseq_count_matrix":
        return 0.0
    score = 0.0
    if "deseq2" in haystack:
        score += 1.0
    if "count matrix" in haystack or "count_matrix" in haystack:
        score += 0.3
    if "rna" in haystack:
        score += 0.2
    if "proteomics" in haystack or "protein expression" in haystack:
        score -= 1.0
    return score


def _safe_filename(value: str) -> str:
    return "".join(char if char.isalnum() or char in {"-", "_"} else "_" for char in value)[-80:] or "tool"


def _dedupe_workflow_summaries(summaries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    deduped: dict[str, dict[str, Any]] = {}
    for raw in summaries:
        item = dict(raw or {})
        workflow_id = str(item.get("id", "")).strip()
        if not workflow_id:
            continue
        existing = deduped.get(workflow_id, {})
        if existing.get("_godsgate_source") == "account":
            continue
        deduped[workflow_id] = {**existing, **item}
    return list(deduped.values())


def _prefilter_workflow_summaries(
    summaries: list[dict[str, Any]],
    mapping: dict[str, Any],
    analysis_type: str,
    *,
    published_limit: int = 25,
) -> list[dict[str, Any]]:
    account = [item for item in summaries if item.get("_godsgate_source") == "account"]
    published = [item for item in summaries if item.get("_godsgate_source") != "account"]
    terms = _workflow_summary_terms(mapping, analysis_type)
    scored: list[tuple[float, dict[str, Any]]] = []
    for item in published:
        haystack = " ".join(
            str(item.get(key, "")).lower()
            for key in ("name", "annotation", "owner", "tags")
        )
        score = sum(1.0 for term in terms if term and term in haystack)
        if score > 0:
            scored.append((score, item))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [*account, *[item for _, item in scored[:published_limit]]]


def _workflow_summary_terms(mapping: dict[str, Any], analysis_type: str) -> list[str]:
    raw_terms: list[str] = []
    raw_terms.extend(str(analysis_type).replace("_", " ").split())
    for value in list(mapping.get("selection_keywords", []) or []) + list(mapping.get("preferred_workflow_names", []) or []):
        text = str(value).strip().lower()
        if text:
            raw_terms.append(text)
            raw_terms.extend(text.replace("-", " ").split())
    return sorted({term for term in raw_terms if len(term) > 2})


def _published_workflow_search_terms(mapping: dict[str, Any], analysis_type: str) -> list[str]:
    preferred = [str(item).strip().lower() for item in list(mapping.get("preferred_workflow_names", []) or []) if str(item).strip()]
    keywords = [str(item).strip().lower() for item in list(mapping.get("selection_keywords", []) or []) if str(item).strip()]
    fallback = str(analysis_type).replace("_", " ").strip().lower()
    terms = [*preferred, *keywords[:4], fallback]
    return [term for index, term in enumerate(terms) if term and term not in terms[:index]]


def _workflow_input_steps(details: dict[str, Any], step_values: list[Any]) -> list[dict[str, str]]:
    inputs = details.get("inputs", {}) if isinstance(details, dict) else {}
    input_steps: list[dict[str, str]] = []
    if isinstance(inputs, dict):
        for step_id, payload in inputs.items():
            item = dict(payload or {}) if isinstance(payload, dict) else {}
            label = str(item.get("label") or item.get("name") or step_id).strip()
            input_steps.append({"id": str(step_id), "label": label})
    for step in step_values:
        if not isinstance(step, dict) or str(step.get("type", "")).lower() != "data_input":
            continue
        step_id = str(step.get("id") or step.get("_step_key") or step.get("order_index") or "").strip()
        label = str(step.get("label") or step.get("name") or step_id).strip()
        if not step_id or any(item["id"] == step_id for item in input_steps):
            continue
        input_steps.append({"id": step_id, "label": label})
    return input_steps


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


def _match_tool_output_keys(
    datasets: list[dict[str, Any]],
    output_roles: dict[str, Any],
    job_status: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    outputs = dict(job_status.get("outputs", {}) or {})
    datasets_by_id = {
        str(dict(item or {}).get("id") or ""): dict(item or {})
        for item in datasets
    }
    matched: dict[str, dict[str, Any]] = {}
    for role, output_key in output_roles.items():
        reference = outputs.get(str(output_key))
        if not isinstance(reference, dict):
            continue
        dataset = datasets_by_id.get(str(reference.get("id") or ""))
        if dataset is not None:
            matched[str(role)] = dataset
    return matched
