from __future__ import annotations

from bioagent.models import SourceRecord


def source_evidence_quality(source: SourceRecord) -> str:
    metadata = dict(source.metadata or {})
    explicit = str(metadata.get("evidence_quality", "")).strip().lower()
    if explicit in {"resolved", "resolved_off_topic", "preview_only", "seed_placeholder"}:
        return explicit
    if bool(metadata.get("seed_only")):
        return "seed_placeholder"
    resolution_status = str(metadata.get("resolution_status", "")).strip().lower()
    if resolution_status in {"placeholder", "seed_placeholder"}:
        return "seed_placeholder"
    if resolution_status == "resolved_off_topic":
        return "resolved_off_topic"
    if resolution_status == "preview_only":
        return "preview_only"
    retrieval_mode = str(metadata.get("retrieval_mode", "")).strip().lower()
    if retrieval_mode in {"structured_seed", "live_preview"}:
        return "preview_only" if retrieval_mode == "live_preview" else "seed_placeholder"
    return "resolved" if resolution_status == "resolved" else "preview_only"


def source_is_resolved(source: SourceRecord) -> bool:
    return source_evidence_quality(source) == "resolved"


def source_is_unresolved(source: SourceRecord) -> bool:
    return source_evidence_quality(source) != "resolved"


def partition_sources_by_quality(sources: list[SourceRecord]) -> dict[str, list[SourceRecord]]:
    groups = {"resolved": [], "resolved_off_topic": [], "preview_only": [], "seed_placeholder": []}
    for source in sources:
        groups.setdefault(source_evidence_quality(source), []).append(source)
    return groups
