from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
from typing import Any
import csv
import json
import math


def load_bulk_rnaseq_contract(runtime_options: dict[str, object] | None) -> dict[str, object]:
    runtime_options = dict(runtime_options or {})
    count_matrix_path = str(runtime_options.get("count_matrix_path", "")).strip()
    sample_sheet_path = str(runtime_options.get("sample_sheet_path", "")).strip()
    if not count_matrix_path:
        raise ValueError("Bulk RNA-seq analysis requires 'count_matrix_path'.")
    if not sample_sheet_path:
        raise ValueError("Bulk RNA-seq analysis requires 'sample_sheet_path'.")

    count_matrix = Path(count_matrix_path)
    sample_sheet = Path(sample_sheet_path)
    if not count_matrix.is_file():
        raise ValueError(f"Count matrix file does not exist: {count_matrix}")
    if not sample_sheet.is_file():
        raise ValueError(f"Sample sheet file does not exist: {sample_sheet}")

    matrix_rows = _read_table(count_matrix)
    if len(matrix_rows) < 2:
        raise ValueError("Count matrix must contain a header row and at least one gene row.")
    sample_rows = _read_table(sample_sheet)
    if len(sample_rows) < 2:
        raise ValueError("Sample sheet must contain a header row and at least one sample row.")

    matrix_header = matrix_rows[0]
    if len(matrix_header) < 3:
        raise ValueError("Count matrix must include a gene identifier column and at least two sample columns.")
    sample_ids = [item.strip() for item in matrix_header[1:] if item.strip()]
    if len(sample_ids) < 2:
        raise ValueError("Count matrix must include at least two sample columns.")

    gene_rows: list[dict[str, object]] = []
    for raw in matrix_rows[1:]:
        if not raw or not str(raw[0]).strip():
            continue
        gene_id = str(raw[0]).strip()
        counts: dict[str, float] = {}
        for sample_id, value in zip(sample_ids, raw[1:], strict=False):
            counts[sample_id] = _safe_float(value)
        gene_rows.append({"gene_id": gene_id, "counts": counts})
    if not gene_rows:
        raise ValueError("Count matrix does not contain any gene rows.")

    sample_header = [item.strip().lower() for item in sample_rows[0]]
    sample_id_column = _find_column(sample_header, ("sample_id", "sample", "sample name", "sample_name"))
    condition_column = _find_column(sample_header, ("condition", "group", "treatment", "phenotype", "class"))
    if sample_id_column is None:
        raise ValueError("Sample sheet must include a sample_id or sample column.")
    if condition_column is None:
        raise ValueError("Sample sheet must include a condition or group column.")

    samples: list[dict[str, str]] = []
    for raw in sample_rows[1:]:
        if sample_id_column >= len(raw):
            continue
        sample_id = str(raw[sample_id_column]).strip()
        if not sample_id:
            continue
        condition = str(raw[condition_column]).strip() if condition_column < len(raw) else ""
        if not condition:
            raise ValueError(f"Sample '{sample_id}' is missing a condition/group assignment.")
        samples.append({"sample_id": sample_id, "condition": condition})
    if len(samples) < 2:
        raise ValueError("Sample sheet must define at least two samples.")

    sample_lookup = {item["sample_id"]: item for item in samples}
    missing_from_sheet = [sample_id for sample_id in sample_ids if sample_id not in sample_lookup]
    if missing_from_sheet:
        raise ValueError(f"Sample sheet is missing sample metadata for: {', '.join(missing_from_sheet)}")
    missing_from_matrix = [sample_id for sample_id in sample_lookup if sample_id not in sample_ids]
    if missing_from_matrix:
        raise ValueError(f"Count matrix is missing columns for: {', '.join(missing_from_matrix)}")

    condition_members: dict[str, list[str]] = defaultdict(list)
    for sample in samples:
        condition_members[sample["condition"]].append(sample["sample_id"])
    if len(condition_members) < 2:
        raise ValueError("Bulk RNA-seq analysis requires at least two biological conditions.")

    contrasts = _parse_contrasts(runtime_options.get("contrasts"), condition_members)
    condition_summary = {name: sorted(values) for name, values in condition_members.items()}
    return {
        "analysis_subtype": "bulk_rnaseq_count_matrix",
        "count_matrix_path": str(count_matrix.resolve()),
        "sample_sheet_path": str(sample_sheet.resolve()),
        "sample_ids": sample_ids,
        "sample_count": len(sample_ids),
        "gene_count": len(gene_rows),
        "gene_identifier_type": _infer_gene_identifier_type([str(item["gene_id"]) for item in gene_rows[:50]]),
        "samples": [sample_lookup[sample_id] for sample_id in sample_ids],
        "conditions": condition_summary,
        "contrasts": contrasts,
        "matrix_rows": gene_rows,
    }


def analyze_bulk_rnaseq_contract(
    contract: dict[str, object],
    *,
    output_dir: str | Path,
    provenance: dict[str, object] | None = None,
    downloaded_outputs: dict[str, str] | None = None,
) -> dict[str, object]:
    output_root = Path(output_dir)
    analysis_dir = output_root / "analysis"
    figures_dir = analysis_dir / "figures"
    tables_dir = analysis_dir / "tables"
    analysis_dir.mkdir(parents=True, exist_ok=True)
    figures_dir.mkdir(parents=True, exist_ok=True)
    tables_dir.mkdir(parents=True, exist_ok=True)

    normalized_contract = {
        "analysis_subtype": contract.get("analysis_subtype"),
        "count_matrix_path": contract.get("count_matrix_path"),
        "sample_sheet_path": contract.get("sample_sheet_path"),
        "sample_ids": list(contract.get("sample_ids", []) or []),
        "sample_count": int(contract.get("sample_count", 0)),
        "gene_count": int(contract.get("gene_count", 0)),
        "gene_identifier_type": str(contract.get("gene_identifier_type", "unknown")),
        "samples": list(contract.get("samples", []) or []),
        "conditions": dict(contract.get("conditions", {}) or {}),
        "contrasts": list(contract.get("contrasts", []) or []),
    }
    matrix_rows = list(contract.get("matrix_rows", []) or [])

    qc_summary = _load_json_if_present(downloaded_outputs, "qc_summary") or _compute_qc_summary(normalized_contract, matrix_rows)
    differential_expression = _load_json_if_present(downloaded_outputs, "differential_expression") or _compute_differential_expression(normalized_contract, matrix_rows)
    enrichment = _load_json_if_present(downloaded_outputs, "enrichment") or _compute_enrichment(differential_expression)
    contrast_summary = _load_json_if_present(downloaded_outputs, "contrasts") or {"contrasts": list(normalized_contract["contrasts"])}

    methods_provenance = {
        "analysis_subtype": "bulk_rnaseq_count_matrix",
        "input_files": {
            "count_matrix_path": normalized_contract["count_matrix_path"],
            "sample_sheet_path": normalized_contract["sample_sheet_path"],
        },
        "gene_identifier_type": normalized_contract["gene_identifier_type"],
        "sample_count": normalized_contract["sample_count"],
        "gene_count": normalized_contract["gene_count"],
        "conditions": normalized_contract["conditions"],
        "contrasts": contrast_summary.get("contrasts", []),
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
        "analysis_origin": "downloaded_galaxy_outputs" if downloaded_outputs else "local_normalization_from_uploaded_inputs",
        "major_parameters": {
            "contrast_count": len(contrast_summary.get("contrasts", [])),
            "ranking_method": "group_mean_log2_fold_change",
            "enrichment_method": "heuristic_theme_aggregation",
        },
    }

    artifact_paths = {
        "qc_summary": analysis_dir / "qc_summary.json",
        "differential_expression": analysis_dir / "differential_expression.json",
        "enrichment": analysis_dir / "enrichment.json",
        "contrasts": analysis_dir / "contrasts.json",
        "methods_provenance": analysis_dir / "methods_provenance.json",
    }
    artifact_paths["qc_summary"].write_text(json.dumps(qc_summary, indent=2), encoding="utf-8")
    artifact_paths["differential_expression"].write_text(json.dumps(differential_expression, indent=2), encoding="utf-8")
    artifact_paths["enrichment"].write_text(json.dumps(enrichment, indent=2), encoding="utf-8")
    artifact_paths["contrasts"].write_text(json.dumps(contrast_summary, indent=2), encoding="utf-8")
    artifact_paths["methods_provenance"].write_text(json.dumps(methods_provenance, indent=2), encoding="utf-8")

    visual_paths = _write_visual_artifacts(figures_dir, tables_dir, qc_summary, differential_expression, enrichment)
    summary = {
        "analysis_subtype": "bulk_rnaseq_count_matrix",
        "contract": normalized_contract,
        "qc_summary": qc_summary,
        "differential_expression": differential_expression,
        "enrichment": enrichment,
        "methods_provenance": methods_provenance,
        "artifacts": {name: str(path) for name, path in artifact_paths.items()},
        "figures": visual_paths["figures"],
        "tables": visual_paths["tables"],
        "provenance": dict(provenance or {}),
    }
    return summary


def _compute_qc_summary(contract: dict[str, object], matrix_rows: list[dict[str, object]]) -> dict[str, object]:
    sample_ids = list(contract.get("sample_ids", []) or [])
    library_sizes = {sample_id: 0.0 for sample_id in sample_ids}
    detected_genes = {sample_id: 0 for sample_id in sample_ids}
    per_gene_means: list[tuple[str, float]] = []
    per_gene_ranges: list[tuple[str, float]] = []
    for row in matrix_rows:
        counts = dict(row.get("counts", {}) or {})
        values = [float(counts.get(sample_id, 0.0)) for sample_id in sample_ids]
        for sample_id, value in zip(sample_ids, values, strict=False):
            library_sizes[sample_id] += value
            if value > 0:
                detected_genes[sample_id] += 1
        if values:
            per_gene_means.append((str(row.get("gene_id", "")), sum(values) / len(values)))
            per_gene_ranges.append((str(row.get("gene_id", "")), max(values) - min(values)))

    return {
        "sample_count": int(contract.get("sample_count", 0)),
        "gene_count": int(contract.get("gene_count", 0)),
        "condition_summary": dict(contract.get("conditions", {}) or {}),
        "library_sizes": {sample_id: round(value, 3) for sample_id, value in library_sizes.items()},
        "detected_genes_per_sample": detected_genes,
        "top_expressed_genes": [gene_id for gene_id, _ in sorted(per_gene_means, key=lambda item: item[1], reverse=True)[:10]],
        "top_variable_genes": [gene_id for gene_id, _ in sorted(per_gene_ranges, key=lambda item: item[1], reverse=True)[:10]],
    }


def _compute_differential_expression(contract: dict[str, object], matrix_rows: list[dict[str, object]]) -> dict[str, object]:
    conditions = dict(contract.get("conditions", {}) or {})
    contrasts = list(contract.get("contrasts", []) or [])
    contrast_results: list[dict[str, object]] = []
    for contrast in contrasts:
        condition_a = str(contrast.get("condition_a", ""))
        condition_b = str(contrast.get("condition_b", ""))
        samples_a = list(conditions.get(condition_a, []) or [])
        samples_b = list(conditions.get(condition_b, []) or [])
        gene_stats: list[dict[str, object]] = []
        for row in matrix_rows:
            counts = dict(row.get("counts", {}) or {})
            values_a = [float(counts.get(sample_id, 0.0)) for sample_id in samples_a]
            values_b = [float(counts.get(sample_id, 0.0)) for sample_id in samples_b]
            mean_a = sum(values_a) / max(len(values_a), 1)
            mean_b = sum(values_b) / max(len(values_b), 1)
            log2_fold_change = math.log2((mean_b + 1.0) / (mean_a + 1.0))
            variance_a = _variance(values_a, mean_a)
            variance_b = _variance(values_b, mean_b)
            ranking_score = abs(mean_b - mean_a) / math.sqrt((variance_a / max(len(values_a), 1)) + (variance_b / max(len(values_b), 1)) + 1e-9)
            gene_stats.append(
                {
                    "gene_id": str(row.get("gene_id", "")),
                    "mean_condition_a": round(mean_a, 6),
                    "mean_condition_b": round(mean_b, 6),
                    "log2_fold_change": round(log2_fold_change, 6),
                    "ranking_score": round(ranking_score, 6),
                    "direction": "up_in_condition_b" if log2_fold_change >= 0 else "up_in_condition_a",
                }
            )
        ranked = sorted(gene_stats, key=lambda item: (abs(float(item["log2_fold_change"])), float(item["ranking_score"])), reverse=True)
        top_genes = ranked[:25]
        contrast_results.append(
            {
                "contrast_name": str(contrast.get("name", f"{condition_b}_vs_{condition_a}")),
                "condition_a": condition_a,
                "condition_b": condition_b,
                "sample_count_condition_a": len(samples_a),
                "sample_count_condition_b": len(samples_b),
                "top_genes": top_genes,
                "upregulated_gene_count": sum(1 for item in ranked if float(item["log2_fold_change"]) >= 1.0),
                "downregulated_gene_count": sum(1 for item in ranked if float(item["log2_fold_change"]) <= -1.0),
            }
        )
    return {"contrasts": contrast_results}


def _compute_enrichment(differential_expression: dict[str, object]) -> dict[str, object]:
    enrichment_rows: list[dict[str, object]] = []
    for contrast in list(differential_expression.get("contrasts", []) or []):
        top_genes = [str(item.get("gene_id", "")) for item in list(contrast.get("top_genes", []) or [])[:20]]
        themes = _infer_gene_themes(top_genes)
        enrichment_rows.append(
            {
                "contrast_name": contrast.get("contrast_name"),
                "themes": [
                    {"theme": theme, "gene_count": count, "genes": genes}
                    for theme, count, genes in themes
                ],
            }
        )
    return {"contrasts": enrichment_rows}


def _infer_gene_themes(gene_ids: list[str]) -> list[tuple[str, int, list[str]]]:
    theme_patterns = {
        "Transcription factor activity": ("TF", "MYB", "NAC", "WRKY", "ERF", "ARF", "BZIP", "MADS"),
        "Stress response": ("DREB", "HSP", "LEA", "RD", "SOS", "ABI", "CAT", "POD", "SOD"),
        "Hormone signaling": ("AUX", "IAA", "GA", "ABA", "SA", "JAZ", "ETR", "EIN"),
        "Transport and membrane processes": ("ABC", "AQP", "PIP", "SWEET", "NRT", "PHT", "MATE"),
        "Primary metabolism": ("GAP", "DH", "SUC", "INV", "TCA", "ATP", "NAD"),
        "Ribosome and translation": ("RPL", "RPS", "EIF", "RIBO"),
    }
    assignments: dict[str, list[str]] = defaultdict(list)
    for gene_id in gene_ids:
        upper = gene_id.upper()
        matched = False
        for theme, patterns in theme_patterns.items():
            if any(pattern in upper for pattern in patterns):
                assignments[theme].append(gene_id)
                matched = True
        if not matched:
            assignments["Unclassified differential signal"].append(gene_id)
    ranked = sorted(assignments.items(), key=lambda item: (len(item[1]), item[0]), reverse=True)
    return [(theme, len(genes), genes[:8]) for theme, genes in ranked[:5]]


def _write_visual_artifacts(
    figures_dir: Path,
    tables_dir: Path,
    qc_summary: dict[str, object],
    differential_expression: dict[str, object],
    enrichment: dict[str, object],
) -> dict[str, list[str]]:
    qc_figure = figures_dir / "figure_3_bulk_rnaseq_qc.json"
    de_figure = figures_dir / "figure_4_bulk_rnaseq_differential_expression.json"
    qc_figure.write_text(json.dumps(qc_summary, indent=2), encoding="utf-8")
    de_figure.write_text(json.dumps(differential_expression, indent=2), encoding="utf-8")

    de_table = tables_dir / "table_3_bulk_rnaseq_differential_expression.csv"
    with de_table.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["contrast_name", "gene_id", "mean_condition_a", "mean_condition_b", "log2_fold_change", "ranking_score", "direction"],
        )
        writer.writeheader()
        for contrast in list(differential_expression.get("contrasts", []) or []):
            for gene in list(contrast.get("top_genes", []) or [])[:25]:
                writer.writerow(
                    {
                        "contrast_name": contrast.get("contrast_name"),
                        "gene_id": gene.get("gene_id"),
                        "mean_condition_a": gene.get("mean_condition_a"),
                        "mean_condition_b": gene.get("mean_condition_b"),
                        "log2_fold_change": gene.get("log2_fold_change"),
                        "ranking_score": gene.get("ranking_score"),
                        "direction": gene.get("direction"),
                    }
                )

    enrichment_table = tables_dir / "table_4_bulk_rnaseq_enrichment.csv"
    with enrichment_table.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["contrast_name", "theme", "gene_count", "genes"])
        writer.writeheader()
        for contrast in list(enrichment.get("contrasts", []) or []):
            for theme in list(contrast.get("themes", []) or []):
                writer.writerow(
                    {
                        "contrast_name": contrast.get("contrast_name"),
                        "theme": theme.get("theme"),
                        "gene_count": theme.get("gene_count"),
                        "genes": ";".join(theme.get("genes", []) or []),
                    }
                )
    return {"figures": [str(qc_figure), str(de_figure)], "tables": [str(de_table), str(enrichment_table)]}


def _load_json_if_present(downloaded_outputs: dict[str, str] | None, key: str) -> dict[str, object] | None:
    path = Path(str((downloaded_outputs or {}).get(key, "")).strip())
    if not path.is_file():
        return None
    try:
        return dict(json.loads(path.read_text(encoding="utf-8")))
    except Exception:
        return None


def _read_table(path: Path) -> list[list[str]]:
    sample = path.read_text(encoding="utf-8").splitlines()
    dialect = csv.excel_tab if path.suffix.lower() in {".tsv", ".tab"} else csv.excel
    if sample:
        try:
            dialect = csv.Sniffer().sniff("\n".join(sample[:5]), delimiters=",\t;")
        except csv.Error:
            pass
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [row for row in csv.reader(handle, dialect)]


def _find_column(header: list[str], candidates: tuple[str, ...]) -> int | None:
    for index, name in enumerate(header):
        if name in candidates:
            return index
    return None


def _parse_contrasts(value: object, condition_members: dict[str, list[str]]) -> list[dict[str, str]]:
    if value is None or not str(value).strip():
        conditions = sorted(condition_members)
        if len(conditions) < 2:
            raise ValueError("At least two conditions are required to define a contrast.")
        return [{"name": f"{conditions[1]}_vs_{conditions[0]}", "condition_a": conditions[0], "condition_b": conditions[1]}]
    contrasts: list[dict[str, str]] = []
    for item in str(value).split(","):
        spec = item.strip()
        if not spec:
            continue
        if ":" in spec:
            numerator, denominator = [part.strip() for part in spec.split(":", 1)]
        elif "vs" in spec:
            numerator, denominator = [part.strip() for part in spec.split("vs", 1)]
        else:
            raise ValueError(f"Contrast '{spec}' must use 'A:B' or 'A vs B' syntax.")
        if denominator not in condition_members or numerator not in condition_members:
            raise ValueError(f"Contrast '{spec}' references unknown conditions.")
        contrasts.append({"name": f"{numerator}_vs_{denominator}", "condition_a": denominator, "condition_b": numerator})
    if not contrasts:
        raise ValueError("No valid contrasts were provided.")
    return contrasts


def _infer_gene_identifier_type(gene_ids: list[str]) -> str:
    if not gene_ids:
        return "unknown"
    counts = Counter()
    for gene_id in gene_ids:
        upper = gene_id.upper()
        if upper.startswith("ENSG") or upper.startswith("ENSMUSG") or upper.startswith("ENSGALG"):
            counts["ensembl_gene"] += 1
        elif upper.startswith("AT") and any(char.isdigit() for char in upper):
            counts["plant_locus"] += 1
        elif "_" in gene_id:
            counts["symbol_with_family"] += 1
        else:
            counts["gene_symbol"] += 1
    return counts.most_common(1)[0][0]


def _safe_float(value: object) -> float:
    try:
        return float(str(value).strip() or "0")
    except Exception:
        return 0.0


def _variance(values: list[float], mean_value: float) -> float:
    if len(values) <= 1:
        return 0.0
    return sum((value - mean_value) ** 2 for value in values) / (len(values) - 1)
