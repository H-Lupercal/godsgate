from __future__ import annotations

from bioagent.models import SourceRecord


TIER_WEIGHTS = {
    "peer_reviewed": ("Tier 1", 0.98),
    "database": ("Tier 1", 0.95),
    "journal": ("Tier 1", 0.92),
    "preprint": ("Tier 2", 0.72),
    "repo": ("Tier 2", 0.65),
    "website": ("Tier 3", 0.35),
}


def rank_sources(sources: list[SourceRecord]) -> list[SourceRecord]:
    ranked: list[SourceRecord] = []
    for source in sources:
        tier, score = TIER_WEIGHTS.get(source.source_type, ("Tier 3", 0.3))
        source.source_tier = tier
        source.trust_score = score
        ranked.append(source)
    ranked.sort(key=lambda item: item.trust_score, reverse=True)
    return ranked
