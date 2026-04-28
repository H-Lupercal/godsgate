from __future__ import annotations

from collections import Counter
import re

from bioagent.models import BlastHit


STOPWORDS = {
    "protein", "putative", "hypothetical", "predicted", "fragment", "isoform", "partial",
    "family", "domain", "like", "subunit", "chain", "containing",
}


def classify_hit(hit: BlastHit) -> str:
    if hit.identity >= 80 and hit.coverage >= 85:
        return "near-identical homolog"
    if hit.identity >= 60 and hit.coverage >= 70:
        return "close homolog"
    if hit.identity >= 35 and hit.coverage >= 50:
        return "distant homolog"
    return "weak homolog"


def analyze_hits(hits: list[BlastHit]) -> dict[str, object]:
    ranked_hits = sorted(hits, key=lambda item: (item.evalue, -item.bitscore))
    keyword_counts: Counter[str] = Counter()
    organism_counts: Counter[str] = Counter()
    classifications: Counter[str] = Counter()
    go_terms: set[str] = set()

    for hit in ranked_hits[:10]:
        hit.classification = classify_hit(hit)
        classifications[hit.classification] += 1
        organism_counts[hit.organism] += 1
        for token in _tokenize(hit.description):
            keyword_counts[token] += 1
        go_terms.update(re.findall(r"GO:\d{7}", hit.description))

    return {
        "ranked_hits": ranked_hits,
        "consensus_terms": [term for term, _ in keyword_counts.most_common(8)],
        "organism_distribution": organism_counts.most_common(5),
        "classification_counts": dict(classifications),
        "go_terms": sorted(go_terms),
    }


def _tokenize(description: str) -> list[str]:
    words = re.findall(r"[A-Za-z][A-Za-z-]{2,}", description.lower())
    return [word for word in words if word not in STOPWORDS]

