from __future__ import annotations

import re


LITERATURE_SYNONYMS: dict[str, list[str]] = {
    "antiphage": ["anti-phage", "phage defense", "phage resistance"],
    "anti-phage": ["antiphage", "phage defense"],
    "defense": ["defence"],
    "defence": ["defense"],
    "bacteriophage": ["phage"],
    "phage": ["bacteriophage"],
    "rna-seq": ["transcriptome", "rna sequencing"],
    "transcriptome": ["rna-seq"],
    "knockout": ["knock-out", "deletion mutant"],
}


def expand_facet_queries(
    primary_query: str,
    required_terms: list[str],
    *,
    max_variants: int = 4,
) -> list[str]:
    primary = str(primary_query or "").strip()
    if not primary:
        return []
    limit = max(1, int(max_variants or 1))
    variants: list[str] = [primary]
    variants.extend(_hyphenation_variants(primary))
    variants.extend(_synonym_variants(primary))
    broadened = _broadened_variant(primary)
    if broadened:
        variants.append(broadened)
    return _dedupe_variants(variants)[:limit]


def classify_facet_coverage(
    resolved_count: int,
    blocked_connectors: list[dict],
    *,
    target_resolved: int,
) -> str:
    target = max(1, int(target_resolved or 1))
    if resolved_count >= target:
        return "covered"
    if resolved_count > 0:
        return "sparse"
    if blocked_connectors:
        return "blocked_by_source"
    return "uncovered"


def _hyphenation_variants(query: str) -> list[str]:
    if not re.search(r"\w+-\w+", query):
        return []
    return [re.sub(r"(?<=\w)-(?=\w)", " ", query)]


def _synonym_variants(query: str) -> list[str]:
    variants: list[str] = []
    for match in re.finditer(r"\b[\w-]+\b", query):
        token = match.group(0)
        synonyms = LITERATURE_SYNONYMS.get(token.lower())
        if not synonyms:
            continue
        for synonym in synonyms:
            variant = f"{query[: match.start()]}{synonym}{query[match.end() :]}"
            if not _has_adjacent_duplicate_terms(variant):
                variants.append(variant)
    return variants


def _broadened_variant(query: str) -> str:
    tokens = query.split()
    return " ".join(tokens[:-1]) if len(tokens) >= 3 else ""


def _dedupe_variants(variants: list[str]) -> list[str]:
    seen: set[str] = set()
    deduped: list[str] = []
    for variant in variants:
        normalized = " ".join(str(variant or "").split())
        if not normalized:
            continue
        key = normalized.lower()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(normalized)
    return deduped


def _has_adjacent_duplicate_terms(value: str) -> bool:
    terms = [term.lower() for term in re.findall(r"[A-Za-z0-9]+", value)]
    return any(left == right for left, right in zip(terms, terms[1:]))
