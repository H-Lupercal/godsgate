from __future__ import annotations

from bioagent.models import ClaimRecord, ManuscriptPlan, ManuscriptSectionPlan, ResearchPlan, SourceRecord


def build_manuscript_plan(plan: ResearchPlan, claims: list[ClaimRecord], sources: list[SourceRecord]) -> ManuscriptPlan:
    claim_ids = [claim.claim_id for claim in claims]
    source_ids = [source.source_id for source in sources]
    return ManuscriptPlan(
        title=f"{plan.central_question}: An Online-First Computational Manuscript",
        abstract_claims=claim_ids[:2],
        sections=[
            ManuscriptSectionPlan(
                name="Introduction",
                purpose="Establish the biological or computational context and define the research gap.",
                required_claims=[item.claim_id for item in claims if item.paper_section == "Introduction"],
                required_sources=source_ids[:3],
            ),
            ManuscriptSectionPlan(
                name="Methods",
                purpose="Describe evidence acquisition, source ranking, and pipeline-decision logic.",
                required_claims=[item.claim_id for item in claims if item.paper_section == "Methods"],
                required_sources=source_ids[:3],
                required_pipeline_outputs=["pipeline_decision"],
            ),
            ManuscriptSectionPlan(
                name="Results",
                purpose="Summarize evidence synthesis and any executed pipeline outputs.",
                required_claims=[item.claim_id for item in claims if item.paper_section == "Results"],
                required_figures=["Figure 1", "Table 1"],
            ),
            ManuscriptSectionPlan(
                name="Discussion",
                purpose="Interpret findings conservatively and state limitations.",
                required_claims=[item.claim_id for item in claims if item.paper_section == "Discussion"],
                required_limitations=["online-source availability", "no unsupported claims"],
            ),
            ManuscriptSectionPlan(
                name="Conclusion",
                purpose="Close with the narrowest supported conclusion and practical next steps.",
            ),
        ],
    )
