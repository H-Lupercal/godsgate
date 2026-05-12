from __future__ import annotations

from bioagent.models import ClaimRecord, ManuscriptPlan, ManuscriptSectionPlan, ResearchPlan, SourceRecord


def build_manuscript_plan(plan: ResearchPlan, claims: list[ClaimRecord], sources: list[SourceRecord]) -> ManuscriptPlan:
    claim_ids = [claim.claim_id for claim in claims]
    source_ids = [source.source_id for source in sources]
    claim_sections = {claim.claim_id: claim.paper_section for claim in claims}
    claim_support = {claim.claim_id: list(claim.supporting_sources) for claim in claims}
    return ManuscriptPlan(
        title=f"{plan.central_question}: An Online-First Computational Manuscript",
        abstract_claims=claim_ids[:2],
        sections=[
            ManuscriptSectionPlan(
                name="Introduction",
                purpose="Establish the biological or computational context and define the research gap.",
                required_claims=[item.claim_id for item in claims if item.paper_section == "Introduction"],
                required_sources=source_ids[:3],
                required_evidence=["literature_background", "topic_relevance", "novelty_caution"],
                required_citations=source_ids[:3],
                missing_information=[] if source_ids[:2] else ["More primary literature support is needed."],
            ),
            ManuscriptSectionPlan(
                name="Methods",
                purpose="Describe evidence acquisition, source ranking, and pipeline-decision logic.",
                required_claims=[item.claim_id for item in claims if item.paper_section == "Methods"],
                required_sources=source_ids[:3],
                required_evidence=["database_routing", "retrieval_parameters", "pipeline_decision"],
                required_citations=sorted({item for claim_id, ids in claim_support.items() if claim_sections.get(claim_id) == "Methods" for item in ids}),
                required_pipeline_outputs=["pipeline_decision"],
                missing_information=["Database version details should be included for every connector that contributed evidence."],
            ),
            ManuscriptSectionPlan(
                name="Results",
                purpose="Summarize evidence synthesis and any executed pipeline outputs.",
                required_claims=[item.claim_id for item in claims if item.paper_section == "Results"],
                required_evidence=["ranked_evidence", "tool_outputs", "contradictions"],
                required_citations=sorted({item for claim_id, ids in claim_support.items() if claim_sections.get(claim_id) == "Results" for item in ids}),
                required_figures=["Figure 1", "Table 1"],
                missing_information=["Add stronger quantitative outputs when live tool results are available."],
            ),
            ManuscriptSectionPlan(
                name="Discussion",
                purpose="Interpret findings conservatively and state limitations.",
                required_claims=[item.claim_id for item in claims if item.paper_section == "Discussion"],
                required_evidence=["limitations", "contradictions", "next_steps"],
                required_citations=sorted({item for claim_id, ids in claim_support.items() if claim_sections.get(claim_id) == "Discussion" for item in ids}),
                required_limitations=["online-source availability", "no unsupported claims"],
                missing_information=["Human review is still recommended when contradictory evidence remains."],
            ),
            ManuscriptSectionPlan(
                name="Conclusion",
                purpose="Close with the narrowest supported conclusion and practical next steps.",
                required_evidence=["supported_conclusion", "review_scope"],
                missing_information=["Keep the conclusion narrower than the strongest claim set."],
            ),
        ],
    )
