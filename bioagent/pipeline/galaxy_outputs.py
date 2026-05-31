from __future__ import annotations

from pathlib import Path
from typing import Any
import json

from bioagent.pipeline.bulk_rnaseq import analyze_bulk_rnaseq_contract


def normalize_dynamic_galaxy_outputs(
    contract: dict[str, Any],
    *,
    output_dir: str | Path,
    provenance: dict[str, Any] | None = None,
    downloaded_outputs: dict[str, str] | None = None,
) -> dict[str, Any]:
    analysis_subtype = str(contract.get("analysis_subtype", "")).strip()
    if analysis_subtype == "bulk_rnaseq_count_matrix":
        return analyze_bulk_rnaseq_contract(contract, output_dir=output_dir, provenance=provenance, downloaded_outputs=downloaded_outputs)
    root = Path(output_dir) / "analysis"
    root.mkdir(parents=True, exist_ok=True)
    methods_provenance = {
        "analysis_subtype": analysis_subtype,
        "input_files": dict(contract.get("input_files", {}) or {}),
        "selected_server": (provenance or {}).get("server_name"),
        "workflow_id": (provenance or {}).get("workflow_id"),
        "invocation_id": (provenance or {}).get("invocation_id"),
        "history_id": (provenance or {}).get("history_id"),
        "job_id": (provenance or {}).get("job_id"),
        "workflow_selection_mode": (provenance or {}).get("workflow_selection_mode"),
        "workflow_selection_confidence": (provenance or {}).get("workflow_selection_confidence"),
        "workflow_selection_reason": (provenance or {}).get("workflow_selection_reason"),
        "workflow_candidates_considered": list((provenance or {}).get("workflow_candidates_considered", []) or []),
        "fallback_reason": (provenance or {}).get("fallback_reason"),
        "downloaded_outputs": dict(downloaded_outputs or {}),
        "data_acquisition": dict((provenance or {}).get("data_acquisition", {}) or {}),
        "output_role_mapping": dict((provenance or {}).get("output_role_mapping", {}) or {}),
        "analysis_origin": "downloaded_galaxy_outputs" if downloaded_outputs else "dynamic_workflow_manifest_only",
    }
    manifest = {
        "analysis_subtype": analysis_subtype,
        "scientific_goal": contract.get("scientific_goal"),
        "topic": contract.get("topic"),
        "input_files": dict(contract.get("input_files", {}) or {}),
        "expected_output_roles": list(contract.get("expected_output_roles", []) or []),
        "downloaded_outputs": dict(downloaded_outputs or {}),
        "methods_provenance": methods_provenance,
        "provenance": dict(provenance or {}),
    }
    manifest_path = root / "dynamic_galaxy_output_manifest.json"
    methods_path = root / "methods_provenance.json"
    summary_path = root / f"{analysis_subtype}_summary.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    methods_path.write_text(json.dumps(methods_provenance, indent=2), encoding="utf-8")
    summary_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return {
        "analysis_subtype": analysis_subtype,
        "artifacts": {
            "dynamic_manifest": str(manifest_path),
            "methods_provenance": str(methods_path),
            "summary": str(summary_path),
        },
        "methods_provenance": methods_provenance,
        "downloaded_outputs": dict(downloaded_outputs or {}),
        "figures": [],
        "tables": [],
        "provenance": dict(provenance or {}),
    }
