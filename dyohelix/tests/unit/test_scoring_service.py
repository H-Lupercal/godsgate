import unittest

from protein_function_agent.models.schemas import Evidence, Hypothesis, ResolvedEntity, now_utc
from protein_function_agent.services.scoring_service import ScoringService


class ScoringServiceTests(unittest.TestCase):
    def test_strong_similarity_scores_high_for_family(self) -> None:
        evidence = Evidence(
            evidence_id="e1",
            source_type="tool",
            source_name="NCBI BLAST",
            retrieved_at=now_utc(),
            entity_type="sequence_hit",
            content={
                "identity_percent": 96.0,
                "query_coverage": 0.97,
                "evalue": 1e-60,
                "bitscore": 390.0,
            },
            relevance_score=1.0,
            provenance={"tool": "run_homology_search"},
        )
        hypothesis = Hypothesis(
            hypothesis_id="h1",
            label="Similar to known enzyme",
            kind="family",
            description="strong hit",
            supporting_evidence_ids=["e1"],
        )
        resolved = ResolvedEntity(
            type="sequence_fragment",
            primary_id="sample",
            organism=None,
            symbol=None,
            sequence_type="protein",
            coding_status="coding",
            protein_sequence="M" * 100,
            nucleotide_sequence=None,
            is_partial=False,
            resolution_confidence=0.7,
        )

        scored = ScoringService().score([hypothesis], evidence=[evidence], resolved_entity=resolved, threshold=0.8)

        self.assertGreaterEqual(scored[0].confidence, 0.8)
        self.assertEqual(scored[0].status, "accepted")


if __name__ == "__main__":
    unittest.main()

