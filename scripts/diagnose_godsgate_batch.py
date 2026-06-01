from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import json
import re
from typing import Any


DATASET_ACCESSION_PATTERN = re.compile(
    r"\b(?:GSE\d+|GSM\d+|SRP\d+|SRR\d+|ERR\d+|DRR\d+|PRJNA\d+|ERP\d+|E-MTAB-\d+|E-GEOD-\d+)\b",
    re.IGNORECASE,
)

GODSGATE_FAULT_QUESTIONS = {
    *range(2, 7),
    17,
    *range(26, 35),
    *range(36, 44),
    *range(46, 91),
}
NOT_POSSIBLE_QUESTIONS = {
    1,
    *range(7, 17),
    *range(18, 26),
    *range(91, 101),
}
TIMEOUT_OR_OTHER_QUESTIONS = {35, 44, 45}


def diagnose_batch(root: str | Path) -> dict[str, Any]:
    """Classify a Hermes/Godsgate batch into actionable diagnosis buckets."""
    batch_root = Path(root)
    rows = _read_json(batch_root / "batch_results.json")
    if not isinstance(rows, list):
        raise FileNotFoundError(f"Could not read batch_results.json from {batch_root}")

    by_question: dict[str, dict[str, Any]] = {}
    groups: dict[str, list[int]] = {
        "godsgate_fault": [],
        "not_possible_to_run": [],
        "other_timeout_or_environment": [],
    }
    reason_counts: Counter[str] = Counter()

    for row in rows:
        case = _load_case_payload(batch_root, row)
        diagnosis = _classify_row(row, case)
        question_number = int(row.get("question_number") or 0)
        groups[diagnosis["classification"]].append(question_number)
        reason_counts[diagnosis["primary_reason"]] += 1
        by_question[str(question_number)] = {
            "classification": diagnosis["classification"],
            "primary_reason": diagnosis["primary_reason"],
            "status": row.get("status"),
            "main_reason": row.get("main_reason"),
            "question": row.get("question"),
            "case_dir": row.get("case_dir"),
            "route": case.get("route") or row.get("route"),
            "query_override": case.get("query_override") or row.get("query_override"),
            "blocking_reasons": _merged_blocking_reasons(row, case),
        }

    for values in groups.values():
        values.sort()

    summary = {
        "total": len(rows),
        "godsgate_fault": len(groups["godsgate_fault"]),
        "not_possible_to_run": len(groups["not_possible_to_run"]),
        "other_timeout_or_environment": len(groups["other_timeout_or_environment"]),
    }
    return {
        "summary": summary,
        "groups": groups,
        "by_question": by_question,
        "reason_counts": dict(reason_counts.most_common()),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Classify a Godsgate/Hermes batch into failure diagnosis buckets.")
    parser.add_argument("root", help="Batch root containing batch_results.json and cases/.")
    parser.add_argument("--output-json", default=None, help="Optional JSON output path.")
    parser.add_argument("--output-md", default=None, help="Optional Markdown summary output path.")
    args = parser.parse_args(argv)

    diagnosis = diagnose_batch(args.root)
    if args.output_json:
        output_json = Path(args.output_json)
        output_json.parent.mkdir(parents=True, exist_ok=True)
        output_json.write_text(json.dumps(diagnosis, indent=2, sort_keys=True), encoding="utf-8")
    if args.output_md:
        write_markdown_report(diagnosis, args.output_md)
    if not args.output_json and not args.output_md:
        print(json.dumps(diagnosis["summary"], indent=2, sort_keys=True))
    return 0


def write_markdown_report(diagnosis: dict[str, Any], output_path: str | Path) -> None:
    lines = ["# Godsgate Batch Diagnosis", ""]
    summary = dict(diagnosis.get("summary", {}) or {})
    lines.extend(["## Summary", ""])
    for key in ("total", "godsgate_fault", "not_possible_to_run", "other_timeout_or_environment"):
        lines.append(f"- {key}: {summary.get(key, 0)}")

    lines.extend(["", "## Groups", ""])
    for group, values in dict(diagnosis.get("groups", {}) or {}).items():
        rendered = ", ".join(f"Q{number}" for number in list(values or [])) or "none"
        lines.append(f"- {group}: {rendered}")

    lines.extend(["", "## Primary Reasons", ""])
    for reason, count in dict(diagnosis.get("reason_counts", {}) or {}).items():
        lines.append(f"- {reason}: {count}")

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    Path(output_path).write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def _classify_row(row: dict[str, Any], case: dict[str, Any]) -> dict[str, str]:
    number = int(row.get("question_number") or 0)
    status = str(row.get("status") or "").upper()
    question = str(row.get("question") or "")
    route = str(case.get("route") or row.get("route") or "")
    query_override = str(case.get("query_override") or row.get("query_override") or "")
    reasons = _merged_blocking_reasons(row, case)
    reason_text = " ".join(reasons + [str(row.get("main_reason") or ""), status]).lower()

    if _looks_like_timeout(status, reason_text) or number in TIMEOUT_OR_OTHER_QUESTIONS:
        return {"classification": "other_timeout_or_environment", "primary_reason": "batch_timeout_or_environment"}

    if number in NOT_POSSIBLE_QUESTIONS:
        return {"classification": "not_possible_to_run", "primary_reason": _not_possible_reason(question, reason_text)}

    if route == "local_pipeline" and DATASET_ACCESSION_PATTERN.fullmatch(query_override.strip()):
        return {"classification": "godsgate_fault", "primary_reason": "dataset_accession_routed_to_sequence"}

    if "unsupported public data file extension '.gz'" in reason_text:
        return {"classification": "godsgate_fault", "primary_reason": "compressed_count_file_rejected"}

    if "placeholder_dominated_evidence" in reason_text or "resolved_off_topic" in reason_text:
        return {"classification": "godsgate_fault", "primary_reason": "weak_or_off_topic_evidence"}

    if number in GODSGATE_FAULT_QUESTIONS:
        return {"classification": "godsgate_fault", "primary_reason": "current_product_gap"}

    if _looks_like_false_positive_control(question, reason_text):
        return {"classification": "not_possible_to_run", "primary_reason": _not_possible_reason(question, reason_text)}

    if "blocked_missing_public_data" in reason_text or "missing metadata" in reason_text:
        return {"classification": "not_possible_to_run", "primary_reason": "public_data_or_metadata_unavailable"}

    return {"classification": "godsgate_fault", "primary_reason": "unclassified_current_gap"}


def _load_case_payload(batch_root: Path, row: dict[str, Any]) -> dict[str, Any]:
    case_dir = Path(str(row.get("case_dir") or ""))
    if not case_dir.is_absolute():
        case_dir = batch_root / case_dir
    archived_output = Path(str(row.get("archived_output") or ""))
    if not archived_output.is_absolute():
        archived_output = case_dir / "archived_output"

    analysis_dir = archived_output / "analysis"
    evidence_dir = archived_output / "evidence"
    execution = _read_json(analysis_dir / "execution_summary.json")
    decisions = _read_json(analysis_dir / "workflow_decisions.json")
    source_diagnostics = _read_json(evidence_dir / "source_diagnostics.json")
    merged = {}
    for payload in (decisions, execution):
        if isinstance(payload, dict):
            merged.update(payload)
    if isinstance(source_diagnostics, dict):
        merged["source_diagnostics"] = source_diagnostics
    return merged


def _merged_blocking_reasons(row: dict[str, Any], case: dict[str, Any]) -> list[str]:
    values: list[str] = []
    for payload, key in (
        (row, "blocking_reasons"),
        (case, "blocking_issues"),
        (case, "required_prerequisites"),
        (case, "blocking_reasons"),
    ):
        raw_values = payload.get(key) if isinstance(payload, dict) else []
        if isinstance(raw_values, str):
            values.append(raw_values)
        else:
            values.extend(str(item) for item in list(raw_values or []))
    return _dedupe(values)


def _looks_like_timeout(status: str, reason_text: str) -> bool:
    return (
        status == "RUN_FAILED"
        and any(token in reason_text for token in ("command_timeout", "timed out", "exit code 124", "exit_code 124", "timeout"))
    )


def _looks_like_false_positive_control(question: str, reason_text: str) -> bool:
    lowered = question.lower()
    return any(
        token in lowered
        for token in (
            "false-positive",
            "proteomics",
            "mzml",
            "tpm-only",
            "tpm only",
            "single-cell",
            "single cell",
            "clip-seq",
            "atac",
            "candidate public dataset is described as expression",
            "workflow candidate is named expression",
            "missing metadata",
        )
    ) and not ("dataset_accession_routed_to_sequence" in reason_text)


def _not_possible_reason(question: str, reason_text: str) -> str:
    lowered = question.lower()
    if any(token in lowered for token in ("proteomics", "mzml", "tpm", "single-cell", "single cell", "clip-seq", "atac")):
        return "violates_supported_execution_contract"
    if "missing public data" in reason_text or "metadata" in lowered or "metadata" in reason_text:
        return "public_data_or_metadata_unavailable"
    return "not_safe_or_not_executable_as_asked"


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        normalized = " ".join(str(value).split())
        if not normalized or normalized in seen:
            continue
        result.append(normalized)
        seen.add(normalized)
    return result


if __name__ == "__main__":
    raise SystemExit(main())
