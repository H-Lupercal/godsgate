from __future__ import annotations

from datetime import datetime, timezone
from html import escape
import json
from pathlib import Path
from typing import Any


KNOWN_ARTIFACTS: tuple[tuple[str, str, str], ...] = (
    ("sources", "evidence/sources.json", "evidence"),
    ("claims", "evidence/claims_matrix.json", "evidence"),
    ("evidence_graph", "evidence/evidence_graph.json", "evidence"),
    ("references_json", "manuscript/references.json", "manuscript"),
    ("references_bib", "manuscript/references.bib", "manuscript"),
    ("manuscript", "final_research_paper.md", "manuscript"),
    ("execution_summary", "analysis/execution_summary.json", "analysis"),
    ("workflow_decisions", "analysis/workflow_decisions.json", "analysis"),
    ("pipeline_state", "analysis/pipeline_state.json", "analysis"),
    ("model_evidence", "analysis/model_evidence.json", "analysis"),
    ("galaxy_jobs", "analysis/galaxy_jobs.json", "analysis"),
    ("verification_plan", "analysis/post_run_verification_plan.json", "quality"),
    ("validation_report", "quality_checks/final_validation_report.md", "quality"),
    ("paper_score", "quality_checks/paper_score.json", "quality"),
    ("unsupported_claims", "quality_checks/unsupported_claims.json", "quality"),
    ("citation_errors", "quality_checks/citation_errors.json", "quality"),
    ("reproducibility", "quality_checks/reproducibility_check.json", "quality"),
    ("submission_readiness", "quality_checks/submission_readiness.json", "quality"),
    ("run_manifest", "provenance/run_manifest.json", "provenance"),
)


def build_run_index(run_dir: str | Path) -> dict:
    root = Path(run_dir)
    warnings: list[str] = []
    artifacts = [
        {"name": name, "path": relpath, "category": category, "exists": (root / relpath).exists()}
        for name, relpath, category in KNOWN_ARTIFACTS
    ]
    intent_contract = _dict(_read_json(root, root / "analysis" / "intent_contract.json", warnings, default={}))
    state = _dict(_read_json(root, root / "state.json", warnings, default={}))
    readiness = _dict(_read_json(root, root / "quality_checks" / "submission_readiness.json", warnings, default={}))
    verification_plan = _dict(_read_json(root, root / "analysis" / "post_run_verification_plan.json", warnings, default={}))
    execution_summary = _dict(_read_json(root, root / "analysis" / "execution_summary.json", warnings, default={}))
    sources_payload = _read_json(root, root / "evidence" / "sources.json", warnings, default=[])
    claims_payload = _read_json(root, root / "evidence" / "claims_matrix.json", warnings, default=[])
    references_payload = _read_json(root, root / "manuscript" / "references.json", warnings, default=[])
    galaxy_jobs_payload = _read_json(root, root / "analysis" / "galaxy_jobs.json", warnings, default=[])
    model_evidence_payload = _read_json(root, root / "analysis" / "model_evidence.json", warnings, default=[])

    return {
        "run_dir": str(root),
        "generated_at": _utc_now(),
        "inputs": _inputs(intent_contract, state),
        "status": {
            "submission_ready": bool(readiness.get("submission_ready", False)),
            "current_status": str(verification_plan.get("current_status") or "unknown"),
        },
        "artifacts": artifacts,
        "evidence": {
            "sources": _count_records(sources_payload),
            "claims": _count_records(claims_payload),
            "citations": _count_records(references_payload),
            "facet_coverage": _facet_coverage(root, sources_payload, warnings),
        },
        "citation_check": _citation_check(root, warnings),
        "blockers": _blockers(execution_summary, verification_plan),
        "next_actions": _list_of_dicts(verification_plan.get("unblock_plan")),
        "galaxy_jobs": galaxy_jobs_payload if isinstance(galaxy_jobs_payload, list) else [],
        "model_executions": _model_execution_summaries(model_evidence_payload),
        "warnings": warnings,
    }


def write_run_index(run_dir: str | Path) -> dict[str, str]:
    root = Path(run_dir)
    root.mkdir(parents=True, exist_ok=True)
    index = build_run_index(root)
    index_json = root / "index.json"
    index_html = root / "index.html"
    index_json.write_text(json.dumps(index, indent=2), encoding="utf-8")
    index_html.write_text(_render_html(index), encoding="utf-8")
    return {"index_json": str(index_json), "index_html": str(index_html)}


def _read_json(root: Path, path: Path, warnings: list[str], *, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        warnings.append(f"Malformed JSON in {_relative(root, path)}: {exc.__class__.__name__}")
        return default


def _relative(root: Path, path: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _dict(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _inputs(intent_contract: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    context = _dict(state.get("context"))
    runtime_options = _dict(context.get("runtime_options"))
    values = {
        "input_value": intent_contract.get("input_value") or state.get("input_value") or runtime_options.get("topic"),
        "organism": intent_contract.get("organism") or intent_contract.get("organism_or_context") or runtime_options.get("organism"),
        "mode": intent_contract.get("work_mode") or intent_contract.get("pipeline_mode") or runtime_options.get("work_mode"),
        "primary_output": intent_contract.get("primary_output") or runtime_options.get("primary_output"),
        "paper_type": intent_contract.get("paper_type"),
    }
    return {key: value for key, value in values.items() if value not in (None, "", [])}


def _count_records(payload: Any) -> int:
    if isinstance(payload, list):
        return len(payload)
    if isinstance(payload, dict):
        for key in ("items", "records", "sources", "claims", "references", "citations"):
            value = payload.get(key)
            if isinstance(value, list):
                return len(value)
    return 0


def _model_execution_summaries(payload: Any) -> list[dict[str, Any]]:
    if not isinstance(payload, list):
        return []
    summaries: list[dict[str, Any]] = []
    for item in payload:
        record = _dict(item)
        if not record:
            continue
        provenance = _dict(record.get("provenance"))
        summaries.append(
            {
                "operation": str(record.get("tool") or ""),
                "backend": str(provenance.get("backend") or ""),
                "model": str(record.get("model") or ""),
                "model_version": str(record.get("model_version") or ""),
                "input_hash": str(provenance.get("input_hash") or ""),
                "state": "succeeded",
                "remote_data": bool(provenance.get("remote_data", False)),
                "cached": bool(provenance.get("cached", False)),
                "claim_tier": str(record.get("claim_tier") or ""),
            }
        )
    return summaries


def _facet_coverage(root: Path, sources_payload: Any, warnings: list[str]) -> dict[str, Any] | None:
    coverage_path = root / "evidence" / "facet_coverage.json"
    if coverage_path.exists():
        coverage = _read_json(root, coverage_path, warnings, default=None)
        return _dict(coverage) or None
    if isinstance(sources_payload, dict):
        coverage = sources_payload.get("facet_coverage")
        return _dict(coverage) or None
    return None


def _citation_check(root: Path, warnings: list[str]) -> dict[str, int] | None:
    path = root / "quality_checks" / "citation_errors.json"
    if not path.exists():
        return None
    payload = _read_json(root, path, warnings, default=None)
    if payload is None:
        return None
    counts: dict[str, int] = {}
    if isinstance(payload, list):
        for item in payload:
            status = str(_dict(item).get("status") or "unknown")
            counts[status] = counts.get(status, 0) + 1
        return counts
    if isinstance(payload, dict):
        verdicts = payload.get("verification_verdicts")
        if isinstance(verdicts, list):
            for item in verdicts:
                status = str(_dict(item).get("status") or "unknown")
                counts[status] = counts.get(status, 0) + 1
        for key, value in payload.items():
            if key == "verification_verdicts":
                continue
            if isinstance(value, list):
                counts[str(key)] = len(value)
        return counts
    return None


def _blockers(execution_summary: dict[str, Any], verification_plan: dict[str, Any]) -> list[str]:
    blockers: list[str] = []
    for item in _as_list(execution_summary.get("blocking_issues")):
        _append_unique(blockers, str(item))
    for item in _as_list(verification_plan.get("blocked_checks")):
        payload = _dict(item)
        check = payload.get("check")
        if check:
            _append_unique(blockers, str(check))
    return blockers


def _list_of_dicts(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [dict(item) if isinstance(item, dict) else {"value": item} for item in value]


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _append_unique(items: list[str], value: str) -> None:
    if value and value not in items:
        items.append(value)


def _render_html(index: dict[str, Any]) -> str:
    status = _dict(index.get("status"))
    evidence = _dict(index.get("evidence"))
    artifacts = _as_list(index.get("artifacts"))
    blockers = [str(item) for item in _as_list(index.get("blockers"))]
    next_actions = _list_of_dicts(index.get("next_actions"))
    warnings = [str(item) for item in _as_list(index.get("warnings"))]
    rows = "\n".join(_artifact_row(item) for item in artifacts)
    blockers_html = _items_list(blockers) if blockers else "<p>None</p>"
    next_actions_html = _actions_list(next_actions) if next_actions else "<p>None</p>"
    warnings_html = _items_list(warnings) if warnings else "<p>None</p>"
    return (
        "<!doctype html>\n"
        "<html lang=\"en\">\n"
        "<head>\n"
        "  <meta charset=\"utf-8\">\n"
        "  <title>Godsgate Run Index</title>\n"
        "  <style>"
        "body{font-family:system-ui,-apple-system,Segoe UI,sans-serif;margin:2rem;line-height:1.45;color:#1f2933;}"
        "table{border-collapse:collapse;width:100%;margin-top:1rem;}th,td{border:1px solid #d8dee4;padding:.45rem;text-align:left;}"
        "th{background:#f6f8fa;}code{background:#f6f8fa;padding:.1rem .25rem;border-radius:4px;}"
        ".missing{color:#6b7280;}.ok{color:#0f766e;}"
        "</style>\n"
        "</head>\n"
        "<body>\n"
        f"  <h1>Godsgate Run Index</h1>\n"
        f"  <p><strong>Run:</strong> <code>{escape(str(index.get('run_dir', '')))}</code></p>\n"
        f"  <p><strong>Status:</strong> {escape(str(status.get('current_status', 'unknown')))}; "
        f"<strong>submission_ready:</strong> {escape(str(status.get('submission_ready', False)).lower())}</p>\n"
        "  <h2>Evidence</h2>\n"
        f"  <p>Sources: {int(evidence.get('sources') or 0)}; "
        f"Claims: {int(evidence.get('claims') or 0)}; "
        f"Citations: {int(evidence.get('citations') or 0)}</p>\n"
        "  <h2>Artifacts</h2>\n"
        "  <table><thead><tr><th>Name</th><th>Category</th><th>Status</th><th>Path</th></tr></thead><tbody>\n"
        f"{rows}\n"
        "  </tbody></table>\n"
        "  <h2>Blockers</h2>\n"
        f"  {blockers_html}\n"
        "  <h2>Next Actions</h2>\n"
        f"  {next_actions_html}\n"
        "  <h2>Warnings</h2>\n"
        f"  {warnings_html}\n"
        "</body>\n"
        "</html>\n"
    )


def _artifact_row(item: Any) -> str:
    payload = _dict(item)
    name = escape(str(payload.get("name", "")))
    category = escape(str(payload.get("category", "")))
    relpath = str(payload.get("path", ""))
    exists = bool(payload.get("exists"))
    status_class = "ok" if exists else "missing"
    status = "exists" if exists else "missing"
    path_html = f"<a href=\"{escape(relpath)}\">{escape(relpath)}</a>" if exists else escape(relpath)
    return f"    <tr><td>{name}</td><td>{category}</td><td class=\"{status_class}\">{status}</td><td>{path_html}</td></tr>"


def _items_list(items: list[str]) -> str:
    return "<ul>" + "".join(f"<li>{escape(item)}</li>" for item in items) + "</ul>"


def _actions_list(actions: list[dict[str, Any]]) -> str:
    items = []
    for action in actions:
        order = action.get("order")
        prefix = f"{order}. " if order is not None else ""
        blocker = action.get("blocker") or action.get("check") or action.get("value") or "next action"
        fix = action.get("fix_action") or action.get("action") or action.get("rerun_command") or ""
        items.append(f"<li>{escape(prefix + str(blocker))}: {escape(str(fix))}</li>")
    return "<ol>" + "".join(items) + "</ol>"
