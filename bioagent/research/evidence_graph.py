from __future__ import annotations

from pathlib import Path
import json

from bioagent.models import ClaimRecord, ContradictionRecord, EvidenceGraph, SourceRecord, to_jsonable


def build_contradictions(claims: list[ClaimRecord], sources: list[SourceRecord]) -> list[ContradictionRecord]:
    source_lookup = {source.source_id: source for source in sources}
    contradictions: list[ContradictionRecord] = []
    for claim in claims:
        if not claim.contradicting_sources:
            continue
        supporting_scores = [float(source_lookup[item].trust_score) for item in claim.supporting_sources if item in source_lookup]
        contradicting_scores = [float(source_lookup[item].trust_score) for item in claim.contradicting_sources if item in source_lookup]
        preferred_sources = claim.supporting_sources if sum(supporting_scores) >= sum(contradicting_scores) else claim.contradicting_sources
        contradictions.append(
            ContradictionRecord(
                claim_id=claim.claim_id,
                supporting_sources=list(claim.supporting_sources),
                contradicting_sources=list(claim.contradicting_sources),
                preferred_sources=list(preferred_sources),
                rationale=(
                    "Preferred sources are chosen by higher aggregate trust score while preserving disagreement for review."
                ),
            )
        )
    return contradictions


def build_citation_map(claims: list[ClaimRecord], sources: list[SourceRecord]) -> dict[str, list[str]]:
    valid_ids = {source.source_id for source in sources}
    citation_map: dict[str, list[str]] = {}
    for claim in claims:
        citation_map[claim.claim_id] = [source_id for source_id in claim.supporting_sources if source_id in valid_ids]
    return citation_map


def build_evidence_graph(claims: list[ClaimRecord], sources: list[SourceRecord], sections: list[str] | None = None) -> EvidenceGraph:
    graph = EvidenceGraph()
    seen_nodes: set[str] = set()

    def add_node(node_id: str, node_type: str, **payload) -> None:
        if node_id in seen_nodes:
            return
        seen_nodes.add(node_id)
        graph.nodes.append({"id": node_id, "type": node_type, **payload})

    for source in sources:
        add_node(
            source.source_id,
            "Source",
            title=source.title,
            provider=source.provider,
            database_name=source.database_name,
            trust_score=source.trust_score,
            source_type=source.source_type,
        )
    for claim in claims:
        add_node(claim.claim_id, "Claim", claim=claim.claim, section=claim.paper_section, confidence=claim.confidence)
        for source_id in claim.supporting_sources:
            graph.edges.append({"source": source_id, "target": claim.claim_id, "type": "supports"})
        for source_id in claim.contradicting_sources:
            graph.edges.append({"source": source_id, "target": claim.claim_id, "type": "contradicts"})
        section_id = f"section:{claim.paper_section}"
        add_node(section_id, "PaperSection", name=claim.paper_section)
        graph.edges.append({"source": claim.claim_id, "target": section_id, "type": "appears_in"})
    for section_name in sections or []:
        add_node(f"section:{section_name}", "PaperSection", name=section_name)
    return graph


def write_evidence_artifacts(
    output_dir: str | Path,
    claims: list[ClaimRecord],
    sources: list[SourceRecord],
    *,
    sections: list[str] | None = None,
) -> dict[str, str]:
    evidence_dir = Path(output_dir) / "evidence"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    contradictions = build_contradictions(claims, sources)
    citation_map = build_citation_map(claims, sources)
    graph = build_evidence_graph(claims, sources, sections=sections)

    contradictions_path = evidence_dir / "contradictions.json"
    citation_map_path = evidence_dir / "citation_map.json"
    graph_path = evidence_dir / "evidence_graph.json"
    contradictions_path.write_text(json.dumps(to_jsonable(contradictions), indent=2), encoding="utf-8")
    citation_map_path.write_text(json.dumps(to_jsonable(citation_map), indent=2), encoding="utf-8")
    graph_path.write_text(json.dumps(to_jsonable(graph), indent=2), encoding="utf-8")
    return {
        "contradictions": str(contradictions_path),
        "citation_map": str(citation_map_path),
        "evidence_graph": str(graph_path),
    }
