from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from bioagent.models import SourceRecord
from bioagent.research.literature_connectors import build_literature_connectors
from bioagent.research.evidence_contract import build_evidence_contract
from bioagent.research.sources import build_literature_sources, derive_literature_queries, write_source_outputs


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

    def test_pubmed_connector_fetches_multiple_structured_records(self) -> None:
        connector = next(item for item in build_literature_connectors() if item.name == "PubMed")
        responses = [
            {"esearchresult": {"idlist": ["12345", "67890"]}},
            {
                "result": {
                    "12345": {
                        "title": "TP53 DNA damage response",
                        "pubdate": "2024 Jan",
                        "authors": [{"name": "Lane DP"}],
                        "source": "Nature",
                        "elocationid": "doi:10.1000/tp53",
                    },
                    "67890": {
                        "title": "TP53 transcriptional networks",
                        "pubdate": "2023",
                        "authors": [{"name": "Smith J"}],
                        "source": "Cell",
                        "elocationid": "doi:10.1000/tp53-network",
                    },
                }
            },
        ]

        with patch("bioagent.research.literature_connectors.http_get_json", side_effect=responses):
            sources = [connector.to_source_record(payload) for payload in connector.fetch_many("TP53 DNA damage", max_results=2)]

        self.assertEqual([source.title for source in sources], ["TP53 DNA damage response", "TP53 transcriptional networks"])
        self.assertNotEqual(sources[0].source_id, sources[1].source_id)
        self.assertEqual(sources[1].metadata["doi"], "10.1000/tp53-network")

    def test_crossref_connector_marks_empty_results_as_placeholder(self) -> None:
        connector = next(item for item in build_literature_connectors() if item.name == "Crossref")

        with patch("bioagent.research.literature_connectors.http_get_json", return_value={"message": {"items": []}}):
            source = connector.to_source_record(connector.fetch("not a real query"))

        self.assertEqual(source.metadata["resolution_status"], "placeholder")
        self.assertEqual(source.metadata["evidence_quality"], "seed_placeholder")
        self.assertIn("Crossref evidence for", source.title)

    def test_derive_literature_queries_prefers_compact_biological_target(self) -> None:
        queries = derive_literature_queries(
            "For human TP53, retrieve canonical protein and gene evidence from online databases, summarize conserved domains, identify close homologs with BLAST, and produce a reproducible evidence-backed research report.",
            context="Homo sapiens TP53 canonical protein/gene evidence",
        )

        self.assertEqual(queries[0], "TP53 Homo sapiens canonical protein gene evidence")
        self.assertNotIn("retrieve canonical", queries[0].lower())
        self.assertNotIn("produce a reproducible", queries[0].lower())

    def test_derive_literature_queries_does_not_collapse_rich_prompt_to_acronym_only(self) -> None:
        prompt = (
            "Using online literature on Craterostigma plantagineum desiccation-induced long non-coding RNAs, "
            "Eutrema salsugineum water-deficit lncRNAs, switchgrass dehydration-stress-memory lncRNAs, "
            "and resurrection-plant systems biology, write a cautious comparative literature review asking "
            "whether analogous desiccation-induced lncRNAs in Dudleya setchellii could participate in "
            "chloroplast protection, abscisic-acid or osmotic signaling, and stress memory."
        )

        queries = derive_literature_queries(prompt)

        self.assertGreaterEqual(len(queries), 2)
        self.assertNotEqual(queries, ["ABA evidence"])
        self.assertTrue(all(query.lower() != "aba evidence" for query in queries))
        self.assertIn("desiccation", " ".join(queries).lower())
        self.assertIn("lncrna", " ".join(queries).lower())

    def test_evidence_contract_excludes_generic_manuscript_terms(self) -> None:
        contract = build_evidence_contract(
            "Write an online evidence review paper about APOE epsilon 4 Alzheimer disease genotype risk."
        )

        self.assertIn("apoe", contract.required_terms)
        self.assertIn("alzheimer", contract.required_terms)
        for generic in ("evidence", "paper", "review", "online"):
            self.assertNotIn(generic, contract.required_terms)

    def test_build_literature_sources_records_original_prompt_and_derived_queries(self) -> None:
        returned = [
            SourceRecord(
                source_id="L-pubmed-tp53",
                url="https://pubmed.ncbi.nlm.nih.gov/12345/",
                title="TP53 DNA damage response",
                source_type="paper",
                metadata={"resolution_status": "resolved", "evidence_quality": "resolved"},
            )
        ]

        with patch("bioagent.research.sources.fetch_literature_sources", return_value=returned) as fetch:
            sources = build_literature_sources(
                "For human TP53, retrieve canonical protein and gene evidence.",
                context="Homo sapiens TP53 canonical protein/gene evidence",
            )

        fetch.assert_called_once_with("TP53 Homo sapiens canonical protein gene evidence", max_results_per_connector=3)
        self.assertEqual(sources[0].metadata["original_prompt"], "For human TP53, retrieve canonical protein and gene evidence.")
        self.assertEqual(sources[0].metadata["relevance_query"], "TP53 Homo sapiens canonical protein gene evidence")
        self.assertEqual(sources[0].metadata["derived_literature_queries"], ["TP53 Homo sapiens canonical protein gene evidence"])
        self.assertEqual(sources[0].metadata["query_plan"][0]["query"], "TP53 Homo sapiens canonical protein gene evidence")

    def test_build_literature_sources_deduplicates_by_doi_accession_and_title(self) -> None:
        duplicate_low_trust = SourceRecord(
            source_id="L-crossref-tp53",
            url="https://doi.org/10.1000/tp53",
            title="TP53 DNA damage response",
            source_type="website",
            trust_score=0.5,
            metadata={"resolution_status": "resolved", "evidence_quality": "resolved", "doi": "10.1000/tp53"},
        )
        duplicate_high_trust = SourceRecord(
            source_id="L-pubmed-tp53",
            url="https://pubmed.ncbi.nlm.nih.gov/12345/",
            title="TP53 DNA damage response",
            source_type="paper",
            trust_score=0.9,
            accessions=["12345"],
            metadata={"resolution_status": "resolved", "evidence_quality": "resolved", "doi": "10.1000/tp53"},
        )
        unique = SourceRecord(
            source_id="L-pubmed-network",
            url="https://pubmed.ncbi.nlm.nih.gov/67890/",
            title="TP53 transcriptional networks",
            source_type="paper",
            trust_score=0.8,
            accessions=["67890"],
            metadata={"resolution_status": "resolved", "evidence_quality": "resolved"},
        )

        with patch("bioagent.research.sources.fetch_literature_sources", return_value=[duplicate_low_trust, duplicate_high_trust, unique]):
            sources = build_literature_sources("TP53 DNA damage", context="Homo sapiens TP53")

        self.assertEqual([source.source_id for source in sources], ["L-pubmed-tp53", "L-pubmed-network"])
        self.assertEqual(sources[0].metadata["deduplicated_source_ids"], ["L-crossref-tp53"])

    def test_write_source_outputs_includes_source_diagnostics(self) -> None:
        sources = [
            SourceRecord(
                source_id="L-pubmed-tp53",
                url="https://pubmed.ncbi.nlm.nih.gov/12345/",
                title="TP53 DNA damage response",
                source_type="paper",
                metadata={"resolution_status": "resolved", "evidence_quality": "resolved", "topic_relevance_status": "relevant"},
            ),
            SourceRecord(
                source_id="L-openalex-offtopic",
                url="https://openalex.org/W1",
                title="Off-topic paper",
                source_type="website",
                metadata={"resolution_status": "resolved_off_topic", "evidence_quality": "resolved_off_topic", "topic_relevance_status": "off_topic"},
            ),
            SourceRecord(
                source_id="L-crossref-placeholder",
                url="https://search.crossref.org/",
                title="Crossref evidence for TP53 DNA damage",
                source_type="website",
                metadata={"resolution_status": "placeholder", "evidence_quality": "seed_placeholder"},
            ),
        ]
        with tempfile.TemporaryDirectory() as tempdir:
            paths = write_source_outputs(Path(tempdir), sources)
            diagnostics = json.loads(Path(paths["source_diagnostics"]).read_text(encoding="utf-8"))
            query_plan = json.loads(Path(paths["query_plan"]).read_text(encoding="utf-8"))

        self.assertEqual(diagnostics["quality_counts"]["resolved"], 1)
        self.assertEqual(diagnostics["quality_counts"]["resolved_off_topic"], 1)
        self.assertEqual(diagnostics["quality_counts"]["seed_placeholder"], 1)
        self.assertEqual(diagnostics["counted_sources"], ["L-pubmed-tp53"])
        self.assertEqual(diagnostics["rejected_sources"][0]["reason"], "resolved_off_topic")
        self.assertIn("query_plan", paths)
        self.assertEqual(query_plan["queries"], [])


if __name__ == "__main__":
    unittest.main()
