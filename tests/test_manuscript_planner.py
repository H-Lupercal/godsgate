from __future__ import annotations

import unittest

from bioagent.models import ClaimRecord
from bioagent.research.planning import build_research_plan
from bioagent.research.sources import build_literature_sources
from bioagent.writing.manuscript_plan import build_manuscript_plan


class ManuscriptPlannerTests(unittest.TestCase):
    def test_manuscript_plan_contains_core_sections(self) -> None:
        plan = build_research_plan("tomato root RNA-seq differential expression")
        claims = [
            ClaimRecord(
                claim_id="C-001",
                claim="Topic has literature support.",
                supporting_sources=["S-001"],
                paper_section="Introduction",
            )
        ]
        manuscript = build_manuscript_plan(plan, claims, build_literature_sources(plan.central_question))

        section_names = [section.name for section in manuscript.sections]
        self.assertIn("Introduction", section_names)
        self.assertIn("Methods", section_names)
        self.assertIn("Results", section_names)
        self.assertIn("Discussion", section_names)


if __name__ == "__main__":
    unittest.main()
