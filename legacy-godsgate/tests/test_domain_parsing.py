from __future__ import annotations

import unittest

from bioagent.config import DomainSettings
from bioagent.pipeline.domains import DomainAnnotator


class DomainParsingTests(unittest.TestCase):
    def test_parse_domtbl_accepts_descriptionless_rows(self) -> None:
        annotator = DomainAnnotator(DomainSettings())

        domains = annotator._parse_domtbl(
            "# comment rows are ignored\n"
            "Kinase PF00069.1 100 query - 250 1e-30 120.0 0.0 1 1 "
            "1e-30 1e-30 120.0 0.0 5 95 10 100 8 105 0.95\n"
        )

        self.assertEqual(len(domains), 1)
        self.assertEqual(domains[0].name, "Kinase")
        self.assertEqual(domains[0].accession, "PF00069.1")
        self.assertEqual(domains[0].description, "")
        self.assertEqual(domains[0].start, 10)
        self.assertEqual(domains[0].end, 100)
        self.assertEqual(domains[0].evidence, "hmmscan")

    def test_parse_domtbl_preserves_multiword_descriptions(self) -> None:
        annotator = DomainAnnotator(DomainSettings())

        domains = annotator._parse_domtbl(
            "Kinase PF00069.1 100 query - 250 1e-30 120.0 0.0 1 1 "
            "1e-30 1e-30 120.0 0.0 5 95 10 100 8 105 0.95 "
            "Protein kinase domain\n"
        )

        self.assertEqual(len(domains), 1)
        self.assertEqual(domains[0].description, "Protein kinase domain")


if __name__ == "__main__":
    unittest.main()
