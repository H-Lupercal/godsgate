from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
import urllib.error
from unittest.mock import patch

from bioagent.config import RetrievalSettings, Settings
from bioagent.models import SourceRecord
from bioagent.research.literature_connectors import NetworkIdentity, build_literature_connectors
from bioagent.research.evidence_contract import build_evidence_contract
from bioagent.research.sources import build_literature_sources, derive_literature_queries, write_source_outputs


class LiteratureConnectorTests(unittest.TestCase):
    def setUp(self) -> None:
        from bioagent.integrations.http_client import reset_rate_limiters

        reset_rate_limiters()
        self._sleep_patcher = patch("bioagent.integrations.http_client.time.sleep")
        self._sleep_patcher.start()

    def tearDown(self) -> None:
        self._sleep_patcher.stop()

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
            "Using online literature on APOE epsilon 4 Alzheimer disease risk, TREM2 microglial activation, "
            "CLU lipid transport, and polygenic risk models, write a cautious comparative literature review "
            "asking whether analogous neuroinflammatory modifier evidence could explain divergent dementia "
            "progression in early-onset versus late-onset cohorts."
        )

        queries = derive_literature_queries(prompt)

        self.assertGreaterEqual(len(queries), 2)
        self.assertNotEqual(queries, ["APOE evidence"])
        self.assertTrue(all(query.lower() != "apoe evidence" for query in queries))
        joined_queries = " ".join(queries).lower()
        self.assertIn("alzheimer", joined_queries)
        self.assertIn("neuroinflammatory", joined_queries)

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
                settings=Settings(retrieval=RetrievalSettings(facet_expansion_enabled=False)),
            )

        self.assertEqual(fetch.call_args.kwargs["max_results_per_connector"], 3)
        self.assertIsInstance(fetch.call_args.kwargs["identity"], NetworkIdentity)
        self.assertEqual(fetch.call_args.args, ("TP53 Homo sapiens canonical protein gene evidence",))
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

    def test_pubmed_connector_adds_ncbi_identity_params_and_user_agent(self) -> None:
        connector = next(
            item
            for item in build_literature_connectors(NetworkIdentity(email="real@uni.edu", ncbi_api_key="KEY123"))
            if item.name == "PubMed"
        )
        captured: list[tuple[str, dict[str, str]]] = []
        responses = [
            {"esearchresult": {"idlist": ["12345"]}},
            {
                "result": {
                    "12345": {
                        "title": "TP53 DNA damage response",
                        "pubdate": "2024 Jan",
                        "authors": [{"name": "Lane DP"}],
                        "source": "Nature",
                    }
                }
            },
        ]

        def fake_get_json(url: str, **kwargs):
            captured.append((url, dict(kwargs.get("headers") or {})))
            return responses.pop(0)

        with patch("bioagent.research.literature_connectors.http_get_json", side_effect=fake_get_json):
            source = connector.to_source_record(connector.fetch("TP53 DNA damage"))

        self.assertEqual(source.metadata["resolution_status"], "resolved")
        self.assertEqual(len(captured), 2)
        for url, headers in captured:
            self.assertIn("tool=godsgate", url)
            self.assertIn("email=real%40uni.edu", url)
            self.assertIn("api_key=KEY123", url)
            self.assertIn("mailto:real@uni.edu", headers["User-Agent"])
            self.assertTrue(headers["User-Agent"].startswith("godsgate/1.0"))

    def test_pubmed_connector_omits_placeholder_email_and_empty_key(self) -> None:
        connector = next(
            item
            for item in build_literature_connectors(NetworkIdentity(email="you@example.com", ncbi_api_key=None))
            if item.name == "PubMed"
        )
        captured_urls: list[str] = []

        def fake_get_json(url: str, **kwargs):
            captured_urls.append(url)
            if "esearch" in url:
                return {"esearchresult": {"idlist": []}}
            return {"result": {}}

        with patch("bioagent.research.literature_connectors.http_get_json", side_effect=fake_get_json):
            source = connector.to_source_record(connector.fetch("TP53 DNA damage"))

        self.assertEqual(source.metadata["resolution_status"], "placeholder")
        self.assertEqual(len(captured_urls), 1)
        self.assertIn("tool=godsgate", captured_urls[0])
        self.assertNotIn("email=", captured_urls[0])
        self.assertNotIn("api_key=", captured_urls[0])

    def test_crossref_openalex_and_europepmc_thread_contact_params(self) -> None:
        identity = NetworkIdentity(email="real@uni.edu")
        connectors = {item.name: item for item in build_literature_connectors(identity)}
        captured: dict[str, str] = {}

        def fake_get_json(url: str, **kwargs):
            if "crossref" in url:
                captured["Crossref"] = url
                return {"message": {"items": []}}
            if "openalex" in url:
                captured["OpenAlex"] = url
                return {"results": []}
            if "europepmc" in url:
                captured["Europe PMC"] = url
                return {"resultList": {"result": []}}
            raise AssertionError(url)

        with patch("bioagent.research.literature_connectors.http_get_json", side_effect=fake_get_json):
            for name in ("Crossref", "OpenAlex", "Europe PMC"):
                connectors[name].fetch("TP53 DNA damage")

        self.assertIn("mailto=real%40uni.edu", captured["Crossref"])
        self.assertIn("mailto=real%40uni.edu", captured["OpenAlex"])
        self.assertIn("email=real%40uni.edu", captured["Europe PMC"])

    def test_pubmed_connector_retries_429_and_returns_resolved_record(self) -> None:
        connector = next(item for item in build_literature_connectors() if item.name == "PubMed")
        throttled = urllib.error.HTTPError("https://eutils.ncbi.nlm.nih.gov", 429, "Too Many Requests", {}, None)
        responses = [
            throttled,
            {"esearchresult": {"idlist": ["12345"]}},
            {
                "result": {
                    "12345": {
                        "title": "Recovered PubMed record",
                        "pubdate": "2025",
                        "authors": [{"name": "Retry A"}],
                        "source": "Journal",
                    }
                }
            },
        ]

        def fake_get_json(url: str, **kwargs):
            item = responses.pop(0)
            if isinstance(item, Exception):
                raise item
            return item

        with patch("bioagent.research.literature_connectors.http_get_json", side_effect=fake_get_json):
            source = connector.to_source_record(connector.fetch("TP53 DNA damage"))

        self.assertEqual(source.title, "Recovered PubMed record")
        self.assertEqual(source.metadata["resolution_status"], "resolved")

    def test_build_literature_sources_accepts_settings_and_threads_identity(self) -> None:
        settings = Settings()
        settings.retrieval.email = "real@uni.edu"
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
            sources = build_literature_sources("TP53 DNA damage", settings=settings)

        self.assertEqual(sources[0].metadata["resolution_status"], "resolved")
        identity = fetch.call_args.kwargs["identity"]
        self.assertEqual(identity.email, "real@uni.edu")

    def test_biorxiv_access_denied_is_marked_unavailable_not_placeholder(self) -> None:
        connector = next(item for item in build_literature_connectors() if item.name == "bioRxiv")
        url = connector.build_url("TP53")

        with patch(
            "bioagent.research.literature_connectors.http_get_text",
            side_effect=urllib.error.HTTPError(url, 403, "Forbidden", {}, None),
        ):
            source = connector.to_source_record(connector.fetch("TP53"))

        self.assertEqual(source.metadata["resolution_status"], "unavailable")
        self.assertEqual(source.metadata["evidence_quality"], "source_unavailable")
        self.assertEqual(source.metadata["connector_failure"], "access_denied")

    def test_research_square_empty_response_remains_placeholder(self) -> None:
        connector = next(item for item in build_literature_connectors() if item.name == "Research Square")

        with patch("bioagent.research.literature_connectors.http_get_text", return_value=""):
            source = connector.to_source_record(connector.fetch("TP53"))

        self.assertEqual(source.metadata["resolution_status"], "placeholder")
        self.assertEqual(source.metadata["evidence_quality"], "seed_placeholder")


if __name__ == "__main__":
    unittest.main()
