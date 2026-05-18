from __future__ import annotations

from pathlib import Path
from typing import Any

from bioagent.pipeline.bulk_rnaseq import load_bulk_rnaseq_contract


def load_dynamic_galaxy_contract(
    *,
    topic: str,
    runtime_options: dict[str, object] | None,
    scientific_goal: str,
    analysis_subtype: str,
) -> dict[str, Any]:
    options = dict(runtime_options or {})
    galaxy_inputs = _parse_galaxy_inputs(options.get("galaxy_inputs"))
    if analysis_subtype == "bulk_rnaseq_count_matrix":
        contract = load_bulk_rnaseq_contract(options)
        contract["input_files"] = {
            "count_matrix": str(contract["count_matrix_path"]),
            "sample_sheet": str(contract["sample_sheet_path"]),
        }
        contract["expected_output_roles"] = ["qc_summary", "differential_expression", "enrichment", "contrasts"]
        contract["scientific_goal"] = scientific_goal
        return contract
    if analysis_subtype == "singlecell_count_matrix":
        count_matrix_path = _require_file(options.get("count_matrix_path"), "count_matrix_path")
        sample_sheet_path = _require_file(options.get("sample_sheet_path"), "sample_sheet_path")
        return {
            "analysis_subtype": analysis_subtype,
            "scientific_goal": scientific_goal,
            "topic": topic,
            "input_files": {
                "count_matrix": count_matrix_path,
                "sample_sheet": sample_sheet_path,
            },
            "expected_output_roles": ["qc_summary", "clusters", "marker_genes"],
        }
    if analysis_subtype == "microbiology_taxonomy_table":
        taxonomy_table_path = _require_file(options.get("taxonomy_table_path"), "taxonomy_table_path", fallback=galaxy_inputs.get("taxonomy_table"))
        return {
            "analysis_subtype": analysis_subtype,
            "scientific_goal": scientific_goal,
            "topic": topic,
            "input_files": {"taxonomy_table": taxonomy_table_path},
            "expected_output_roles": ["taxonomy_profile", "qc_summary"],
        }
    if analysis_subtype == "biodiversity_assembly_annotation":
        assembly_fasta_path = _require_file(options.get("assembly_fasta_path"), "assembly_fasta_path", fallback=galaxy_inputs.get("assembly_fasta"))
        return {
            "analysis_subtype": analysis_subtype,
            "scientific_goal": scientific_goal,
            "topic": topic,
            "input_files": {"assembly_fasta": assembly_fasta_path},
            "expected_output_roles": ["assembly_summary", "annotation_summary"],
        }
    if analysis_subtype == "imaging_segmentation":
        image_input_path = _require_file(options.get("image_input_path"), "image_input_path", fallback=galaxy_inputs.get("image_input"))
        return {
            "analysis_subtype": analysis_subtype,
            "scientific_goal": scientific_goal,
            "topic": topic,
            "input_files": {"image_input": image_input_path},
            "expected_output_roles": ["segmentation_summary", "qc_summary"],
        }
    if analysis_subtype == "generic_galaxy_workflow":
        if not galaxy_inputs:
            raise ValueError("Generic Galaxy workflow execution requires at least one --galaxy-input role=path value.")
        return {
            "analysis_subtype": analysis_subtype,
            "scientific_goal": scientific_goal,
            "topic": topic,
            "input_files": dict(galaxy_inputs),
            "expected_output_roles": [],
        }
    raise ValueError(f"Unsupported dynamic Galaxy analysis subtype '{analysis_subtype}'.")


def can_load_dynamic_galaxy_contract(*, runtime_options: dict[str, object] | None, analysis_subtype: str) -> bool:
    options = dict(runtime_options or {})
    if analysis_subtype in {"bulk_rnaseq_count_matrix", "singlecell_count_matrix"}:
        return bool(str(options.get("count_matrix_path", "")).strip() and str(options.get("sample_sheet_path", "")).strip())
    if analysis_subtype == "microbiology_taxonomy_table":
        return bool(str(options.get("taxonomy_table_path", "")).strip() or _parse_galaxy_inputs(options.get("galaxy_inputs")).get("taxonomy_table"))
    if analysis_subtype == "biodiversity_assembly_annotation":
        return bool(str(options.get("assembly_fasta_path", "")).strip() or _parse_galaxy_inputs(options.get("galaxy_inputs")).get("assembly_fasta"))
    if analysis_subtype == "imaging_segmentation":
        return bool(str(options.get("image_input_path", "")).strip() or _parse_galaxy_inputs(options.get("galaxy_inputs")).get("image_input"))
    if analysis_subtype == "generic_galaxy_workflow":
        return bool(_parse_galaxy_inputs(options.get("galaxy_inputs")))
    return False


def contract_summary(contract: dict[str, Any]) -> dict[str, Any]:
    return {
        "analysis_subtype": contract.get("analysis_subtype"),
        "scientific_goal": contract.get("scientific_goal"),
        "input_roles": sorted(list((contract.get("input_files") or {}).keys())),
        "expected_output_roles": list(contract.get("expected_output_roles", []) or []),
        "sample_count": contract.get("sample_count"),
        "gene_count": contract.get("gene_count"),
        "gene_identifier_type": contract.get("gene_identifier_type"),
        "conditions": dict(contract.get("conditions", {}) or {}),
        "contrasts": list(contract.get("contrasts", []) or []),
    }


def _parse_galaxy_inputs(value: object) -> dict[str, str]:
    if isinstance(value, dict):
        return {str(key).strip(): str(item).strip() for key, item in value.items() if str(key).strip() and str(item).strip()}
    parsed: dict[str, str] = {}
    for item in list(value or []) if isinstance(value, list) else []:
        text = str(item).strip()
        if "=" not in text:
            continue
        role, path = [part.strip() for part in text.split("=", 1)]
        if role and path:
            parsed[role] = path
    return parsed


def _require_file(value: object, option_name: str, *, fallback: str | None = None) -> str:
    path_text = str(value or fallback or "").strip()
    if not path_text:
        raise ValueError(f"Dynamic Galaxy execution requires '{option_name}'.")
    path = Path(path_text)
    if not path.is_file():
        raise ValueError(f"Input file does not exist for '{option_name}': {path_text}")
    return str(path.resolve())
