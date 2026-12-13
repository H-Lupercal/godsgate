from __future__ import annotations

from bioagent.models import SourceRecord
from bioagent.research.source_quality import source_evidence_quality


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
        base_score = score
        db_name = (source.database_name or "").lower()
        if source.evidence_level == "curated":
            base_score += 0.04
        elif source.evidence_level == "experimental":
            base_score += 0.02
        elif source.evidence_level == "inferred":
            base_score -= 0.02
        elif source.evidence_level == "predicted":
            base_score -= 0.05
        if "swiss-prot" in db_name:
            base_score += 0.03
        if db_name in {"reactome", "kegg"}:
            base_score += 0.02 if source.evidence_level == "curated" else -0.01
        if db_name == "refseq":
            base_score += 0.03
        if db_name == "genbank":
            base_score += 0.01
        if db_name == "ena":
            base_score -= 0.03
        if db_name == "ddbj":
            base_score -= 0.04
        if db_name == "string":
            base_score -= 0.03
        if db_name == "biogrid":
            base_score += 0.03
        if db_name == "orthodb":
            base_score += 0.02
        if db_name == "eggnog":
            base_score -= 0.01
        if db_name == "oma":
            base_score -= 0.03
        if db_name == "brenda":
            base_score += 0.03
        if db_name == "biocyc":
            base_score -= 0.02
        if db_name == "cazy":
            base_score += 0.025
        if db_name == "merops":
            base_score += 0.025
        if db_name == "prosite":
            base_score += 0.01
        if db_name == "smart":
            base_score -= 0.01
        if db_name == "tigrfams":
            base_score -= 0.03
        if db_name == "panther":
            base_score -= 0.01
        if db_name == "cath":
            base_score += 0.01
        if db_name == "scop":
            base_score -= 0.02
        if db_name == "superfamily":
            base_score -= 0.03
        if db_name == "ucsc genome browser":
            base_score -= 0.01
        evidence_quality = source_evidence_quality(source)
        source.metadata["evidence_quality"] = evidence_quality
        if evidence_quality == "preview_only":
            base_score -= 0.22
        elif evidence_quality == "seed_placeholder":
            base_score -= 0.35
        elif evidence_quality == "resolved_off_topic":
            base_score -= 0.5
        adjusted_score = min(base_score, 0.99)
        if evidence_quality in {"preview_only", "seed_placeholder", "resolved_off_topic"}:
            source.trust_score = max(0.0, adjusted_score)
        else:
            source.trust_score = max(source.trust_score, adjusted_score)
        ranked.append(source)
    ranked.sort(key=lambda item: item.trust_score, reverse=True)
    return ranked
