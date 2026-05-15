from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any
import json
import urllib.error
import urllib.parse
import urllib.request

from bioagent.config import GalaxySettings


class GalaxyIntegrationError(RuntimeError):
    pass


@dataclass
class GalaxyJobHandle:
    history_id: str
    job_id: str
    tool_id: str
    state: str
    host: str
    output_path: str | None = None
    invocation_id: str | None = None
    metadata: dict[str, Any] | None = None


class GalaxyClient:
    def __init__(self, settings: GalaxySettings) -> None:
        self.settings = settings

    def is_configured(self) -> bool:
        return bool(self.settings.enabled and self.settings.api_key.strip())

    def readiness_probe(self) -> dict[str, Any]:
        if not self.settings.enabled:
            return {"ok": False, "provider": "galaxy", "detail": "Galaxy integration is disabled."}
        if not self.settings.api_key.strip():
            return {"ok": False, "provider": "galaxy", "detail": "Galaxy API key is not configured."}
        try:
            payload = self._request_json("/api/version")
        except Exception as exc:
            return {"ok": False, "provider": "galaxy", "detail": f"Galaxy API probe failed: {exc}"}
        version = str((payload or {}).get("version_major") or (payload or {}).get("version", "unknown"))
        return {"ok": True, "provider": "galaxy", "detail": f"Galaxy API reachable at {self.settings.base_url} (version {version})."}

    def inspect_histories(self) -> list[dict[str, Any]]:
        if not self.is_configured():
            return []
        payload = self._request_json("/api/histories")
        return list(payload if isinstance(payload, list) else [])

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
        tool_id = self.settings.default_tools.get(job_type)
        if not tool_id:
            raise GalaxyIntegrationError(f"No Galaxy tool mapping is configured for job type '{job_type}'.")
        history_id = self._ensure_history(history_name)
        payload = {
            "history_id": history_id,
            "tool_id": tool_id,
            "inputs": inputs,
        }
        response = self._request_json("/api/tools", method="POST", payload=payload)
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
            host=self.settings.base_url,
            output_path=output_path,
            metadata={"outputs": outputs, "request": payload, "response": response},
        )

    def poll_job(self, handle: GalaxyJobHandle) -> GalaxyJobHandle:
        if not handle.job_id:
            return handle
        payload = self._request_json(f"/api/jobs/{handle.job_id}")
        handle.state = str((payload or {}).get("state", handle.state))
        handle.metadata = {**(handle.metadata or {}), "job_status": payload}
        return handle

    def download_artifact(self, handle: GalaxyJobHandle, dataset_id: str, destination: str | Path | None = None) -> str:
        target = Path(destination or handle.output_path or f"{dataset_id}.dat")
        target.parent.mkdir(parents=True, exist_ok=True)
        url = self._build_url(f"/api/histories/{handle.history_id}/contents/{dataset_id}/display")
        request = urllib.request.Request(url, headers=self._headers())
        with urllib.request.urlopen(request, timeout=60) as response:
            target.write_bytes(response.read())
        handle.output_path = str(target)
        return str(target)

    def _ensure_history(self, history_name: str | None = None) -> str:
        name = history_name or f"{self.settings.history_name_prefix}-run"
        payload = self._request_json("/api/histories", method="POST", payload={"name": name})
        history_id = str((payload or {}).get("id", ""))
        if not history_id:
            raise GalaxyIntegrationError("Galaxy did not return a history id.")
        return history_id

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.settings.api_key.strip():
            headers["x-api-key"] = self.settings.api_key.strip()
        return headers

    def _build_url(self, path: str) -> str:
        return f"{self.settings.base_url.rstrip('/')}/{path.lstrip('/')}"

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
