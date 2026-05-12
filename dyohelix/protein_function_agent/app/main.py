from __future__ import annotations

import argparse
import json
import mimetypes
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from protein_function_agent.app.config import AgentConfig
from protein_function_agent.models.schemas import RunOptions
from protein_function_agent.services.reporting_service import ReportingService
from protein_function_agent.services.godsgate_runs import GodsgateRunStore
from protein_function_agent.services.run_service import BatchLifecycleService, ProteinFunctionAgent, RunLifecycleService
from protein_function_agent.storage.repositories import SQLiteRunRepository
from protein_function_agent.tools.registry import build_default_router


FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"
GODSGATE_OUTPUT_DIR = Path(__file__).resolve().parents[3] / "outputs"


def build_agent(config: AgentConfig | None = None) -> ProteinFunctionAgent:
    config = config or AgentConfig.from_env()
    return ProteinFunctionAgent(router=build_default_router(config=config))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Protein-function inference agent")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Run a synchronous analysis")
    run_parser.add_argument("--input", dest="input_text", help="Identifier, raw sequence, or FASTA text")
    run_parser.add_argument("--input-file", help="File containing an identifier or sequence")
    run_parser.add_argument("--organism-hint")
    run_parser.add_argument("--max-iterations", type=int, default=5)
    run_parser.add_argument("--confidence-threshold", type=float, default=0.8)
    run_parser.add_argument("--family-threshold", type=float, default=None)
    run_parser.add_argument("--mechanistic-threshold", type=float, default=None)
    run_parser.add_argument("--organism-role-threshold", type=float, default=None)
    run_parser.add_argument("--offline", action="store_true", help="Disable online evidence tools")
    run_parser.add_argument("--markdown", action="store_true", help="Render a human-readable report")

    serve_parser = subparsers.add_parser("serve", help="Start the HTTP API server")
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--port", type=int, default=8080)
    serve_parser.add_argument("--database", default=None)

    args = parser.parse_args(argv)
    config = AgentConfig.from_env()
    if args.command == "run":
        raw_input = _read_input(args.input_text, args.input_file)
        options = RunOptions(
            max_iterations=args.max_iterations,
            confidence_threshold=args.confidence_threshold,
            online=not args.offline,
            family_threshold=args.family_threshold,
            mechanistic_threshold=args.mechanistic_threshold,
            organism_role_threshold=args.organism_role_threshold,
        )
        report = build_agent(config).analyze(
            raw_input=raw_input,
            organism_hint=args.organism_hint,
            options=options,
        )
        if args.markdown:
            print(ReportingService().render_markdown(report))
        else:
            print(json.dumps(report.to_dict(), indent=2))
        return 0 if report.status != "failed" else 1
    if args.command == "serve":
        if args.database:
            config.database_path = args.database
        lifecycle = RunLifecycleService(
            agent=build_agent(config),
            repository=SQLiteRunRepository(config.database_path),
        )
        batch_lifecycle = BatchLifecycleService(
            agent=lifecycle.agent,
            repository=lifecycle.repository,
            max_concurrent_runs=config.max_concurrent_runs,
        )
        server = ThreadingHTTPServer((args.host, args.port), _make_handler(lifecycle, batch_lifecycle))
        print(f"Serving protein-function-agent on http://{args.host}:{args.port}")
        server.serve_forever()
    return 0


def _read_input(input_text: str | None, input_file: str | None) -> str:
    if input_text and input_file:
        raise SystemExit("Use either --input or --input-file, not both.")
    if input_file:
        with open(input_file, "r", encoding="utf-8") as handle:
            return handle.read()
    if input_text:
        return input_text
    raise SystemExit("Provide --input or --input-file.")


def _make_handler(
    lifecycle: RunLifecycleService,
    batch_lifecycle: BatchLifecycleService | None = None,
) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "ProteinFunctionAgent/0.1"
        godsgate_store = GodsgateRunStore(GODSGATE_OUTPUT_DIR)

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path.startswith("/research/runs/") and parsed.path.endswith("/approve"):
                run_id = parsed.path.split("/")[3]
                try:
                    payload = self._read_json()
                    item = self.godsgate_store.append_review_event(run_id, "run_approved", payload)
                except FileNotFoundError:
                    self._write_json({"error": "run not found"}, HTTPStatus.NOT_FOUND)
                    return
                except Exception as exc:
                    self._write_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                    return
                self._write_json({"run_id": run_id, "event": item}, HTTPStatus.OK)
                return
            if parsed.path.startswith("/research/runs/") and parsed.path.endswith("/revise"):
                run_id = parsed.path.split("/")[3]
                try:
                    payload = self._read_json()
                    item = self.godsgate_store.append_review_event(run_id, "run_revision_requested", payload)
                except FileNotFoundError:
                    self._write_json({"error": "run not found"}, HTTPStatus.NOT_FOUND)
                    return
                except Exception as exc:
                    self._write_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                    return
                self._write_json({"run_id": run_id, "event": item}, HTTPStatus.OK)
                return
            if parsed.path == "/batches":
                if batch_lifecycle is None:
                    self._write_json({"error": "batch lifecycle is not configured"}, HTTPStatus.INTERNAL_SERVER_ERROR)
                    return
                try:
                    payload = self._read_json()
                    options = RunOptions.from_mapping(payload.get("options"))
                    batch_id = batch_lifecycle.submit(
                        inputs=_batch_inputs_from_payload(payload),
                        shared_organism_hint=payload.get("organism_hint"),
                        options=options,
                    )
                except Exception as exc:
                    self._write_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                    return
                self._write_json({"batch_id": batch_id, "status": "queued"}, HTTPStatus.ACCEPTED)
                return
            if parsed.path != "/runs":
                self._write_json({"error": "not found"}, HTTPStatus.NOT_FOUND)
                return
            try:
                payload = self._read_json()
                raw_input = payload["input"]
                options = RunOptions.from_mapping(payload.get("options"))
                run_id = lifecycle.submit(
                    raw_input=raw_input,
                    organism_hint=payload.get("organism_hint"),
                    options=options,
                )
            except Exception as exc:
                self._write_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            self._write_json({"run_id": run_id, "status": "queued"}, HTTPStatus.ACCEPTED)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            pieces = [piece for piece in parsed.path.split("/") if piece]
            if parsed.path == "/research/runs":
                self._write_json({"runs": self.godsgate_store.list_runs()}, HTTPStatus.OK)
                return
            if len(pieces) == 3 and pieces[0] == "research" and pieces[1] == "runs":
                item = self.godsgate_store.get_run(pieces[2])
                if item is None:
                    self._write_json({"error": "run not found"}, HTTPStatus.NOT_FOUND)
                    return
                self._write_json(item, HTTPStatus.OK)
                return
            if len(pieces) == 4 and pieces[0] == "research" and pieces[1] == "runs" and pieces[3] == "events":
                self._write_json({"events": self.godsgate_store.get_events(pieces[2])}, HTTPStatus.OK)
                return
            if len(pieces) == 4 and pieces[0] == "research" and pieces[1] == "runs" and pieces[3] == "artifacts":
                artifacts = self.godsgate_store.list_artifacts(pieces[2])
                if not artifacts:
                    self._write_json({"error": "run not found"}, HTTPStatus.NOT_FOUND)
                    return
                self._write_json({"artifacts": artifacts}, HTTPStatus.OK)
                return
            if len(pieces) == 4 and pieces[0] == "research" and pieces[1] == "runs" and pieces[3] == "download":
                try:
                    zip_path = Path(self.godsgate_store.package_run(pieces[2]))
                except FileNotFoundError:
                    self._write_json({"error": "run not found"}, HTTPStatus.NOT_FOUND)
                    return
                self._serve_file(zip_path)
                return
            if parsed.path in {"/", "/app"}:
                self._serve_static_file(FRONTEND_DIR / "index.html")
                return
            if len(pieces) == 2 and pieces[0] == "frontend":
                self._serve_static_file(FRONTEND_DIR / pieces[1])
                return
            if len(pieces) == 1 and pieces[0] == "runs":
                self._write_json({"runs": lifecycle.list_runs()}, HTTPStatus.OK)
                return
            if len(pieces) == 2 and pieces[0] == "batches":
                item = batch_lifecycle.get(pieces[1]) if batch_lifecycle else None
                if item is None:
                    self._write_json({"error": "batch not found"}, HTTPStatus.NOT_FOUND)
                    return
                self._write_json(item, HTTPStatus.OK)
                return
            if len(pieces) == 3 and pieces[0] == "batches" and pieces[2] == "runs":
                item = batch_lifecycle.get_runs(pieces[1]) if batch_lifecycle else None
                if item is None:
                    self._write_json({"error": "batch not found"}, HTTPStatus.NOT_FOUND)
                    return
                self._write_json(item, HTTPStatus.OK)
                return
            if len(pieces) == 3 and pieces[0] == "batches" and pieces[2] == "report":
                item = batch_lifecycle.get(pieces[1]) if batch_lifecycle else None
                if item is None:
                    self._write_json({"error": "batch not found"}, HTTPStatus.NOT_FOUND)
                    return
                self._write_json(item, HTTPStatus.OK)
                return
            if len(pieces) == 2 and pieces[0] == "runs":
                item = lifecycle.get(pieces[1])
                if item is None:
                    self._write_json({"error": "run not found"}, HTTPStatus.NOT_FOUND)
                    return
                self._write_json(item, HTTPStatus.OK)
                return
            if len(pieces) == 3 and pieces[0] == "runs" and pieces[2] == "report":
                item = lifecycle.get(pieces[1])
                if item is None:
                    self._write_json({"error": "run not found"}, HTTPStatus.NOT_FOUND)
                    return
                if not item.get("report"):
                    self._write_json(
                        {"run_id": pieces[1], "status": item.get("status"), "report": None},
                        HTTPStatus.ACCEPTED,
                    )
                    return
                self._write_json(item["report"], HTTPStatus.OK)
                return
            self._write_json({"error": "not found"}, HTTPStatus.NOT_FOUND)

        def do_DELETE(self) -> None:
            parsed = urlparse(self.path)
            pieces = [piece for piece in parsed.path.split("/") if piece]
            if len(pieces) != 2 or pieces[0] != "runs":
                self._write_json({"error": "not found"}, HTTPStatus.NOT_FOUND)
                return
            deleted = lifecycle.delete(pieces[1])
            if not deleted:
                self._write_json({"error": "run not found"}, HTTPStatus.NOT_FOUND)
                return
            self._write_json({"run_id": pieces[1], "deleted": True}, HTTPStatus.OK)

        def log_message(self, format: str, *args: Any) -> None:
            print(f"{self.address_string()} - {format % args}")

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


def _batch_inputs_from_payload(payload: dict[str, Any]) -> list[dict[str, Any]]:
    raw_items = payload.get("inputs")
    if not isinstance(raw_items, list):
        raise ValueError("batch request must include inputs as a list")
    results: list[dict[str, Any]] = []
    for item in raw_items:
        if isinstance(item, str):
            results.append({"input": item})
        elif isinstance(item, dict):
            results.append(dict(item))
        else:
            raise ValueError("batch inputs must be strings or objects")
    return results


if __name__ == "__main__":
    raise SystemExit(main())
