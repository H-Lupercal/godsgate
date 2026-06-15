from __future__ import annotations

import argparse
import hmac
import ipaddress
import json
import subprocess
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse, urlsplit

from bioagent.config import HermesSettings, Settings
from bioagent.research.intent_contract import ALLOWED_NOVELTY_STATUSES, ALLOWED_PAPER_TYPES


TASK_SCHEMAS: dict[str, str] = {
    "function_inference": (
        '{"hypothesis": string, "confidence": number, "rationale": string[], '
        '"supporting_terms": string[], "recommended_next_steps": string[]}'
    ),
    "workflow_selection": (
        '{"selected_workflow_id": string, "confidence": number, "rationale": string[], '
        '"rejected_candidates": string[]}'
    ),
    "workflow_input_mapping": (
        '{"selected_workflow_id": string, "input_role_mapping": object, '
        '"confidence": number, "rationale": string[]}'
    ),
    "workflow_output_interpretation": (
        '{"output_role_mapping": object, "confidence": number, "rationale": string[]}'
    ),
    "manuscript_intent_classification": (
        '{"paper_type": one of ALLOWED_PAPER_TYPES, '
        '"novelty_status": one of ALLOWED_NOVELTY_STATUSES, '
        '"novelty_required": boolean, "should_execute_pipeline": boolean, '
        '"classification_queries": string[], "rationale": string}'
    ),
}


class HermesBridgeError(RuntimeError):
    pass


def _make_handler(settings: HermesSettings) -> type[BaseHTTPRequestHandler]:
    inference_path = "/" + settings.inference_path.lstrip("/")

    class Handler(BaseHTTPRequestHandler):
        server_version = "GodsgateHermesBridge/0.1"

        def do_GET(self) -> None:
            if urlparse(self.path).path == "/health":
                self._write_json({"status": "ok", "provider": "hermes"}, HTTPStatus.OK)
                return
            self._write_json({"error": "not found"}, HTTPStatus.NOT_FOUND)

        def do_POST(self) -> None:
            if urlparse(self.path).path != inference_path:
                self._write_json({"error": "not found"}, HTTPStatus.NOT_FOUND)
                return
            if not _request_authorized(self.headers.get("Authorization", ""), settings.auth_token):
                self._write_json({"error": "missing or invalid authorization token"}, HTTPStatus.UNAUTHORIZED)
                return
            try:
                payload = self._read_json_body()
                result = _handle_task(settings, payload)
            except ValueError as exc:
                self._write_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            except HermesBridgeError as exc:
                self._write_json({"error": str(exc)}, HTTPStatus.BAD_GATEWAY)
                return
            self._write_json(result, HTTPStatus.OK)

        def _read_json_body(self) -> dict[str, Any]:
            try:
                length = int(self.headers.get("Content-Length", "0") or 0)
            except ValueError as exc:
                raise ValueError("invalid Content-Length") from exc
            raw = self.rfile.read(length)
            try:
                payload = json.loads(raw.decode("utf-8") if raw else "{}")
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError("request body must be valid JSON") from exc
            if not isinstance(payload, dict):
                raise ValueError("request body must be a JSON object")
            return payload

        def _write_json(self, payload: dict[str, Any], status: HTTPStatus) -> None:
            body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            return

    return Handler


def serve_hermes_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Serve Godsgate's Hermes inference bridge.")
    parser.add_argument("--host", default=None, help="Override host from [hermes].base_url.")
    parser.add_argument("--port", type=int, default=None, help="Override port from [hermes].base_url.")
    parser.add_argument("--config", default="configs/system.toml")
    args = parser.parse_args(argv)

    settings = Settings.load(args.config).hermes
    configured_host, configured_port = _host_port_from_base_url(settings.base_url)
    host = args.host or configured_host
    port = args.port if args.port is not None else configured_port
    if not _is_loopback_host(host) and not settings.auth_token.strip():
        raise SystemExit("Refusing to expose Hermes bridge without GODSGATE_HERMES_BRIDGE_TOKEN or [hermes].auth_token.")
    server = ThreadingHTTPServer((host, port), _make_handler(settings))
    print(f"Serving Godsgate Hermes bridge on http://{host}:{port}")
    server.serve_forever()
    return 0


def _handle_task(settings: HermesSettings, payload: dict[str, Any]) -> dict[str, Any]:
    task = str(payload.get("task", "") or "").strip()
    if task not in TASK_SCHEMAS:
        raise ValueError(f"unknown Hermes bridge task: {task or '<missing>'}")
    prompt = _build_prompt(task, payload)
    return _run_hermes(settings, prompt)


def _build_prompt(task: str, payload: dict[str, Any]) -> str:
    system_prompt = str(payload.get("system_prompt", "") or "").strip()
    task_payload = {key: value for key, value in payload.items() if key != "system_prompt"}
    schema = _schema_for_task(task)
    parts = [
        system_prompt,
        f"Godsgate inference task: {task}",
        "Task payload JSON:",
        json.dumps(task_payload, sort_keys=True, separators=(",", ":")),
        "Respond with ONLY a strict JSON object. Do not include markdown, prose, comments, or code fences.",
        f"Required JSON shape: {schema}",
    ]
    return "\n\n".join(part for part in parts if part).strip()


def _schema_for_task(task: str) -> str:
    schema = TASK_SCHEMAS[task]
    if task != "manuscript_intent_classification":
        return schema
    return "\n".join(
        [
            schema,
            f"ALLOWED_PAPER_TYPES={sorted(ALLOWED_PAPER_TYPES)}",
            f"ALLOWED_NOVELTY_STATUSES={sorted(ALLOWED_NOVELTY_STATUSES)}",
            "Do not emit required_gates; Godsgate derives validation gates from paper_type.",
            "novelty_required defaults false.",
            "Preprint, paper, manuscript, or research-paper format requests are not novelty opt-ins.",
            "Use analysis_report, evidence_report, literature_review, or database_review unless the user explicitly asks for an original or novel claim.",
        ]
    )


def _run_hermes(settings: HermesSettings, prompt: str) -> dict[str, Any]:
    command = [
        settings.hermes_cli_bin,
        "chat",
        "-Q",
        "--max-turns",
        str(settings.max_turns),
        "--accept-hooks",
    ]
    if settings.model:
        command.extend(["-m", settings.model])
    command.extend(["-q", prompt])
    try:
        completed = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            timeout=settings.command_timeout_seconds,
        )
    except subprocess.TimeoutExpired as exc:
        raise HermesBridgeError("Hermes CLI timed out") from exc
    except OSError as exc:
        raise HermesBridgeError(f"Hermes CLI could not start: {exc}") from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        message = f"Hermes CLI exited with code {completed.returncode}"
        if detail:
            message = f"{message}: {detail}"
        raise HermesBridgeError(message)
    return _parse_hermes_stdout(completed.stdout)


def _request_authorized(header_value: str, auth_token: str) -> bool:
    token = auth_token.strip()
    if not token:
        return True
    prefix = "Bearer "
    if not header_value.startswith(prefix):
        return False
    supplied = header_value[len(prefix) :].strip()
    return hmac.compare_digest(supplied, token)


def _is_loopback_host(host: str) -> bool:
    normalized = host.strip().lower()
    if normalized in {"localhost", ""}:
        return True
    try:
        return ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


def _parse_hermes_stdout(stdout: str) -> dict[str, Any]:
    lines = [line for line in stdout.splitlines() if not line.strip().startswith("session_id:")]
    text = "\n".join(lines).strip()
    if text.startswith("```"):
        text = _strip_markdown_fence(text)
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end < start:
        raise HermesBridgeError("Hermes output did not contain a JSON object")
    try:
        parsed = json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise HermesBridgeError("Hermes output was not valid JSON") from exc
    if not isinstance(parsed, dict):
        raise HermesBridgeError("Hermes output JSON was not an object")
    return parsed


def _strip_markdown_fence(text: str) -> str:
    lines = text.splitlines()
    if not lines or not lines[0].strip().startswith("```"):
        return text
    if lines[-1].strip() == "```":
        lines = lines[1:-1]
    else:
        lines = lines[1:]
    return "\n".join(lines).strip()


def _host_port_from_base_url(base_url: str) -> tuple[str, int]:
    parsed = urlsplit(base_url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port
    if port is None:
        port = 443 if parsed.scheme == "https" else 80
    return host, port
