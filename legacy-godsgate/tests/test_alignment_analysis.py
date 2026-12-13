from __future__ import annotations

import unittest

from bioagent.pipeline.alignment_analysis import summarize_alignment_output


class AlignmentAnalysisTests(unittest.TestCase):
    def test_alignment_summary_computes_mean_identity(self) -> None:
        alignment = ">query\nMKTAA\n>hit1\nMK-TA\n>hit2\nMKTTA\n"

        summary = summarize_alignment_output(
            alignment,
            program="mafft",
            query_identifier="query",
            source_programs=["blastp"],
        )

        self.assertEqual(summary.program, "mafft")
        self.assertEqual(summary.sequence_count, 3)
        self.assertEqual(summary.aligned_length, 5)
        self.assertAlmostEqual(summary.mean_identity_to_query, 77.5)


if __name__ == "__main__":
    unittest.main()
