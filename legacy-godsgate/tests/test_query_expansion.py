from __future__ import annotations

import unittest

from bioagent.research.query_expansion import classify_facet_coverage, expand_facet_queries


class QueryExpansionTests(unittest.TestCase):
    def test_expand_facet_queries_orders_hyphen_synonym_and_broadened_variants(self) -> None:
        variants = expand_facet_queries(
            "anti-phage defense system",
            ["anti-phage", "defense", "system"],
            max_variants=4,
        )

        self.assertEqual(variants[0], "anti-phage defense system")
        self.assertLessEqual(len(variants), 4)
        self.assertEqual(len({item.lower() for item in variants}), len(variants))
        self.assertTrue(any(item.startswith("anti phage") or item.startswith("antiphage") for item in variants[1:]))
        self.assertTrue(any("defence" in item for item in variants[1:]))

    def test_expand_facet_queries_handles_single_token_and_one_variant_limit(self) -> None:
        self.assertEqual(expand_facet_queries("TP53", ["TP53"], max_variants=4), ["TP53"])
        self.assertEqual(expand_facet_queries("anti-phage defense", ["anti-phage"], max_variants=1), ["anti-phage defense"])

    def test_classify_facet_coverage(self) -> None:
        blocked = [{"connector": "OpenAlex", "failure": "access_denied"}]

        self.assertEqual(classify_facet_coverage(3, [], target_resolved=2), "covered")
        self.assertEqual(classify_facet_coverage(1, [], target_resolved=2), "sparse")
        self.assertEqual(classify_facet_coverage(0, blocked, target_resolved=2), "blocked_by_source")
        self.assertEqual(classify_facet_coverage(0, [], target_resolved=2), "uncovered")


if __name__ == "__main__":
    unittest.main()
