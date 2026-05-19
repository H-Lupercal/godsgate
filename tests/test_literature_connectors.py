from __future__ import annotations

import unittest
from unittest.mock import patch

from bioagent.research.literature_connectors import build_literature_connectors


class LiteratureConnectorTests(unittest.TestCase):
    def test_pubmed_connector_uses_structured_metadata_when_available(self) -> None:
        connector = next(item for item in build_literature_connectors() if item.name == "PubMed")
        responses = [
            {"esearchresult": {"idlist": ["12345"]}},
            {
                "result": {
                    "12345": {
                        "title": "TP53 DNA damage response",
                        "pubdate": "2024 Jan",
                        "authors": [{"name": "Lane DP"}],
                        "source": "Nature",
                        "elocationid": "doi:10.1000/tp53",
                    }
                }
            },
        ]

        with patch("bioagent.research.literature_connectors.http_get_json", side_effect=responses):
            source = connector.to_source_record(connector.fetch("TP53 DNA damage"))

        self.assertEqual(source.title, "TP53 DNA damage response")
        self.assertEqual(source.authors, ["Lane DP"])
        self.assertEqual(source.year, 2024)
        self.assertEqual(source.metadata["resolution_status"], "resolved")
        self.assertEqual(source.metadata["evidence_quality"], "resolved")
        self.assertEqual(source.metadata["doi"], "10.1000/tp53")

    def test_crossref_connector_marks_empty_results_as_placeholder(self) -> None:
        connector = next(item for item in build_literature_connectors() if item.name == "Crossref")

        with patch("bioagent.research.literature_connectors.http_get_json", return_value={"message": {"items": []}}):
            source = connector.to_source_record(connector.fetch("not a real query"))

        self.assertEqual(source.metadata["resolution_status"], "placeholder")
        self.assertEqual(source.metadata["evidence_quality"], "seed_placeholder")
        self.assertIn("Crossref evidence for", source.title)


if __name__ == "__main__":
    unittest.main()
