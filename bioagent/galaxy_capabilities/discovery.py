from __future__ import annotations

from typing import Any

from bioagent.galaxy_capabilities.models import GalaxyCapabilityCandidate


SUPPORTED_TOOL_TERMS = {
    "bulk_rnaseq_count_matrix": ("deseq2", "edger", "limma", "voom", "featurecounts", "multiqc", "fastqc"),
    "genome_annotation_prokaryotic": ("bakta", "prokka", "prokaryotic annotation", "bacterial genome annotation"),
    "biodiversity_assembly_qc": ("busco", "assembly qc", "genome completeness"),
}


def discover_galaxy_capabilities(client: Any, analysis_subtype: str) -> list[GalaxyCapabilityCandidate]:
    candidates: list[GalaxyCapabilityCandidate] = []
    for raw in list(client.discover_workflow_candidates(analysis_subtype) or []):
        item = dict(raw or {})
        workflow_id = str(item.get("candidate_id") or item.get("id") or item.get("workflow_id") or "").strip()
        if not workflow_id:
            continue
        candidates.append(
            GalaxyCapabilityCandidate.from_workflow(
                workflow_id=workflow_id,
                name=str(item.get("name") or item.get("description") or workflow_id),
                source=str(item.get("source") or item.get("_godsgate_source") or item.get("selection_mode") or ""),
                owner=str(item.get("owner") or ""),
                input_steps=[dict(step) for step in list(item.get("input_steps", []) or []) if isinstance(step, dict)],
                missing_tools=list(item.get("missing_tools", []) or []),
                published=bool(item.get("published", False)),
                importable=bool(item.get("importable", False)),
                requires_import=bool(item.get("requires_import", False)),
                description=str(item.get("annotation") or item.get("description") or ""),
                metadata=item,
            )
        )
    for raw in list(client.discover_tool_candidates(analysis_subtype) or []):
        item = dict(raw or {})
        tool_id = str(item.get("id") or item.get("tool_id") or "").strip()
        if not tool_id or not _tool_is_plausible_for_subtype(item, analysis_subtype):
            continue
        candidates.append(
            GalaxyCapabilityCandidate.from_tool(
                tool_id=tool_id,
                name=str(item.get("name") or tool_id),
                section=str(item.get("section") or item.get("panel_section_name") or ""),
                description=str(item.get("description") or item.get("help") or ""),
                inputs=_normalize_tool_inputs(item.get("inputs")),
                metadata=item,
            )
        )
    return candidates


def _normalize_tool_inputs(raw_inputs: Any) -> dict[str, Any]:
    """Return Galaxy tool inputs keyed by input name.

    BioBlend can expose ``show_tool(...)["inputs"]`` as either a mapping or a
    list of parameter dictionaries.  The planner expects a mapping so it can
    check whether trusted registry bindings still resemble the live tool form.
    """

    if isinstance(raw_inputs, dict):
        return dict(raw_inputs)
    normalized: dict[str, Any] = {}
    for item in list(raw_inputs or []):
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if name:
            normalized[name] = item
        for nested_key in ("inputs", "cases"):
            nested = item.get(nested_key)
            if nested_key == "cases":
                nested_items = []
                for case in list(nested or []):
                    if isinstance(case, dict):
                        nested_items.extend(list(case.get("inputs", []) or []))
                normalized.update(_normalize_tool_inputs(nested_items))
            else:
                normalized.update(_normalize_tool_inputs(nested))
    return normalized


def _tool_is_plausible_for_subtype(item: dict[str, Any], analysis_subtype: str) -> bool:
    haystack = " ".join(
        str(item.get(key, "")).lower()
        for key in ("id", "tool_id", "name", "section", "panel_section_name", "description", "help")
    )
    terms = SUPPORTED_TOOL_TERMS.get(analysis_subtype, ())
    if not terms:
        return False
    return any(term in haystack for term in terms)
