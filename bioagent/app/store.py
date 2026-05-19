from __future__ import annotations

from pathlib import Path
import json
import zipfile


class ResearchRunStore:
    def __init__(self, output_root: str | Path) -> None:
        self.output_root = Path(output_root)

    def list_runs(self) -> list[dict[str, object]]:
        if not self.output_root.exists():
            return []
        items: list[dict[str, object]] = []
        for run_dir in sorted([item for item in self.output_root.iterdir() if item.is_dir()], key=lambda item: item.name, reverse=True):
            state_path = run_dir / "state.json"
            if not state_path.exists():
                continue
            state = json.loads(state_path.read_text(encoding="utf-8"))
            context = state.get("context", {})
            items.append(
                {
                    "run_id": state.get("run_id"),
                    "input_value": state.get("input_value"),
                    "started_at": state.get("started_at"),
                    "output_dir": state.get("output_dir"),
                    "paper_type": (context.get("research_plan") or {}).get("paper_type"),
                    "has_paper": (run_dir / "final_research_paper.md").exists(),
                    "has_validation": (run_dir / "quality_checks" / "final_validation_report.md").exists(),
                    "submission_ready": bool((context.get("paper_outputs") or {}).get("submission_ready", False)),
                    "execution_mode": (context.get("paper_outputs") or {}).get("execution_mode"),
                }
            )
        return items

    def get_run(self, run_id: str) -> dict[str, object] | None:
        run_dir = self.output_root / run_id
        state_path = run_dir / "state.json"
        if not state_path.exists():
            return None
        state = json.loads(state_path.read_text(encoding="utf-8"))
        return {
            "state": state,
            "artifacts": self.list_artifacts(run_id),
            "events_path": str(run_dir / "events.jsonl"),
        }

    def list_artifacts(self, run_id: str) -> dict[str, object]:
        run_dir = self.output_root / run_id
        if not run_dir.exists():
            return {}
        return {
            "markdown": _maybe(run_dir / "final_research_paper.md"),
            "html": _maybe(run_dir / "final_research_paper.html"),
            "docx": _maybe(run_dir / "final_research_paper.docx"),
            "pdf": _maybe(run_dir / "final_research_paper.pdf"),
            "validation_report": _maybe(run_dir / "quality_checks" / "final_validation_report.md"),
            "paper_score": _maybe(run_dir / "quality_checks" / "paper_score.json"),
            "unsupported_claims": _maybe(run_dir / "quality_checks" / "unsupported_claims.json"),
            "citation_errors": _maybe(run_dir / "quality_checks" / "citation_errors.json"),
            "evidence_quality": _maybe(run_dir / "quality_checks" / "evidence_quality.json"),
            "reproducibility_check": _maybe(run_dir / "quality_checks" / "reproducibility_check.json"),
            "sources": _maybe(run_dir / "evidence" / "sources.json"),
            "claims": _maybe(run_dir / "evidence" / "claims_matrix.json"),
            "citations": _maybe(run_dir / "manuscript" / "references.json"),
            "citation_map": _maybe(run_dir / "evidence" / "citation_map.json"),
            "contradictions": _maybe(run_dir / "evidence" / "contradictions.json"),
            "evidence_graph": _maybe(run_dir / "evidence" / "evidence_graph.json"),
            "database_raw_results": _maybe(run_dir / "evidence" / "database_raw_results.json"),
            "route_plan": _maybe(run_dir / "evidence" / "route_plan.json"),
            "workflow_decisions": _maybe(run_dir / "analysis" / "workflow_decisions.json"),
            "execution_summary": _maybe(run_dir / "analysis" / "execution_summary.json"),
            "galaxy_jobs": _maybe(run_dir / "analysis" / "galaxy_jobs.json"),
            "capability_status": _maybe(run_dir / "environment" / "capability_status.json"),
            "references": _maybe(run_dir / "manuscript" / "references.bib"),
            "references_md": _maybe(run_dir / "manuscript" / "references.md"),
            "manuscript_dir": _maybe(run_dir / "manuscript"),
            "supplement_dir": _maybe(run_dir / "supplement"),
            "debug_bundle": _maybe(run_dir / "debug_bundle.json"),
            "submission_bundle": _maybe(run_dir / "submission_bundle.zip"),
            "submission_readiness": _maybe(run_dir / "quality_checks" / "submission_readiness.json"),
        }

    def get_events(self, run_id: str) -> list[dict[str, object]]:
        path = self.output_root / run_id / "events.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def append_review_event(self, run_id: str, action: str, payload: dict[str, object]) -> dict[str, object]:
        run_dir = self.output_root / run_id
        if not run_dir.exists():
            raise FileNotFoundError(run_id)
        events_path = run_dir / "events.jsonl"
        record = {"timestamp": payload.get("timestamp"), "event": action, "payload": payload}
        with events_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")
        return record

    def package_run(self, run_id: str) -> str:
        run_dir = self.output_root / run_id
        if not run_dir.exists():
            raise FileNotFoundError(run_id)
        zip_path = run_dir / "submission_bundle.zip"
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path in run_dir.rglob("*"):
                if path == zip_path or path.is_dir():
                    continue
                archive.write(path, arcname=path.relative_to(run_dir))
        return str(zip_path)


def _maybe(path: Path) -> str | None:
    return str(path) if path.exists() else None
