from __future__ import annotations

import io
import unittest
import urllib.error
from unittest.mock import patch

from bioagent.config import Settings
from bioagent.databases.connectors import build_connectors
from bioagent.databases.ensembl.client import EnsemblConnector
from bioagent.databases.health import check_database_connectors, classify_connector_error
from bioagent.databases.uniprot.client import UniProtConnector
from bioagent.research.literature_connectors import build_literature_connectors


class _FakeResponse:
    def __init__(self, status: int = 200, content_type: str = "text/html") -> None:
        self.status = status
        self.headers = {"content-type": content_type}

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def read(self) -> bytes:
        return b"OK"


class ConnectorHealthTests(unittest.TestCase):
    def test_classifies_reachable_response(self) -> None:
        report = classify_connector_error(status=200)

        self.assertEqual(report["classification"], "reachable")
        self.assertEqual(report["status"], "ok")

    def test_classifies_access_denied_response(self) -> None:
        report = classify_connector_error(status=403)

        self.assertEqual(report["classification"], "access_denied")
        self.assertEqual(report["status"], "warning")

    def test_classifies_missing_route_response(self) -> None:
        report = classify_connector_error(status=404)

        self.assertEqual(report["classification"], "route_or_query_not_found")
        self.assertEqual(report["status"], "warning")

    def test_classifies_http_error_response(self) -> None:
        report = classify_connector_error(status=500)

        self.assertEqual(report["classification"], "http_error")
        self.assertEqual(report["status"], "warning")

    def test_classifies_connection_failure(self) -> None:
        report = classify_connector_error(error=urllib.error.URLError("TLSV1_UNRECOGNIZED_NAME"))

        self.assertEqual(report["classification"], "connection_failed")
        self.assertEqual(report["status"], "warning")

    def test_smoke_checks_enabled_connectors_without_failing_doctor(self) -> None:
        settings = Settings()
        settings.databases.enabled_connectors = ["uniprot", "ensembl", "eggnog"]

        def fake_urlopen(request, timeout):
            url = request.full_url
            if "uniprot" in url:
                return _FakeResponse(200, "application/json")
            if "ensembl" in url:
                raise urllib.error.HTTPError(url, 403, "Forbidden", {}, io.BytesIO())
            raise urllib.error.URLError("TLSV1_UNRECOGNIZED_NAME")

        with patch("bioagent.databases.health.urllib.request.urlopen", side_effect=fake_urlopen):
            result = check_database_connectors(settings, query="TP53")

        checks = {item["name"]: item for item in result["checks"]}
        self.assertEqual(result["summary"]["ok"], 1)
        self.assertEqual(result["summary"]["warning"], 2)
        self.assertEqual(checks["uniprot"]["classification"], "reachable")
        self.assertEqual(checks["ensembl"]["classification"], "access_denied")
        self.assertEqual(checks["eggnog"]["classification"], "connection_failed")
        self.assertFalse(checks["ensembl"]["required"])

    def test_uniprot_health_url_uses_typed_json_query(self) -> None:
        url = UniProtConnector(Settings()).build_url("TP53")

        self.assertIn("https://rest.uniprot.org/uniprotkb/search?", url)
        self.assertIn("gene_exact%3ATP53", url)
        self.assertIn("format=json", url)
        self.assertIn("size=1", url)

    def test_ensembl_health_url_uses_rest_api(self) -> None:
        url = EnsemblConnector(Settings()).build_url("TP53")

        self.assertIn("https://rest.ensembl.org/lookup/symbol/homo_sapiens/TP53", url)
        self.assertNotIn("www.ensembl.org/Multi/Search", url)

    def test_known_reachable_connector_urls_use_current_routes(self) -> None:
        connectors = {connector.name: connector for connector in build_connectors(Settings())}

        expected_fragments = {
            "geo": "https://www.ncbi.nlm.nih.gov/gds/?term=TP53",
            "biocyc": "https://biocyc.org/gene-search.shtml?search=TP53",
            "cazy": "https://www.cazy.org/search?page=recherche&recherche=TP53",
            "ddbj": "https://getentry.ddbj.nig.ac.jp/getentry/na/TP53",
            "ensembl": "https://rest.ensembl.org/lookup/symbol/homo_sapiens/TP53",
            "ensembl_genomes": "https://www.ensemblgenomes.org/",
            "mirbase": "https://www.mirbase.org/results/?query=TP53",
            "noncode": "http://www.noncode.org/search.php?keyword=TP53",
            "oma": "https://omabrowser.org/oma/home/",
            "panther": "https://pantherdb.org/services/oai/pantherdb/geneinfo?geneInputList=TP53&organism=9606",
            "prosite": "https://prosite.expasy.org/cgi-bin/prosite/prosite-search-ac?query=TP53",
            "scop": "https://scop.mrc-lmb.cam.ac.uk/",
            "uniprot": "https://rest.uniprot.org/uniprotkb/search?",
        }
        for name, expected in expected_fragments.items():
            self.assertIn(expected, connectors[name].build_url("TP53"))
        self.assertIn("gene_exact%3ATP53", connectors["uniprot"].build_url("TP53"))

    def test_known_reachable_literature_urls_use_current_routes(self) -> None:
        connectors = {connector.name: connector for connector in build_literature_connectors()}

        self.assertEqual(connectors["bioRxiv"].build_url("TP53"), "https://api.biorxiv.org/details/biorxiv/1")
        self.assertEqual(connectors["medRxiv"].build_url("TP53"), "https://api.biorxiv.org/details/medrxiv/1")
        self.assertIn("https://www.ebi.ac.uk/europepmc/webservices/rest/search?", connectors["Research Square"].build_url("TP53"))
        self.assertIn("SRC:PPR", connectors["Research Square"].build_url("TP53"))


if __name__ == "__main__":
    unittest.main()
