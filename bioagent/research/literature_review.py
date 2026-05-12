from __future__ import annotations

from bioagent.models import SourceRecord


def summarize_sources(topic: str, sources: list[SourceRecord]) -> list[dict[str, str]]:
    summaries: list[dict[str, str]] = []
    for source in sources:
        summaries.append(
            {
                "source_id": source.source_id,
                "title": source.title,
                "summary": (
                    f"{source.title} is being used as {source.source_type.replace('_', ' ')} context for "
                    f"the question '{topic}'."
                ),
                "distinction": "background" if source.source_tier == "Tier 1" else "supporting context",
            }
        )
    return summaries
