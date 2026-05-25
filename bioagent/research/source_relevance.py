from __future__ import annotations

import re

from bioagent.models import SourceRecord
from bioagent.research.source_quality import source_evidence_quality


STOPWORDS = {
    "a",
    "an",
    "against",
    "and",
    "are",
    "as",
    "available",
    "backed",
    "be",
    "block",
    "broad",
    "by",
    "candidate",
    "cited",
    "check",
    "compare",
    "comparing",
    "computational",
    "configured",
    "conserved",
    "current",
    "database",
    "databases",
    "data",
    "determine",
    "does",
    "evidence",
    "executable",
    "explicitly",
    "final",
    "find",
    "for",
    "from",
    "generate",
    "generic",
    "guidance",
    "homology",
    "human",
    "identify",
    "if",
    "in",
    "information",
    "is",
    "level",
    "list",
    "literature",
    "manuscript",
    "mark",
    "methods",
    "mini",
    "missing",
    "must",
    "no",
    "notes",
    "novel",
    "of",
    "online",
    "only",
    "over",
    "paper",
    "pathway",
    "pipeline",
    "placeholder",
    "prioritizing",
    "produce",
    "provided",
    "public",
    "real",
    "readiness",
    "ready",
    "require",
    "required",
    "report",
    "research",
    "resolved",
    "routed",
    "retrieve",
    "run",
    "search",
    "section",
    "sequence",
    "smoke",
    "source",
    "sources",
    "style",
    "such",
    "summarize",
    "template",
    "test",
    "text",
    "the",
    "this",
    "tiny",
    "to",
    "treated",
    "unrelated",
    "unsupported",
    "untreated",
    "using",
    "verifiable",
    "whether",
    "with",
    "write",
}


def score_source_relevance(query: str, source: SourceRecord) -> float:
    """Score whether a reachable source is actually about the user's topic."""
    query_tokens = _important_tokens(query)
    if not query_tokens:
        return 0.0
    text_tokens = _important_tokens(
        " ".join(
            _relevance_fields(query, source)
        )
    )
    if not text_tokens:
        return 0.0
    matched = query_tokens & text_tokens
    core_query_tokens = {token for token in query_tokens if _is_core_token(token)}
    core_match_bonus = 0.0
    if core_query_tokens:
        core_match_bonus = len(core_query_tokens & text_tokens) / len(core_query_tokens) * 0.3
    return round(min(1.0, (len(matched) / len(query_tokens)) + core_match_bonus), 4)


def apply_source_relevance(query: str, sources: list[SourceRecord], *, threshold: float = 0.2) -> list[SourceRecord]:
    for source in sources:
        scoring_query = str((source.metadata or {}).get("relevance_query") or query)
        score = score_source_relevance(scoring_query, source)
        source.metadata["topic_relevance_score"] = score
        source.metadata["topic_relevance_query"] = scoring_query
        if _looks_like_search_wrapper(source):
            source.metadata["topic_relevance_status"] = "search_wrapper"
            if source_evidence_quality(source) == "resolved":
                source.metadata["evidence_quality"] = "seed_placeholder"
                source.metadata["resolution_status"] = "placeholder"
            continue
        if score < threshold and source_evidence_quality(source) == "resolved":
            source.metadata["topic_relevance_status"] = "off_topic"
            source.metadata["evidence_quality"] = "resolved_off_topic"
            source.metadata["resolution_status"] = "resolved_off_topic"
        else:
            source.metadata["topic_relevance_status"] = "relevant" if score >= threshold else "unscored_unresolved"
    return sources


def _relevance_fields(query: str, source: SourceRecord) -> list[str]:
    metadata = dict(source.metadata or {})
    raw_fields = [
        source.title,
        source.notes,
        str(metadata.get("abstract", "")),
        str(metadata.get("evidence_snippet", "")),
        " ".join(source.accessions),
        str(metadata.get("doi", "")),
        str(metadata.get("pmid", "")),
    ]
    return [_remove_query_echo(query, field) for field in raw_fields]


def _remove_query_echo(query: str, value: str) -> str:
    normalized_value = " ".join(str(value or "").split())
    if not normalized_value:
        return ""
    lowered_value = normalized_value.lower()
    lowered_query = " ".join(query.lower().split())
    generated_phrases = (
        "resolved record for",
        "search for",
        "lookup for",
        "included as a literature discovery surface for",
        "contributes paper evidence and citation metadata",
        "contributes preprint evidence and citation metadata",
        "contributes website evidence and citation metadata",
    )
    if lowered_query and lowered_query in lowered_value:
        return ""
    if any(phrase in lowered_value for phrase in generated_phrases):
        return ""
    return normalized_value


def _important_tokens(value: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-zA-Z0-9]+", value.lower())
        if len(token) >= 3 and token not in STOPWORDS
    }


def _is_core_token(token: str) -> bool:
    return token.isupper() or any(char.isdigit() for char in token) or len(token) <= 6


def _looks_like_search_wrapper(source: SourceRecord) -> bool:
    title = source.title.lower()
    if " search for " not in title and " lookup for " not in title:
        return False
    metadata = dict(source.metadata or {})
    return not (
        source.accessions
        or metadata.get("doi")
        or metadata.get("pmid")
        or metadata.get("version")
        or metadata.get("record_id")
    )
