from __future__ import annotations

from typing import Any

from protein_function_agent.models.schemas import (
    ClosestKnownMatch,
    Evidence,
    Hypothesis,
    ResolvedEntity,
    new_uuid,
)
from protein_function_agent.utils.labels import (
    canonical_protein_name,
    classify_domain_feature,
    clean_label,
    clean_sentence,
    functional_signature,
)


class HypothesisService:
    def generate(
        self,
        *,
        resolved_entity: ResolvedEntity,
        evidence: list[Evidence],
        closest_match: ClosestKnownMatch,
    ) -> list[Hypothesis]:
        hypotheses: list[Hypothesis] = []
        hypotheses.extend(_family_hypotheses(evidence, closest_match))
        hypotheses.extend(_mechanistic_hypotheses(resolved_entity, evidence, closest_match))
        hypotheses.extend(_organism_role_hypotheses(resolved_entity, evidence, closest_match))
        if not hypotheses and closest_match.id:
            hypotheses.append(
                Hypothesis(
                    hypothesis_id=new_uuid(),
                    label=f"Closest available match is {closest_match.name or closest_match.id}",
                    kind="family",
                    description=closest_match.summary,
                    supporting_evidence_ids=[],
                    closest_known_match=closest_match,
                )
            )
        return _apply_contradictions(_merge_hypotheses(hypotheses), evidence)


def determine_closest_match(
    *,
    resolved_entity: ResolvedEntity,
    evidence: list[Evidence],
) -> ClosestKnownMatch:
    hits = sorted(
        [item for item in evidence if item.entity_type == "sequence_hit"],
        key=lambda item: (
            float(item.content.get("rank", 999)),
            float(item.content.get("e_value", item.content.get("evalue", 999)) or 999),
        ),
    )
    if hits:
        hit = hits[0].content
        summary = _hit_summary(hit)
        return ClosestKnownMatch(
            name=canonical_protein_name(hit.get("name") or hit.get("raw_title") or hit.get("id")),
            id=hit.get("accession") or hit.get("id"),
            summary=summary,
            reason="top-ranked homology hit",
        )
    if resolved_entity.name or resolved_entity.primary_id:
        summary = f"Resolved input entity from {resolved_entity.source or 'input'}."
        return ClosestKnownMatch(
            name=resolved_entity.name,
            id=resolved_entity.primary_id,
            summary=summary,
            reason="resolved input entity",
        )
    return ClosestKnownMatch(name=None, id=None, summary="No known match was retrieved.", reason=None)


def _family_hypotheses(evidence: list[Evidence], closest_match: ClosestKnownMatch) -> list[Hypothesis]:
    hypotheses: list[Hypothesis] = []
    hits = [item for item in evidence if item.entity_type == "sequence_hit"]
    for hit_evidence in sorted(hits, key=lambda item: float(item.content.get("rank", 999)))[:3]:
        hit = hit_evidence.content
        name = _short_name(hit.get("name") or hit.get("raw_title") or hit.get("id") or "known protein")
        organism = hit.get("organism")
        organism_text = f" from {organism}" if organism else ""
        hypotheses.append(
            Hypothesis(
                hypothesis_id=new_uuid(),
                label=f"Similar to {name}",
                kind="family",
                description=f"{_hit_summary(hit)} This is a similarity or family assignment{organism_text}, not a direct mechanistic-function claim.",
                supporting_evidence_ids=[hit_evidence.evidence_id],
                closest_known_match=closest_match,
            )
        )
    core_domains = _core_domains(evidence)
    if not hypotheses and core_domains:
        domain = core_domains[0].content
        name = canonical_protein_name(domain.get("name") or domain.get("id") or "detected protein domain")
        hypotheses.append(
            Hypothesis(
                hypothesis_id=new_uuid(),
                label=f"Member of the {name} domain/family",
                kind="family",
                description=f"Domain evidence identified {name}, supporting family-level assignment.",
                supporting_evidence_ids=[core_domains[0].evidence_id],
                closest_known_match=closest_match,
            )
        )
    return hypotheses


def _mechanistic_hypotheses(
    resolved_entity: ResolvedEntity,
    evidence: list[Evidence],
    closest_match: ClosestKnownMatch,
) -> list[Hypothesis]:
    hypotheses: list[Hypothesis] = []
    annotations = [item for item in evidence if item.entity_type == "annotation"]
    top_hit_id = _top_hit_evidence_id(evidence)
    core_domain_ids = [item.evidence_id for item in _core_domains(evidence)[:2]]
    for annotation in annotations[:3]:
        content = annotation.content
        label = _synthesize_mechanistic_label(content, _core_domains(evidence))
        if not label:
            continue
        support = _dedupe([annotation.evidence_id] + ([top_hit_id] if top_hit_id else []) + core_domain_ids)
        hypotheses.append(
            Hypothesis(
                hypothesis_id=new_uuid(),
                label=label,
                kind="mechanistic_function",
                description=_mechanistic_description(content),
                supporting_evidence_ids=support,
                closest_known_match=closest_match,
            )
        )
    if not hypotheses:
        hypotheses.extend(_hit_based_mechanistic_hypotheses(resolved_entity, evidence, closest_match))
    if not hypotheses:
        core_domains = _core_domains(evidence)
        if not core_domains:
            return hypotheses
        domain = core_domains[0]
        name = canonical_protein_name(domain.content.get("name") or domain.content.get("description") or domain.content.get("id"))
        hypotheses.append(
            Hypothesis(
                hypothesis_id=new_uuid(),
                label=_domain_mechanism_label(name),
                kind="mechanistic_function",
                description=(
                    f"Core domain evidence supports a {name}-associated mechanism, but no curated "
                    "annotation was available to sharpen the function."
                ),
                supporting_evidence_ids=_dedupe(([top_hit_id] if top_hit_id else []) + [domain.evidence_id]),
                closest_known_match=closest_match,
            )
        )
    return hypotheses


def _organism_role_hypotheses(
    resolved_entity: ResolvedEntity,
    evidence: list[Evidence],
    closest_match: ClosestKnownMatch,
) -> list[Hypothesis]:
    hypotheses: list[Hypothesis] = []
    annotations = [item for item in evidence if item.entity_type == "annotation"]
    top_hit_id = _top_hit_evidence_id(evidence)
    for annotation in annotations[:2]:
        content = annotation.content
        label = _synthesize_role_label(content)
        if not label:
            continue
        organism = resolved_entity.organism or content.get("organism") or "the source organism"
        hypotheses.append(
            Hypothesis(
                hypothesis_id=new_uuid(),
                label=label,
                kind="organism_role",
                description=f"Curated context from matched entities supports this organism-level role in {organism}.",
                supporting_evidence_ids=_dedupe([annotation.evidence_id] + ([top_hit_id] if top_hit_id else [])),
                closest_known_match=closest_match,
            )
        )
    for domain in _core_domains(evidence)[:1]:
        pathways = domain.content.get("pathways") or []
        if pathways:
            pathway_name = _pathway_name(pathways[0])
            hypotheses.append(
                Hypothesis(
                    hypothesis_id=new_uuid(),
                    label=f"Likely participates in {pathway_name}",
                    kind="organism_role",
                    description=f"Domain-level pathway cross-reference supports a role in {pathway_name}.",
                    supporting_evidence_ids=[domain.evidence_id],
                    closest_known_match=closest_match,
                )
            )
    return hypotheses


def _merge_hypotheses(hypotheses: list[Hypothesis]) -> list[Hypothesis]:
    grouped: dict[tuple[str, str], Hypothesis] = {}
    for hypothesis in hypotheses:
        key = (hypothesis.kind, hypothesis.label.lower())
        if key not in grouped:
            grouped[key] = hypothesis
            continue
        existing = grouped[key]
        existing.supporting_evidence_ids = _dedupe(existing.supporting_evidence_ids + hypothesis.supporting_evidence_ids)
        existing.contradicting_evidence_ids = _dedupe(
            existing.contradicting_evidence_ids + hypothesis.contradicting_evidence_ids
        )
    return list(grouped.values())


def _apply_contradictions(hypotheses: list[Hypothesis], evidence: list[Evidence]) -> list[Hypothesis]:
    strong_hits = _strong_sequence_hits(evidence)
    if len({_hit_signature(item) for item in strong_hits if _hit_signature(item)}) < 2:
        return hypotheses
    evidence_by_id = {item.evidence_id: item for item in evidence}
    for hypothesis in hypotheses:
        hypothesis_signatures = {functional_signature(hypothesis.label)}
        if hypothesis.closest_known_match:
            hypothesis_signatures.add(functional_signature(hypothesis.closest_known_match.name))
        for evidence_id in hypothesis.supporting_evidence_ids:
            supporting = evidence_by_id.get(evidence_id)
            if supporting is None:
                continue
            hypothesis_signatures.add(
                functional_signature(
                    supporting.content.get("name")
                    or supporting.content.get("raw_title")
                    or supporting.content.get("function_comments")
                )
            )
        hypothesis_signatures = {signature for signature in hypothesis_signatures if signature}
        if not hypothesis_signatures:
            continue
        supporting = set(hypothesis.supporting_evidence_ids)
        contradictions: list[str] = []
        for hit in strong_hits:
            hit_signature = _hit_signature(hit)
            if not hit_signature or hit_signature in hypothesis_signatures:
                continue
            if hit.evidence_id in supporting:
                continue
            contradictions.append(hit.evidence_id)
        hypothesis.contradicting_evidence_ids = _dedupe(hypothesis.contradicting_evidence_ids + contradictions)
    return hypotheses


def _hit_summary(hit: dict[str, Any]) -> str:
    bits = []
    identity = hit.get("identity", hit.get("identity_percent"))
    coverage = hit.get("coverage")
    if identity is not None:
        bits.append(f"{identity}% identity")
    if coverage is not None:
        bits.append(f"{coverage}% query coverage")
    elif hit.get("query_coverage") is not None:
        bits.append(f"{round(float(hit['query_coverage']) * 100, 1)}% query coverage")
    evalue = hit.get("e_value", hit.get("evalue"))
    if evalue is not None:
        bits.append(f"E-value {evalue}")
    prefix = f"Top hit {hit.get('accession') or hit.get('id') or ''}".strip()
    name = canonical_protein_name(hit.get("name") or hit.get("raw_title") or "")
    organism = hit.get("organism")
    if organism:
        name = f"{name} [{organism}]"
    return f"{prefix}: {name}. " + ", ".join(bits) if bits else f"{prefix}: {name}."


def _short_name(name: str) -> str:
    return canonical_protein_name(name, max_length=140)


def _first_go_function(go_terms: list[dict[str, Any]]) -> str | None:
    for term in go_terms:
        value = term.get("term")
        if isinstance(value, str) and value.startswith("F:"):
            return value[2:]
    return None


def _all_text(content: dict[str, Any], domains: list[Evidence] | None = None) -> str:
    pieces: list[str] = [
        str(content.get("name") or ""),
        " ".join(str(item) for item in content.get("function_comments", []) or []),
        " ".join(str(item) for item in content.get("keywords", []) or []),
    ]
    for term in content.get("go_terms", []) or []:
        pieces.append(str(term.get("term") or ""))
    for domain in domains or []:
        pieces.extend(
            str(domain.content.get(key) or "")
            for key in ("name", "description", "id")
        )
    return " ".join(pieces).lower()


def _synthesize_mechanistic_label(content: dict[str, Any], domains: list[Evidence]) -> str | None:
    blob = _all_text(content, domains)
    if "insulin" in blob or ("glucose" in blob and "hormone" in blob):
        return "Secreted peptide hormone that activates insulin receptor signaling"
    if "hemoglobin" in blob or "haemoglobin" in blob or "oxygen transport" in blob or "heme binding" in blob:
        return "Oxygen-binding heme protein that transports respiratory gases"
    if (
        "green fluorescent" in blob
        or "fluorescent protein" in blob
        or " gfp" in f" {blob}"
        or "chromophore" in blob
    ):
        return "Fluorescent beta-barrel protein that forms an intrinsic chromophore"
    if "tp53" in blob or "p53" in blob or "tumor suppressor" in blob:
        return "DNA-binding transcription factor that regulates stress-response and cell-cycle genes"
    if "ras" in blob or "gtpase" in blob or "gtp binding" in blob or "gtp-binding" in blob:
        return "Small GTPase that cycles between GDP- and GTP-bound signaling states"
    if "transcription factor" in blob or "dna-binding" in blob or "dna binding" in blob:
        return "DNA-binding transcription factor that regulates gene expression"
    if "kinase" in blob:
        return "Protein kinase that transfers phosphate groups in signaling pathways"
    if "phosphatase" in blob:
        return "Protein phosphatase that removes phosphate groups from substrates"
    if "protease" in blob or "peptidase" in blob:
        return "Protease that cleaves peptide bonds in target proteins"
    if "helicase" in blob:
        return "ATP-dependent helicase that unwinds nucleic acid duplexes"
    if "polymerase" in blob:
        return "Polymerase that catalyzes nucleic acid synthesis"
    if "transporter" in blob or "transport" in blob:
        return "Transport protein that moves substrates across membranes or compartments"
    if "receptor" in blob:
        return "Receptor protein that mediates ligand-dependent signaling"
    if "blood glucose" in blob or "glucose homeostasis" in blob:
        return "Hormone signaling protein that regulates blood glucose concentration"
    go_function = _first_go_function(content.get("go_terms") or [])
    if go_function:
        return _go_mechanism_label(go_function)
    first_comment = clean_sentence((content.get("function_comments") or [""])[0])
    if _looks_functional(first_comment):
        return f"Mediates annotated activity: {first_comment.rstrip('.')}"
    return None


def _mechanistic_description(content: dict[str, Any]) -> str:
    function_texts = content.get("function_comments") or []
    go_function = _first_go_function(content.get("go_terms") or [])
    pieces: list[str] = []
    if function_texts:
        pieces.append(f"Curated function annotation: {clean_sentence(function_texts[0])}")
    if go_function:
        pieces.append(f"GO molecular function support: {clean_label(go_function, strip_organism=False)}.")
    if not pieces:
        pieces.append("Curated annotation supports this mechanistic interpretation.")
    return " ".join(pieces)


def _go_mechanism_label(go_function: str) -> str:
    function = clean_label(go_function, strip_organism=False)
    lower = function.lower()
    if lower.endswith(" binding"):
        target = function[: -len(" binding")].strip()
        return f"Binds {target} as part of its molecular activity"
    if lower.endswith(" activity"):
        return f"Catalyzes or mediates {function}"
    return f"Performs {function}"


def _domain_mechanism_label(name: str) -> str:
    lower = name.lower()
    if "p-loop" in lower or "gtpase" in lower or "atpase" in lower:
        return "Nucleotide-binding protein with NTP hydrolysis-associated activity"
    if "kinase" in lower:
        return "Protein kinase-like enzyme activity"
    if "green fluorescent" in lower or "fluorescent" in lower or "chromophore" in lower or lower == "gfp":
        return "Fluorescent beta-barrel protein that forms an intrinsic chromophore"
    if "binding" in lower:
        return f"{name}-mediated binding activity"
    return f"{name}-associated molecular activity"


def _synthesize_role_label(content: dict[str, Any]) -> str | None:
    blob = _all_text(content)
    if "insulin" in blob or "blood glucose" in blob or "glucose homeostasis" in blob:
        return "Regulates glucose homeostasis and endocrine metabolic signaling"
    if "hemoglobin" in blob or "oxygen transport" in blob:
        return "Enables oxygen transport in blood"
    if "tp53" in blob or "p53" in blob or "tumor suppressor" in blob:
        return "Suppresses tumor formation through DNA-damage response and cell-cycle control"
    for term in _role_terms(content):
        normalized = clean_label(term, strip_organism=False)
        if normalized:
            return f"Participates in {normalized}"
    return None


def _looks_functional(text: str) -> bool:
    lower = text.lower()
    return any(
        token in lower
        for token in (
            "bind",
            "cataly",
            "regulat",
            "transport",
            "activate",
            "inhibit",
            "cleav",
            "signal",
            "decrease",
            "increase",
        )
    )


def _role_terms(content: dict[str, Any]) -> list[str]:
    terms: list[str] = []
    for keyword in content.get("keywords", []) or []:
        lower = str(keyword).lower()
        if any(marker in lower for marker in ("pathway", "transport", "metabolism", "virulence", "immune", "replication")):
            terms.append(str(keyword))
    for term in content.get("go_terms", []) or []:
        value = term.get("term")
        if isinstance(value, str) and value.startswith("P:"):
            terms.append(value[2:])
    return _dedupe(terms)


def _top_hit_evidence_id(evidence: list[Evidence]) -> str | None:
    hits = sorted(
        [item for item in evidence if item.entity_type == "sequence_hit"],
        key=lambda item: float(item.content.get("rank", 999)),
    )
    return hits[0].evidence_id if hits else None


def _strong_sequence_hits(evidence: list[Evidence]) -> list[Evidence]:
    hits = sorted(
        [item for item in evidence if item.entity_type == "sequence_hit"],
        key=lambda item: float(item.content.get("rank", 999)),
    )
    strong: list[Evidence] = []
    for hit in hits[:5]:
        identity = _float_value(hit.content.get("identity", hit.content.get("identity_percent")))
        coverage = _float_value(hit.content.get("coverage"))
        if coverage is None and hit.content.get("query_coverage") is not None:
            coverage = _float_value(hit.content.get("query_coverage")) or 0.0
            coverage *= 100.0 if coverage <= 1.0 else 1.0
        alignment_length = _float_value(hit.content.get("alignment_length")) or 0.0
        evalue = _float_value(hit.content.get("e_value", hit.content.get("evalue")))
        rank = int(hit.content.get("rank", 999) or 999)
        if rank <= 3 and (
            (identity is not None and identity >= 45.0 and coverage is not None and coverage >= 50.0)
            or (identity is not None and identity >= 60.0 and alignment_length >= 40.0)
            or (evalue is not None and evalue <= 1e-8)
        ):
            strong.append(hit)
    return strong


def _hit_based_mechanistic_hypotheses(
    resolved_entity: ResolvedEntity,
    evidence: list[Evidence],
    closest_match: ClosestKnownMatch,
) -> list[Hypothesis]:
    hypotheses: list[Hypothesis] = []
    for hit in _strong_sequence_hits(evidence)[:2]:
        pseudo_content = {
            "name": hit.content.get("name") or hit.content.get("raw_title"),
            "function_comments": [f"Strong homology to {hit.content.get('name') or hit.content.get('accession') or 'matched protein'}."],
            "keywords": [hit.content.get("name") or ""],
            "go_terms": [],
        }
        label = _synthesize_mechanistic_label(pseudo_content, _core_domains(evidence))
        if not label:
            continue
        fragment_text = " from a partial sequence match" if resolved_entity.is_partial else ""
        hypotheses.append(
            Hypothesis(
                hypothesis_id=new_uuid(),
                label=label,
                kind="mechanistic_function",
                description=(
                    f"Strong sequence homology{fragment_text} to "
                    f"{canonical_protein_name(hit.content.get('name') or hit.content.get('raw_title') or hit.content.get('id'))} "
                    "supports this mechanistic interpretation, even though curated annotation was limited."
                ),
                supporting_evidence_ids=_dedupe([hit.evidence_id] + [item.evidence_id for item in _core_domains(evidence)[:1]]),
                closest_known_match=closest_match,
            )
        )
    return hypotheses


def _hit_signature(evidence: Evidence) -> str:
    return functional_signature(
        evidence.content.get("name")
        or evidence.content.get("raw_title")
        or evidence.content.get("accession")
        or evidence.content.get("id")
    )


def _float_value(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _core_domains(evidence: list[Evidence]) -> list[Evidence]:
    domains: list[Evidence] = []
    for item in evidence:
        if item.entity_type != "domain":
            continue
        item.content["evidence_class"] = classify_domain_feature(item.content)
        if item.content["evidence_class"] == "core_functional_domain":
            domains.append(item)
    return domains


def _pathway_name(pathway: Any) -> str:
    if isinstance(pathway, dict):
        return str(pathway.get("name") or pathway.get("id") or pathway)
    return str(pathway)


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        result.append(item)
    return result
