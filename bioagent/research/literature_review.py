from __future__ import annotations

from bioagent.models import SourceRecord
from bioagent.research.source_quality import source_evidence_quality


def summarize_sources(topic: str, sources: list[SourceRecord]) -> list[dict[str, str]]:
    summaries: list[dict[str, str]] = []
    for source in sources:
        metadata = dict(source.metadata or {})
        evidence_snippet = str(metadata.get("evidence_snippet", "")).strip()
        abstract = str(metadata.get("abstract", "")).strip()
        support_type = source.evidence_level.replace("_", " ")
        evidence_quality = source_evidence_quality(source)
        distinction = "background" if source.source_tier == "Tier 1" else "supporting context"
        if source.source_type == "preprint":
            distinction = "preprint context"
        if source.database_name and source.source_type == "database":
            distinction = "database evidence"
        if evidence_quality != "resolved":
            distinction = "discovery seed"
        summaries.append(
            {
                "source_id": source.source_id,
                "title": source.title,
                "provider": source.provider or source.database_name or "unknown",
                "support_type": support_type,
                "evidence_quality": evidence_quality,
                "summary": (
                    f"{source.title} contributes {support_type} for '{topic}' through "
                    f"{source.provider or source.database_name or 'the configured evidence layer'}."
                ),
                "distinction": distinction,
                "evidence_snippet": evidence_snippet or abstract or source.notes,
                "limitations": (
                    "source was captured only as preview/seed evidence and does not count as resolved support"
                    if evidence_quality != "resolved"
                    else "preprint evidence should be treated cautiously" if source.source_type == "preprint" else "none recorded"
                ),
            }
        )
    return summaries
