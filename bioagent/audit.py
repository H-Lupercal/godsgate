from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import json
import re
from typing import Any


DEFAULT_ROOTS = ("outputs", "/home/neil/godsgate_results")
SCAFFOLD_MARKERS = (
    "Required evidence:",
    "Citations routed to this section:",
    "Missing information or review notes:",
    "supports a structured manuscript output",
)
TRACEBACK_MARKER = "Traceback (most recent call last)"
ORGANISM_HINT_MARKERS = ("OrganismHintRequiredError", "Re-run with an organism hint", "can refer to multiple organisms")
GENE_SYMBOL_PATTERN = re.compile(r"^[A-Z][A-Z0-9-]{1,15}$")


def audit_roots(roots: list[str | Path], *, max_examples: int = 8) -> dict[str, object]:
    run_dirs = _discover_run_dirs(roots)
    issues = {
        "readiness_true_but_blocked_paper": _issue_bucket(),
        "ready_true_with_blocking_issues": _issue_bucket(),
        "not_ready_but_manuscript_like_paper": _issue_bucket(),
        "research_state_missing_final_paper": _issue_bucket(),
        "local_pipeline_missing_pipeline_state": _issue_bucket(),
        "sequence_gene_target_without_organism_hint": _issue_bucket(),
        "pipeline_planned_not_executed": _issue_bucket(),
        "forced_pipeline_marked_no_pipeline_needed": _issue_bucket(),
        "scaffold_template_text_leaked": _issue_bucket(),
        "sequence_novelty_language_in_final_paper": _issue_bucket(),
        "traceback_in_result_bundle": _issue_bucket(),
        "organism_hint_crash_in_result_bundle": _issue_bucket(),
    }
    summary = Counter()
    blocking_checks: Counter[str] = Counter()
    blocking_reasons: Counter[str] = Counter()
    failure_classification = {
        "expected_not_godsgate_bug": _issue_bucket(),
        "historical_fixed_or_stale_artifact": _issue_bucket(),
        "still_actionable": _issue_bucket(),
    }

    for run_dir in run_dirs:
        state = _read_json(run_dir / "state.json")
        readiness = _read_json(run_dir / "quality_checks" / "submission_readiness.json")
        execution = _read_json(run_dir / "analysis" / "execution_summary.json")
        decisions = _read_json(run_dir / "analysis" / "workflow_decisions.json")
        pipeline_state = _read_json(run_dir / "analysis" / "pipeline_state.json")
        paper_path = run_dir / "final_research_paper.md"
        paper_text = _read_text(paper_path)
        first_line = paper_text.splitlines()[0] if paper_text else ""

        summary["run_count"] += 1
        summary["state_count"] += int(bool(state))
        summary["paper_count"] += int(paper_path.is_file())
        summary["submission_readiness_count"] += int(bool(readiness))
        summary["execution_summary_count"] += int(bool(execution))
        summary["pipeline_state_count"] += int(bool(pipeline_state))

        for item in _as_list(readiness.get("blocking_checks")):
            blocking_checks[str(item)] += 1
        for item in _as_list(readiness.get("blocking_reasons")) + _as_list(execution.get("blocking_issues")):
            blocking_reasons[str(item)] += 1

        ready = _readiness_flag(state=state, readiness=readiness, execution=execution)
        blocked_paper = first_line.strip() == "# Preprint Readiness Blocked"
        if ready is True and blocked_paper:
            _record_issue(issues, "readiness_true_but_blocked_paper", run_dir, max_examples, first_line=first_line)

        readiness_blockers = _as_list(readiness.get("blocking_checks")) + _as_list(readiness.get("blocking_reasons"))
        execution_blockers = _as_list(execution.get("blocking_issues"))
        if ready is True and (readiness_blockers or execution_blockers):
            _record_issue(
                issues,
                "ready_true_with_blocking_issues",
                run_dir,
                max_examples,
                first_line=first_line,
                details={"blocking_issues": execution_blockers, "blocking_readiness": readiness_blockers},
            )

        if ready is False and paper_text and not blocked_paper and _looks_like_user_facing_manuscript(paper_text):
            _record_issue(issues, "not_ready_but_manuscript_like_paper", run_dir, max_examples, first_line=first_line)

        if state and not paper_path.is_file() and _looks_like_research_run(state):
            _record_issue(issues, "research_state_missing_final_paper", run_dir, max_examples)

        if _local_pipeline_expected(execution, decisions) and not pipeline_state:
            _record_issue(issues, "local_pipeline_missing_pipeline_state", run_dir, max_examples)

        query_override = str(decisions.get("query_override") or execution.get("query_override") or "")
        if _is_gene_symbol_without_organism_hint(query_override):
            _record_issue(
                issues,
                "sequence_gene_target_without_organism_hint",
                run_dir,
                max_examples,
                details={"query_override": query_override},
            )

        if pipeline_state.get("mode") == "planned_not_executed":
            _record_issue(
                issues,
                "pipeline_planned_not_executed",
                run_dir,
                max_examples,
                details={"branch": pipeline_state.get("branch")},
            )

        if str(decisions.get("pipeline_mode") or execution.get("pipeline_mode") or "").lower() == "always" and not bool(
            decisions.get("needs_pipeline", execution.get("needs_pipeline"))
        ):
            _record_issue(issues, "forced_pipeline_marked_no_pipeline_needed", run_dir, max_examples)

        leaked_markers = [marker for marker in SCAFFOLD_MARKERS if marker in paper_text]
        if leaked_markers:
            _record_issue(
                issues,
                "scaffold_template_text_leaked",
                run_dir,
                max_examples,
                first_line=first_line,
                details={"markers": leaked_markers},
            )

        if _unsupported_sequence_novelty_text(paper_text, pipeline_state):
            _record_issue(issues, "sequence_novelty_language_in_final_paper", run_dir, max_examples, first_line=first_line)

        bundle_text = _small_result_bundle_text(run_dir)
        if TRACEBACK_MARKER in bundle_text:
            _record_issue(issues, "traceback_in_result_bundle", run_dir, max_examples, first_line=first_line)
        if any(marker in bundle_text for marker in ORGANISM_HINT_MARKERS):
            _record_issue(issues, "organism_hint_crash_in_result_bundle", run_dir, max_examples, first_line=first_line)

        classification = _classify_failure(
            paper_text=paper_text,
            blocked_paper=blocked_paper,
            readiness=readiness,
            execution=execution,
            pipeline_state=pipeline_state,
            bundle_text=bundle_text,
            query_override=query_override,
            leaked_markers=leaked_markers,
        )
        if classification:
            _record_issue(failure_classification, classification, run_dir, max_examples, first_line=first_line)

    return {
        "summary": dict(summary),
        "top_blocking_checks": blocking_checks.most_common(20),
        "top_blocking_reasons": blocking_reasons.most_common(20),
        "issues": issues,
        "failure_classification": failure_classification,
    }


def write_markdown_report(report: dict[str, object], output_path: str | Path) -> None:
    lines = ["# Godsgate Run Audit", ""]
    summary = dict(report.get("summary", {}) or {})
    lines.extend(["## Summary", ""])
    for key, value in sorted(summary.items()):
        lines.append(f"- {key}: {value}")

    lines.extend(["", "## Top Blocking Checks", ""])
    for name, count in list(report.get("top_blocking_checks", []) or [])[:20]:
        lines.append(f"- {name}: {count}")
    if not report.get("top_blocking_checks"):
        lines.append("- none")

    lines.extend(["", "## Top Blocking Reasons", ""])
    for name, count in list(report.get("top_blocking_reasons", []) or [])[:20]:
        lines.append(f"- {name}: {count}")
    if not report.get("top_blocking_reasons"):
        lines.append("- none")

    lines.extend(["", "## Failure Classification", ""])
    for name, bucket in sorted(dict(report.get("failure_classification", {}) or {}).items()):
        issue = dict(bucket or {})
        count = int(issue.get("count", 0) or 0)
        lines.append(f"- {name}: {count}")

    lines.extend(["", "## Issues", ""])
    for issue_name, bucket in sorted(dict(report.get("issues", {}) or {}).items()):
        issue = dict(bucket or {})
        count = int(issue.get("count", 0) or 0)
        lines.extend([f"### {issue_name}", "", f"- count: {count}"])
        examples = list(issue.get("examples", []) or [])
        if examples:
            lines.append("- examples:")
            for example in examples:
                details = dict(example.get("details", {}) or {})
                detail_text = f" details={json.dumps(details, sort_keys=True)}" if details else ""
                first_line = str(example.get("first_line") or "").strip()
                first_line_text = f" first_line={json.dumps(first_line)}" if first_line else ""
                lines.append(f"  - {example.get('path')}{first_line_text}{detail_text}")
        lines.append("")

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    Path(output_path).write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit historical Godsgate result directories.")
    parser.add_argument("--root", action="append", dest="roots", help="Result root or run directory to audit. Can be repeated.")
    parser.add_argument("--output-md", default="docs/run-audit.md")
    parser.add_argument("--output-json", default="docs/run-audit.json")
    parser.add_argument("--max-examples", type=int, default=8)
    args = parser.parse_args(argv)

    report = audit_roots([Path(root) for root in (args.roots or DEFAULT_ROOTS)], max_examples=args.max_examples)
    write_markdown_report(report, args.output_md)
    Path(args.output_json).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output_json).write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
    print(f"Wrote {args.output_md} and {args.output_json}")
    return 0


def _discover_run_dirs(roots: list[str | Path]) -> list[Path]:
    candidates: set[Path] = set()
    for raw_root in roots:
        root = Path(raw_root)
        if not root.exists():
            continue
        if _is_run_dir(root):
            candidates.add(root.resolve())
        for pattern in ("state.json", "final_research_paper.md", "submission_readiness.json", "execution_summary.json"):
            for path in root.rglob(pattern):
                parent = path.parent
                if path.name == "submission_readiness.json":
                    parent = parent.parent
                elif path.name == "execution_summary.json":
                    parent = parent.parent
                if _is_run_dir(parent):
                    candidates.add(parent.resolve())
    return sorted(candidates)


def _is_run_dir(path: Path) -> bool:
    return any(
        (path / name).exists()
        for name in (
            "state.json",
            "final_research_paper.md",
            "events.jsonl",
            "quality_checks",
            "analysis",
        )
    )


def _read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return ""


def _as_list(value: object) -> list[object]:
    if isinstance(value, list):
        return value
    if value in (None, ""):
        return []
    return [value]


def _readiness_flag(*, state: dict[str, Any], readiness: dict[str, Any], execution: dict[str, Any]) -> bool | None:
    for value in (
        readiness.get("submission_ready"),
        execution.get("preprint_ready"),
        ((state.get("context") or {}).get("paper_outputs") or {}).get("submission_ready") if isinstance(state.get("context"), dict) else None,
    ):
        if isinstance(value, bool):
            return value
    return None


def _looks_like_user_facing_manuscript(text: str) -> bool:
    lowered = text.lower()
    return text.startswith("# ") and any(marker in lowered for marker in ("## abstract", "## introduction", "## results", "## discussion"))


def _looks_like_research_run(state: dict[str, Any]) -> bool:
    context = state.get("context") if isinstance(state.get("context"), dict) else {}
    return bool(context.get("research_plan") or context.get("paper_outputs") or "research" in str(context.get("workflow_name", "")).lower())


def _local_pipeline_expected(execution: dict[str, Any], decisions: dict[str, Any]) -> bool:
    mode = str(decisions.get("execution_mode") or execution.get("execution_mode") or "").lower()
    branch = str(decisions.get("branch") or execution.get("branch") or "").lower()
    return mode == "local_pipeline" or branch == "sequence_pipeline_local"


def _is_gene_symbol_without_organism_hint(value: str) -> bool:
    normalized = value.strip()
    return bool(normalized and "[" not in normalized and "]" not in normalized and GENE_SYMBOL_PATTERN.fullmatch(normalized))


def _unsupported_sequence_novelty_text(paper_text: str, pipeline_state: dict[str, Any]) -> bool:
    if not paper_text:
        return False
    lowered = paper_text.lower()
    if not any(phrase in lowered for phrase in ("novel sequence", "novel function", "newly discovered", "previously uncharacterized")):
        return False
    mode = str(pipeline_state.get("mode") or "").lower()
    return mode in {"", "planned_not_executed", "blocked_missing_prerequisites"} or bool(pipeline_state.get("errors"))


def _classify_failure(
    *,
    paper_text: str,
    blocked_paper: bool,
    readiness: dict[str, Any],
    execution: dict[str, Any],
    pipeline_state: dict[str, Any],
    bundle_text: str,
    query_override: str,
    leaked_markers: list[str],
) -> str | None:
    blockers = " ".join(
        str(item).lower()
        for item in [
            *_as_list(readiness.get("blocking_checks")),
            *_as_list(readiness.get("blocking_reasons")),
            *_as_list(execution.get("blocking_issues")),
            *_as_list(pipeline_state.get("blocking_issues")),
            *_as_list(pipeline_state.get("required_prerequisites")),
        ]
    )
    if any(
        marker in blockers
        for marker in (
            "galaxy api unavailable",
            "no supported executable tool mapping",
            "workflow_review_required",
            "tool_review_required",
            "missing pfam-a.hmm",
            "non_publication_blast_databases",
            "sequence_similarity_evidence_missing",
            "pipeline_blocked_missing_prerequisites",
            "blocked_missing_public_data",
            "candidate has no downloadable file hints",
        )
    ):
        return "still_actionable"
    if leaked_markers or TRACEBACK_MARKER in bundle_text or _looks_like_user_facing_manuscript(paper_text):
        return "historical_fixed_or_stale_artifact"
    if (
        "hermes_unavailable" in blockers
        or blocked_paper
        or _is_gene_symbol_without_organism_hint(query_override)
        or any(marker in bundle_text for marker in ORGANISM_HINT_MARKERS)
    ):
        return "expected_not_godsgate_bug"
    return None


def _small_result_bundle_text(run_dir: Path) -> str:
    chunks: list[str] = []
    suffixes = {".json", ".jsonl", ".md", ".txt", ".log"}
    for path in run_dir.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in suffixes:
            continue
        try:
            if path.stat().st_size > 1_000_000:
                continue
            chunks.append(path.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            continue
    return "\n".join(chunks)


def _issue_bucket() -> dict[str, object]:
    return {"count": 0, "examples": []}


def _record_issue(
    issues: dict[str, dict[str, object]],
    name: str,
    run_dir: Path,
    max_examples: int,
    *,
    first_line: str = "",
    details: dict[str, object] | None = None,
) -> None:
    bucket = issues[name]
    bucket["count"] = int(bucket.get("count", 0) or 0) + 1
    examples = bucket.setdefault("examples", [])
    if isinstance(examples, list) and len(examples) < max_examples:
        item: dict[str, object] = {"path": str(run_dir)}
        if first_line:
            item["first_line"] = first_line
        if details:
            item["details"] = details
        examples.append(item)


if __name__ == "__main__":
    raise SystemExit(main())
