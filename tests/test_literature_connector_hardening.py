from __future__ import annotations

import os
import urllib.error
import unittest
from unittest.mock import patch

from bioagent.config import Settings
from bioagent.databases.health import classify_connector_error
from bioagent.integrations.http_client import ConnectorRequestError, request_json, reset_rate_limiters
from bioagent.research.literature_connectors import NetworkIdentity, build_literature_connectors


class LiteratureConnectorHardeningTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_rate_limiters()
        self._sleep_patcher = patch("bioagent.integrations.http_client.time.sleep")
        self._sleep_patcher.start()

    def tearDown(self) -> None:
        self._sleep_patcher.stop()
        reset_rate_limiters()

    def test_request_json_can_raise_typed_connector_error_without_changing_default(self) -> None:
        error = urllib.error.HTTPError("https://example.org", 401, "denied", {}, None)

        def denied() -> dict[str, object]:
            raise error

        with self.assertRaises(ConnectorRequestError) as raised:
            request_json(denied, host="api.example.org", min_interval=0, attempts=1, raise_on_error=True)

        self.assertEqual(raised.exception.status, 401)
        self.assertIs(raised.exception.error, error)
        self.assertIsNone(request_json(denied, host="api.example.org", min_interval=0, attempts=1))
        self.assertEqual(
            request_json(lambda: {"ok": 1}, host="api.example.org", min_interval=0, attempts=1, raise_on_error=True),
            {"ok": 1},
        )

    def test_connector_error_classification_distinguishes_rate_limits(self) -> None:
        self.assertEqual(classify_connector_error(status=429)["classification"], "rate_limited")
        self.assertEqual(classify_connector_error(status=401)["classification"], "access_denied")
        self.assertEqual(classify_connector_error(status=200)["classification"], "reachable")

    def test_api_connectors_convert_request_failures_to_unavailable(self) -> None:
        connectors = {
            connector.name: connector
            for connector in build_literature_connectors(NetworkIdentity(email="real@uni.edu"))
            if connector.name in {"PubMed", "Europe PMC", "Crossref", "OpenAlex"}
        }
        failure = ConnectorRequestError(status=503, error=urllib.error.HTTPError("https://example.org", 503, "down", {}, None))

        with patch("bioagent.research.literature_connectors.request_json", side_effect=failure):
            for name, connector in connectors.items():
                with self.subTest(connector=name):
                    payloads = connector.fetch_many("TP53 DNA damage", max_results=2)

                self.assertEqual(len(payloads), 1)
                metadata = payloads[0]["metadata"]
                self.assertEqual(metadata["resolution_status"], "unavailable")
                self.assertEqual(metadata["evidence_quality"], "source_unavailable")
                self.assertEqual(metadata["connector_failure"], "http_error")
                self.assertEqual(metadata["http_status"], 503)

    def test_openalex_denial_without_key_is_unavailable_with_key_required_hint(self) -> None:
        connector = next(
            item
            for item in build_literature_connectors(NetworkIdentity(email="real@uni.edu"))
            if item.name == "OpenAlex"
        )

        with patch(
            "bioagent.research.literature_connectors.request_json",
            side_effect=ConnectorRequestError(status=401),
        ):
            payloads = connector.fetch_many("TP53 DNA damage")

        self.assertEqual(len(payloads), 1)
        metadata = payloads[0]["metadata"]
        self.assertEqual(metadata["resolution_status"], "unavailable")
        self.assertEqual(metadata["connector_failure"], "access_denied")
        self.assertEqual(metadata["http_status"], 401)
        self.assertIs(metadata["key_required"], True)

    def test_openalex_sends_api_key_and_omits_key_required_when_key_is_configured(self) -> None:
        connector = next(
            item
            for item in build_literature_connectors(NetworkIdentity(email="real@uni.edu", openalex_api_key="KEY123"))
            if item.name == "OpenAlex"
        )
        captured_urls: list[str] = []

        def fake_get_json(url: str, **kwargs):
            captured_urls.append(url)
            return {"results": []}

        with patch("bioagent.research.literature_connectors.http_get_json", side_effect=fake_get_json):
            payloads = connector.fetch_many("TP53 DNA damage")

        self.assertEqual(payloads[0]["metadata"]["resolution_status"], "placeholder")
        self.assertIn("api_key=KEY123", captured_urls[0])

        with patch(
            "bioagent.research.literature_connectors.request_json",
            side_effect=ConnectorRequestError(status=401),
        ):
            unavailable = connector.fetch_many("TP53 DNA damage")[0]

        self.assertNotIn("key_required", unavailable["metadata"])

    def test_empty_api_results_remain_placeholders_not_unavailable(self) -> None:
        connectors = {item.name: item for item in build_literature_connectors()}

        with patch("bioagent.research.literature_connectors.http_get_json", return_value={"results": []}):
            openalex = connectors["OpenAlex"].fetch_many("no hits")[0]
        with patch("bioagent.research.literature_connectors.http_get_json", return_value={"message": {"items": []}}):
            crossref = connectors["Crossref"].fetch_many("no hits")[0]

        self.assertEqual(openalex["metadata"]["resolution_status"], "placeholder")
        self.assertEqual(crossref["metadata"]["resolution_status"], "placeholder")
        self.assertNotIn("connector_failure", openalex["metadata"])
        self.assertNotIn("connector_failure", crossref["metadata"])

    def test_openalex_api_key_env_override_threads_to_network_identity(self) -> None:
        with patch.dict(os.environ, {"GODSGATE_OPENALEX_API_KEY": "ENVKEY"}, clear=False):
            settings = Settings.load(None)

        self.assertEqual(settings.retrieval.openalex_api_key, "ENVKEY")
        self.assertEqual(NetworkIdentity.from_settings(settings).openalex_api_key, "ENVKEY")


if __name__ == "__main__":
    unittest.main()
