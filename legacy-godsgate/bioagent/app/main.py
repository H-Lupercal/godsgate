from __future__ import annotations

import argparse
import hmac
import ipaddress
import json
import mimetypes
import os
import secrets
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from bioagent.app.store import ResearchRunStore
from bioagent.controller import AutonomousBioPipeline
from bioagent.models import to_jsonable
from bioagent.provenance import build_api_launch_context
from bioagent.research.run_preview import build_run_preview
from bioagent.config import Settings
from bioagent.tools.registry import build_tool_registry
from bioagent.provider_setup import (
    DEFAULT_CREDENTIAL_FILE,
    DEFAULT_PROJECT_ROOT,
    ProviderSetupError,
    begin_provider_setup,
    complete_provider_credential,
    provider_setup_catalog,
)


FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"
DEFAULT_WORKFLOW = Path(__file__).resolve().parents[2] / "configs" / "hermes_research_paper_workflow.yaml"
DEFAULT_CONFIG = Path(__file__).resolve().parents[2] / "configs" / "system.toml"
DEFAULT_OUTPUTS = Path(__file__).resolve().parents[2] / "outputs"


def _runtime_options_from_payload(payload: dict[str, Any]) -> dict[str, object]:
    options: dict[str, object] = {
        "style_name": str(payload.get("style", "final_research_paper")),
        "style_reference": "configs/style_reference.md",
        "online_first": bool(payload.get("online_first", True)),
        "allow_code_generation": bool(payload.get("allow_code_generation", False)),
        "citation_style": str(payload.get("citation_style", "apa")),
        "target_length": str(payload.get("target_length", "standard")),
        "paper_format": str(payload.get("paper_format", "md,html")),
        "include_supplement": bool(payload.get("include_supplement", True)),
        "include_repo_export": bool(payload.get("include_repo_export", False)),
        "human_review_gates": bool(payload.get("human_review_gates", False)),
        "auto": bool(payload.get("auto", False)),
    }
    context = str(payload.get("context") or "").strip()
    organism_hint = str(payload.get("organism_hint") or "").strip()
    if context or organism_hint:
        options["context"] = context or organism_hint
    passthrough_keys = (
        "work_mode",
        "pipeline_mode",
        "research_mode",
        "primary_output",
        "galaxy_server",
        "analysis_subtype",
        "novelty_mode",
        "count_matrix_path",
        "sample_sheet_path",
        "taxonomy_table_path",
        "assembly_fasta_path",
        "image_input_path",
        "contrasts",
        "galaxy_inputs",
    )
    for key in passthrough_keys:
        value = payload.get(key)
        if value not in (None, ""):
            options[key] = value
    options["_input_origin"] = "web_api"
    return options


def _is_loopback_host(host: str) -> bool:
    normalized = host.strip().lower()
    if normalized in {"localhost", ""}:
        return True
    try:
        return ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


def _require_safe_bind(host: str, auth_token: str) -> None:
    if not _is_loopback_host(host) and not auth_token.strip():
        raise ValueError("Refusing to expose Godsgate API without GODSGATE_API_TOKEN.")


def _request_authorized(header_value: str, auth_token: str) -> bool:
    token = auth_token.strip()
    if not token:
        return True
    prefix = "Bearer "
    if not header_value.startswith(prefix):
        return False
    supplied = header_value[len(prefix) :].strip()
    return hmac.compare_digest(supplied, token)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Serve the Godsgate research-paper web API and frontend.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--workflow", default=str(DEFAULT_WORKFLOW))
    args = parser.parse_args(argv)
    auth_token = os.environ.get("GODSGATE_API_TOKEN", "").strip()
    _require_safe_bind(args.host, auth_token)
    server = ThreadingHTTPServer(
        (args.host, args.port),
        _make_handler(
            args.config,
            args.workflow,
            auth_token,
            setup_allowed=_is_loopback_host(args.host),
        ),
    )
    print(f"Serving Godsgate on http://{args.host}:{args.port}")
    server.serve_forever()
    return 0


def _make_handler(
    config_path: str,
    workflow_path: str,
    auth_token: str = "",
    *,
    setup_allowed: bool = True,
    credential_file: str | Path = DEFAULT_CREDENTIAL_FILE,
    project_root: str | Path = DEFAULT_PROJECT_ROOT,
    provider_setup_action: Any = begin_provider_setup,
) -> type[BaseHTTPRequestHandler]:
    setup_nonce = secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        server_version = "Godsgate/0.1"
        run_store = ResearchRunStore(DEFAULT_OUTPUTS)
        setup_token = setup_nonce

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path.startswith("/v1/") and not self._api_request_authorized(auth_token):
                return
            pieces = [piece for piece in parsed.path.split("/") if piece]
            if (
                len(pieces) == 5
                and pieces[:3] == ["v1", "setup", "providers"]
                and pieces[4] in {"credential", "begin"}
            ):
                if not self._setup_request_authorized(setup_allowed):
                    return
                self._provider_setup_action(
                    pieces[3],
                    pieces[4],
                    credential_file=credential_file,
                    project_root=project_root,
                    setup_action=provider_setup_action,
                )
                return
            if parsed.path == "/v1/research/preview":
                self._create_preview(config_path)
                return
            if parsed.path == "/v1/research/runs":
                self._create_research_run(config_path, workflow_path)
                return
            if parsed.path == "/v1/tools/route":
                self._route_tools(config_path)
                return
            if parsed.path.startswith("/v1/research/runs/") and parsed.path.endswith("/approve"):
                run_id = parsed.path.split("/")[4]
                self._review_action(run_id, "run_approved")
                return
            if parsed.path.startswith("/v1/research/runs/") and parsed.path.endswith("/revise"):
                run_id = parsed.path.split("/")[4]
                self._review_action(run_id, "run_revision_requested")
                return
            self._write_json({"error": "not found"}, HTTPStatus.NOT_FOUND)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path.startswith("/v1/") and not self._api_request_authorized(auth_token):
                return
            pieces = [piece for piece in parsed.path.split("/") if piece]
            if parsed.path in {"/", "/app"}:
                self._serve_static_file(FRONTEND_DIR / "index.html")
                return
            if parsed.path == "/v1/setup/providers":
                if not setup_allowed:
                    self._write_json(
                        {"error": "provider setup is available only on a loopback bind"},
                        HTTPStatus.FORBIDDEN,
                    )
                    return
                try:
                    payload = provider_setup_catalog(credential_file=credential_file)
                except Exception:
                    self._write_json(
                        {"error": "provider setup status could not be read safely"},
                        HTTPStatus.BAD_REQUEST,
                    )
                    return
                payload["setup_token"] = self.setup_token
                self._write_json(payload, HTTPStatus.OK)
                return
            if len(pieces) == 2 and pieces[0] == "frontend":
                self._serve_static_file(FRONTEND_DIR / pieces[1])
                return
            if parsed.path == "/v1/research/runs":
                self._write_json({"runs": self.run_store.list_runs()}, HTTPStatus.OK)
                return
            if len(pieces) == 4 and pieces[0] == "v1" and pieces[1] == "research" and pieces[2] == "runs":
                item = self.run_store.get_run(pieces[3])
                if item is None:
                    self._write_json({"error": "run not found"}, HTTPStatus.NOT_FOUND)
                    return
                self._write_json(item, HTTPStatus.OK)
                return
            if len(pieces) == 5 and pieces[0] == "v1" and pieces[1] == "research" and pieces[2] == "runs" and pieces[4] == "events":
                self._write_json({"events": self.run_store.get_events(pieces[3])}, HTTPStatus.OK)
                return
            if len(pieces) == 5 and pieces[0] == "v1" and pieces[1] == "research" and pieces[2] == "runs" and pieces[4] == "artifacts":
                artifacts = self.run_store.list_artifacts(pieces[3])
                if not artifacts:
                    self._write_json({"error": "run not found"}, HTTPStatus.NOT_FOUND)
                    return
                self._write_json({"artifacts": artifacts}, HTTPStatus.OK)
                return
            if len(pieces) == 5 and pieces[0] == "v1" and pieces[1] == "research" and pieces[2] == "runs" and pieces[4] == "download":
                try:
                    zip_path = Path(self.run_store.package_run(pieces[3]))
                except FileNotFoundError:
                    self._write_json({"error": "run not found"}, HTTPStatus.NOT_FOUND)
                    return
                self._serve_file(zip_path)
                return
            if len(pieces) == 5 and pieces[0] == "v1" and pieces[1] == "research" and pieces[2] == "runs" and pieces[4] in {
                "sources",
                "claims",
                "citations",
                "evidence-graph",
                "contradictions",
                "manuscript",
                "validate",
            }:
                self._serve_run_artifact(pieces[3], pieces[4])
                return
            if parsed.path == "/v1/tools":
                pipeline = AutonomousBioPipeline.from_config(config_path)
                self._write_json({"tools": build_tool_registry(pipeline).manifest()}, HTTPStatus.OK)
                return
            if parsed.path == "/v1/databases":
                pipeline = AutonomousBioPipeline.from_config(config_path)
                self._write_json({"databases": pipeline.database_service.describe_connectors()}, HTTPStatus.OK)
                return
            self._write_json({"error": "not found"}, HTTPStatus.NOT_FOUND)

        def log_message(self, format: str, *args: Any) -> None:
            print(f"{self.address_string()} - {format % args}")

        def _api_request_authorized(self, auth_token: str) -> bool:
            if _request_authorized(self.headers.get("Authorization", ""), auth_token):
                return True
            self._write_json({"error": "missing or invalid authorization token"}, HTTPStatus.UNAUTHORIZED)
            return False

        def _setup_request_authorized(self, allowed: bool) -> bool:
            if not allowed:
                self._write_json(
                    {"error": "provider setup is available only on a loopback bind"},
                    HTTPStatus.FORBIDDEN,
                )
                return False
            supplied = self.headers.get("X-Godsgate-Setup-Token", "")
            if supplied and hmac.compare_digest(supplied, self.setup_token):
                return True
            self._write_json(
                {"error": "missing or invalid provider setup token"},
                HTTPStatus.FORBIDDEN,
            )
            return False

        def _provider_setup_action(
            self,
            provider_id: str,
            action: str,
            *,
            credential_file: str | Path,
            project_root: str | Path,
            setup_action: Any,
        ) -> None:
            content_type = self.headers.get("content-type", "").lower()
            if not content_type.startswith("application/json"):
                self._write_json(
                    {"error": "provider setup requires application/json"},
                    HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                )
                return
            try:
                payload = self._read_json()
                if action == "credential":
                    result = complete_provider_credential(
                        provider_id,
                        payload.get("credential"),
                        approved=payload.get("approved") is True,
                        credential_file=credential_file,
                        project_root=project_root,
                    )
                else:
                    result = setup_action(
                        provider_id,
                        approved=payload.get("approved") is True,
                        credential_file=credential_file,
                        project_root=project_root,
                    )
            except (ProviderSetupError, ValueError) as exc:
                self._write_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            except Exception:
                self._write_json(
                    {"error": "provider setup failed; no credential value was returned"},
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                )
                return
            self._write_json(result, HTTPStatus.OK)

        def _create_research_run(self, config_path: str, workflow_path: str) -> None:
            try:
                payload = self._read_json()
                topic = str(payload.get("topic") or payload.get("input") or "").strip()
                if not topic:
                    raise ValueError("topic is required")
                runtime_options = _runtime_options_from_payload(payload)
                launch_context = build_api_launch_context(
                    endpoint="/v1/research/runs",
                    runtime_options=runtime_options,
                    config_path=config_path,
                    workflow_path=workflow_path,
                    agent="hermes",
                )
                pipeline = AutonomousBioPipeline.from_config(config_path)
                result = pipeline.run(
                    topic,
                    agent_name="hermes",
                    workflow_path=workflow_path,
                    runtime_options=runtime_options,
                    launch_context=launch_context,
                )
            except Exception as exc:
                self._write_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            run_id = result["state"].run_id
            self._write_json(
                {"run_id": run_id, "status": "completed", "run": self.run_store.get_run(run_id), "result": to_jsonable(result)},
                HTTPStatus.OK,
            )

        def _create_preview(self, config_path: str) -> None:
            try:
                payload = self._read_json()
                topic = str(payload.get("topic") or payload.get("input") or "").strip()
                if not topic:
                    raise ValueError("topic is required")
                runtime_options = _runtime_options_from_payload(payload)
                settings = Settings.load(config_path)
                preview = build_run_preview(topic, runtime_options, settings)
            except Exception as exc:
                self._write_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            self._write_json(to_jsonable(preview), HTTPStatus.OK)

        def _review_action(self, run_id: str, action: str) -> None:
            try:
                payload = self._read_json()
                item = self.run_store.append_review_event(run_id, action, payload)
            except FileNotFoundError:
                self._write_json({"error": "run not found"}, HTTPStatus.NOT_FOUND)
                return
            except Exception as exc:
                self._write_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            self._write_json({"run_id": run_id, "event": item}, HTTPStatus.OK)

        def _route_tools(self, config_path: str) -> None:
            try:
                payload = self._read_json()
                query = str(payload.get("query") or payload.get("topic") or "").strip()
                if not query:
                    raise ValueError("query is required")
                pipeline = AutonomousBioPipeline.from_config(config_path)
                task = pipeline.database_service.classify_task(query)
                route = pipeline.database_service.route_task(query)
            except Exception as exc:
                self._write_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            self._write_json({"task": to_jsonable(task), "route": to_jsonable(route)}, HTTPStatus.OK)

        def _serve_run_artifact(self, run_id: str, artifact_name: str) -> None:
            artifacts = self.run_store.list_artifacts(run_id)
            mapping = {
                "sources": "sources",
                "claims": "claims",
                "citations": "citations",
                "evidence-graph": "evidence_graph",
                "contradictions": "contradictions",
                "manuscript": "markdown",
                "validate": "validation_report",
            }
            path = artifacts.get(mapping[artifact_name])
            if not path:
                self._write_json({"error": "artifact not found"}, HTTPStatus.NOT_FOUND)
                return
            if artifact_name in {"manuscript", "validate"}:
                self._serve_file(Path(path))
                return
            try:
                payload = json.loads(Path(path).read_text(encoding="utf-8"))
            except Exception as exc:
                self._write_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            self._write_json({artifact_name.replace("-", "_"): payload}, HTTPStatus.OK)

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("content-length", "0"))
            body = self.rfile.read(length).decode("utf-8")
            return json.loads(body or "{}")

        def _write_json(self, payload: dict[str, Any], status: HTTPStatus) -> None:
            body = json.dumps(payload, indent=2).encode("utf-8")
            self.send_response(status.value)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _serve_static_file(self, path: Path) -> None:
            try:
                resolved = path.resolve()
                frontend_root = FRONTEND_DIR.resolve()
                if frontend_root not in resolved.parents and resolved != frontend_root:
                    raise ValueError("static path escapes frontend directory")
                if not resolved.is_file():
                    self._write_json({"error": "not found"}, HTTPStatus.NOT_FOUND)
                    return
                body = resolved.read_bytes()
                content_type = mimetypes.guess_type(str(resolved))[0] or "application/octet-stream"
                self.send_response(HTTPStatus.OK.value)
                self.send_header("content-type", content_type)
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except Exception as exc:
                self._write_json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)

        def _serve_file(self, path: Path) -> None:
            try:
                resolved = path.resolve()
                if not resolved.is_file():
                    self._write_json({"error": "not found"}, HTTPStatus.NOT_FOUND)
                    return
                body = resolved.read_bytes()
                content_type = mimetypes.guess_type(str(resolved))[0] or "application/octet-stream"
                self.send_response(HTTPStatus.OK.value)
                self.send_header("content-type", content_type)
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except Exception as exc:
                self._write_json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)

    return Handler


if __name__ == "__main__":
    raise SystemExit(main())
