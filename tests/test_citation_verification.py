from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bioagent.integrations.http_client import ConnectorRequestError, reset_rate_limiters
from bioagent.models import CitationRecord, ClaimRecord
from bioagent.research import citation_verification
from bioagent.research.citation_verification import verify_citations, write_citation_errors
from bioagent.research.literature_connectors import NetworkIdentity
from bioagent.research.validators import validate_citations


class CitationVerificationTests(unittest.TestCase):
    def setUp(self) -> None:
        citation_verification._RESOLUTION_CACHE.clear()
        reset_rate_limiters()

    def test_verify_citations_classifies_all_failure_modes(self) -> None:
        with patch("bioagent.research.citation_verification.request_json") as request_json:
            request_json.side_effect = [
                _crossref_payload("TP53 tumor suppressor biology"),
                _crossref_payload("Unrelated mitochondrial transport study"),
                ConnectorRequestError(status=404),
                ConnectorRequestError(status=503),
            ]

            verdicts = verify_citations(
                [
                    _citation("S-ok", "10.1000/ok", "TP53 tumor suppressor biology"),
                    _citation("S-mismatch", "10.1000/mismatch", "TP53 tumor suppressor biology"),
                    _citation("S-fabricated", "10.1000/fake", "Fabricated DOI title"),
                    _citation("S-unverified", "10.1000/down", "Unavailable API title"),
                    _citation("S-missing", None, "Missing DOI title"),
                    _citation("S-dup-1", "10.1000/dup", "Duplicate DOI one"),
                    _citation("S-dup-2", "https://doi.org/10.1000/DUP", "Duplicate DOI two"),
                ],
                identity=NetworkIdentity(email="real@uni.edu"),
            )

        by_source = {str(item["source_id"]): item for item in verdicts}
        self.assertEqual(by_source["S-ok"]["status"], "verified")
        self.assertGreaterEqual(float(by_source["S-ok"]["title_similarity"]), 0.6)
        self.assertEqual(by_source["S-mismatch"]["status"], "mismatched")
        self.assertEqual(by_source["S-fabricated"]["status"], "fabricated")
        self.assertEqual(by_source["S-unverified"]["status"], "citation_unverified")
        self.assertEqual(by_source["S-missing"]["status"], "unresolved")
        self.assertEqual(by_source["S-dup-1"]["status"], "duplicate")
        self.assertEqual(by_source["S-dup-2"]["status"], "duplicate")
        self.assertEqual(request_json.call_count, 4)
        self.assertEqual(request_json.call_args.kwargs["host"], "api.crossref.org")
        self.assertEqual(request_json.call_args.kwargs["min_interval"], 0.2)
        self.assertTrue(request_json.call_args.kwargs["raise_on_error"])

    def test_verify_citations_caches_resolved_dois_and_passes_identity_headers(self) -> None:
        identity = NetworkIdentity(email="real@uni.edu")
        with patch("bioagent.research.citation_verification.http_get_json", return_value=_crossref_payload("Cached TP53 study")) as get_json:
            first = verify_citations([_citation("S-cache-1", "10.1000/cache", "Cached TP53 study")], identity=identity)
            second = verify_citations([_citation("S-cache-2", "10.1000/cache", "Cached TP53 study")], identity=identity)

        self.assertEqual(first[0]["status"], "verified")
        self.assertEqual(second[0]["status"], "verified")
        self.assertEqual(get_json.call_count, 1)
        called_url = str(get_json.call_args.args[0])
        called_headers = dict(get_json.call_args.kwargs["headers"])
        self.assertIn("mailto=real%40uni.edu", called_url)
        self.assertIn("mailto:real@uni.edu", called_headers["User-Agent"])

    def test_write_citation_errors_writes_quality_artifact(self) -> None:
        verdicts = [{"source_id": "S-mismatch", "doi": "10.1000/bad", "status": "mismatched"}]
        with tempfile.TemporaryDirectory() as tempdir:
            path = write_citation_errors(tempdir, verdicts)
            payload = json.loads(Path(path).read_text(encoding="utf-8"))

        self.assertEqual(Path(path).name, "citation_errors.json")
        self.assertEqual(payload[0]["status"], "mismatched")

    def test_validate_citations_fails_closed_on_unverified_statuses(self) -> None:
        citations = [_citation("S-ok", "10.1000/ok", "TP53 tumor suppressor biology")]
        claims = [ClaimRecord(claim_id="C-1", claim="TP53 is cited.", supporting_sources=["S-ok"])]
        check = validate_citations(
            citations,
            claims,
            verification_verdicts=[
                {
                    "source_id": "S-ok",
                    "doi": "10.1000/ok",
                    "status": "citation_unverified",
                    "resolved_title": None,
                    "title_similarity": None,
                    "detail": "connector_request_failed_status_503",
                }
            ],
        )

        self.assertFalse(check["passed"])
        self.assertEqual(check["verification_status_counts"], {"citation_unverified": 1})
        self.assertEqual(check["readiness_blockers"], ["citation_unverified"])


def _citation(source_id: str, doi: str | None, title: str) -> CitationRecord:
    return CitationRecord(
        source_id=source_id,
        doi=doi,
        url=f"https://doi.org/{doi}" if doi else None,
        bibtex=f"@misc{{{source_id},\n  title = {{{title}}},\n}}\n",
        used_in_sections=["Introduction"],
    )


def _crossref_payload(title: str) -> dict[str, object]:
    return {"message": {"title": [title], "author": [{"family": "Author"}], "issued": {"date-parts": [[2026]]}}}


if __name__ == "__main__":
    unittest.main()
