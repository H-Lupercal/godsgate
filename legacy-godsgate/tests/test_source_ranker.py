from __future__ import annotations

import unittest

from bioagent.models import SourceRecord
from bioagent.research.source_ranker import rank_sources


class SourceRankerTests(unittest.TestCase):
    def test_ranker_prioritizes_tier_one_sources(self) -> None:
        ranked = rank_sources(
            [
                SourceRecord(source_id="S-3", url="https://example.com", title="Blog", source_type="website"),
                SourceRecord(source_id="S-1", url="https://pubmed.ncbi.nlm.nih.gov", title="PubMed", source_type="database"),
                SourceRecord(source_id="S-2", url="https://biorxiv.org", title="Preprint", source_type="preprint"),
            ]
        )

        self.assertEqual(ranked[0].source_id, "S-1")
        self.assertEqual(ranked[0].source_tier, "Tier 1")
        self.assertGreater(ranked[0].trust_score, ranked[-1].trust_score)

    def test_ranker_deprioritizes_off_topic_resolved_sources(self) -> None:
        ranked = rank_sources(
            [
                SourceRecord(
                    source_id="L-offtopic",
                    url="https://example.com/off-topic",
                    title="Off topic but reachable",
                    source_type="paper",
                    trust_score=0.95,
                    metadata={"evidence_quality": "resolved_off_topic"},
                ),
                SourceRecord(
                    source_id="L-relevant",
                    url="https://example.com/relevant",
                    title="Relevant resolved source",
                    source_type="paper",
                    trust_score=0.7,
                    metadata={"evidence_quality": "resolved"},
                ),
            ]
        )

        self.assertEqual(ranked[0].source_id, "L-relevant")
        self.assertLess(ranked[1].trust_score, ranked[0].trust_score)


if __name__ == "__main__":
    unittest.main()
