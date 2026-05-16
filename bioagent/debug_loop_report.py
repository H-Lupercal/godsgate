from __future__ import annotations

from pathlib import Path
from typing import Any
import json


def _coerce_parsed_payload(result: dict[str, Any]) -> dict[str, Any] | None:
    parsed = result.get("parsed")
    if isinstance(parsed, dict):
        return parsed
    stdout_json = result.get("stdout_json")
    if isinstance(stdout_json, dict):
        return stdout_json
    return None


def extract_case_summary(result: dict[str, Any]) -> dict[str, Any]:
    parsed = _coerce_parsed_payload(result)
    base = {
        "name": result.get("name") or result.get("id") or result.get("slug"),
        "input": result.get("input") or result.get("query"),
        "exit_code": result.get("exit_code"),
        "run_id": None,
        "identifier": None,
        "sequence_type": None,
        "summary": None,
        "confidence": None,
        "error": None,
        "hint": None,
        "anomalies": [],
    }
    if not isinstance(parsed, dict):
        base["anomalies"].append("missing_structured_json")
        return base
    if parsed.get("ok") is False:
        base["error"] = parsed.get("error")
        base["hint"] = parsed.get("hint")
        if not base["error"]:
            base["anomalies"].append("missing_error_field")
        return base

    sequence_record = parsed.get("sequence_record") or {}
    inference = parsed.get("inference") or {}
    state = parsed.get("state") or {}
    context = state.get("context") if isinstance(state, dict) else {}
    if not isinstance(sequence_record, dict):
        sequence_record = {}
    if not isinstance(context, dict):
        context = {}
    if not sequence_record and isinstance(context.get("sequence_record"), dict):
        sequence_record = context["sequence_record"]

    base["run_id"] = state.get("run_id")
    base["identifier"] = sequence_record.get("identifier")
    base["sequence_type"] = sequence_record.get("sequence_type")
    if isinstance(inference, dict):
        base["summary"] = inference.get("summary")
        base["confidence"] = inference.get("confidence")

    if base["identifier"] is None:
        base["anomalies"].append("missing_identifier")
    if base["sequence_type"] is None:
        base["anomalies"].append("missing_sequence_type")
    if base["summary"] is None:
        base["anomalies"].append("missing_summary")
    return base


def summarize_loop_results(results: list[dict[str, Any]]) -> dict[str, Any]:
    cases = [extract_case_summary(item) for item in results]
    exit_code_counts: dict[int, int] = {}
    anomaly_counts: dict[str, int] = {}
    for case in cases:
        exit_code = int(case.get("exit_code", 0) or 0)
        exit_code_counts[exit_code] = exit_code_counts.get(exit_code, 0) + 1
        for anomaly in case.get("anomalies", []):
            anomaly_counts[str(anomaly)] = anomaly_counts.get(str(anomaly), 0) + 1
    return {
        "case_count": len(cases),
        "exit_code_counts": exit_code_counts,
        "cases": cases,
        "anomaly_counts": anomaly_counts,
    }


def load_loop_results(path: str | Path) -> list[dict[str, Any]]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    return _coerce_results_payload(payload)


def load_loop_artifact(path: str | Path) -> list[dict[str, Any]]:
    target = Path(path)
    if target.is_file():
        return load_loop_results(target)

    candidates = [
        "loop_results_post.json",
        "loop_results.json",
        "postpatch_summary.json",
        "baseline_summary.json",
    ]
    best_results: list[dict[str, Any]] = []
    best_score: tuple[int, int, int] | None = None
    for name in candidates:
        candidate = target / name
        if candidate.exists():
            results = load_loop_results(candidate)
            summary = summarize_loop_results(results)
            score = _results_score(summary)
            if best_score is None or score > best_score:
                best_results = results
                best_score = score
    return best_results


def render_loop_report(summary: dict[str, Any], *, title: str, source_path: str | None = None) -> str:
    lines = [f"# {title}", ""]
    if source_path:
        lines.append(f"Directory: `{source_path}`")
        lines.append("")
    lines.append("## Exit-code summary")
    lines.append(f"- cases: {summary.get('case_count', 0)}")
    exit_code_counts = summary.get("exit_code_counts", {}) or {}
    for exit_code in sorted(exit_code_counts):
        lines.append(f"- exit={exit_code}: {exit_code_counts[exit_code]}")
    anomaly_counts = summary.get("anomaly_counts", {}) or {}
    if anomaly_counts:
        lines.append("")
        lines.append("## Anomalies")
        for anomaly in sorted(anomaly_counts):
            lines.append(f"- {anomaly}: {anomaly_counts[anomaly]}")
    lines.append("")
    lines.append("## Per-case results")
    for case in summary.get("cases", []) or []:
        lines.append(
            "- "
            f"`{case.get('name')}`: exit={case.get('exit_code')}; "
            f"run_id={case.get('run_id')}; "
            f"identifier={case.get('identifier')}; seq_type={case.get('sequence_type')}; "
            f"summary={case.get('summary')}; confidence={case.get('confidence')}; "
            f"error={case.get('error')}; "
            f"hint={case.get('hint')}; anomalies={case.get('anomalies') or []}"
        )
    return "\n".join(lines) + "\n"


def _coerce_results_payload(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        if payload and isinstance(payload[0], dict) and (
            "parsed" in payload[0] or "stdout_json" in payload[0] or "stdout_path" in payload[0]
        ):
            return payload
        return [_from_summary_entry(item) for item in payload if isinstance(item, dict)]
    return []


def _from_summary_entry(item: dict[str, Any]) -> dict[str, Any]:
    parsed: dict[str, Any]
    error_list = item.get("errors") or []
    if item.get("ok") is False:
        parsed = {
            "ok": False,
            "error": item.get("error") or (error_list[0] if error_list else None),
            "hint": item.get("hint"),
        }
    else:
        parsed = {
            "state": {
                "run_id": item.get("run_id"),
                "context": {"sequence_record": item.get("sequence_record") or {}},
            },
            "sequence_record": item.get("sequence_record") or {},
            "inference": {
                "summary": item.get("inference_summary")
                or ((item.get("inference") or {}).get("summary") if isinstance(item.get("inference"), dict) else None),
                "confidence": item.get("confidence")
                or ((item.get("inference") or {}).get("confidence") if isinstance(item.get("inference"), dict) else None),
            },
        }
    return {
        "name": item.get("slug"),
        "input": item.get("query"),
        "exit_code": item.get("exit_code"),
        "parsed": parsed,
    }


def _results_score(summary: dict[str, Any]) -> tuple[int, int, int]:
    cases = list(summary.get("cases", []) or [])
    anomaly_counts = dict(summary.get("anomaly_counts", {}) or {})
    missing_identifier = int(anomaly_counts.get("missing_identifier", 0))
    missing_sequence_type = int(anomaly_counts.get("missing_sequence_type", 0))
    missing_summary = int(anomaly_counts.get("missing_summary", 0))
    missing_error_field = int(anomaly_counts.get("missing_error_field", 0))
    total_penalty = missing_identifier + missing_sequence_type + missing_summary + missing_error_field
    populated = sum(
        1
        for case in cases
        if case.get("identifier") is not None and case.get("sequence_type") is not None
    )
    return (populated, -total_penalty, len(cases))
