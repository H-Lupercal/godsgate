from __future__ import annotations

from pathlib import Path
import unittest
import urllib.error
from unittest.mock import patch

from bioagent.config import EsmAtlasSettings
from bioagent.integrations.esm_atlas import EsmAtlasClient
from bioagent.integrations.model_service import (
    ModelBlocker,
    ModelServiceDisabledError,
    ModelServiceNotFoundError,
    ModelServiceRequestError,
)


FIXTURE = Path(__file__).parent / "fixtures" / "model_lookups" / "esm_atlas_structure.pdb"


class EsmAtlasTests(unittest.TestCase):
    def test_fetch_uses_verified_endpoint_and_parses_pdb_provenance(self) -> None:
        client = EsmAtlasClient(EsmAtlasSettings(enabled=True))
        with patch(
            "bioagent.integrations.esm_atlas.http_get_text",
            return_value=FIXTURE.read_text(encoding="utf-8"),
        ) as get:
            structure = client.fetch_structure("mgyp002537940442")

        get.assert_called_once_with(
            "https://api.esmatlas.com/fetchPredictedStructure/MGYP002537940442",
            timeout=30,
        )
        self.assertEqual(structure.query_id, "MGYP002537940442")
        self.assertEqual(structure.structure_format, "pdb")
        self.assertEqual(structure.model, "ESMFold")
        self.assertEqual(structure.model_version, "v0")
        self.assertAlmostEqual(structure.mean_plddt or 0.0, 0.825)
        self.assertEqual(
            structure.source_url,
            "https://api.esmatlas.com/fetchPredictedStructure/MGYP002537940442",
        )

    def test_only_404_is_clean_absence(self) -> None:
        client = EsmAtlasClient(EsmAtlasSettings(enabled=True))
        error = urllib.error.HTTPError("https://example.test", 404, "not found", {}, None)
        with patch("bioagent.integrations.esm_atlas.http_get_text", side_effect=error):
            with self.assertRaises(ModelServiceNotFoundError):
                client.fetch_structure("MGYP000000000001")

    def test_provider_errors_preserve_stable_blockers(self) -> None:
        cases = (
            (
                urllib.error.HTTPError("https://example.test", 429, "limited", {}, None),
                ModelBlocker.PROVIDER_RATE_LIMITED.value,
            ),
            (
                urllib.error.HTTPError("https://example.test", 503, "down", {}, None),
                ModelBlocker.PROVIDER_UNAVAILABLE.value,
            ),
            (urllib.error.URLError("offline"), ModelBlocker.PROVIDER_UNAVAILABLE.value),
        )
        client = EsmAtlasClient(EsmAtlasSettings(enabled=True))
        for error, blocker in cases:
            with self.subTest(error=error), patch(
                "bioagent.integrations.esm_atlas.http_get_text",
                side_effect=error,
            ):
                with self.assertRaises(ModelServiceRequestError) as caught:
                    client.fetch_structure("MGYP000000000001")
                self.assertEqual(caught.exception.blocker, blocker)

    def test_non_pdb_responses_fail_as_invalid_output(self) -> None:
        cases = (
            '{"structure":"not the verified contract"}',
            "<html><body>rate limited</body></html>",
            "HEADER    NO COORDINATES\nEND\n",
            "",
        )
        client = EsmAtlasClient(EsmAtlasSettings(enabled=True))
        for response in cases:
            with self.subTest(response=response[:20]), patch(
                "bioagent.integrations.esm_atlas.http_get_text",
                return_value=response,
            ):
                with self.assertRaises(ModelServiceRequestError) as caught:
                    client.fetch_structure("MGYP000000000001")
                self.assertEqual(caught.exception.blocker, ModelBlocker.OUTPUT_INVALID.value)

    def test_configuration_readiness_does_not_claim_live_reachability(self) -> None:
        self.assertTrue(EsmAtlasClient(EsmAtlasSettings(enabled=True)).available())
        self.assertFalse(EsmAtlasClient(EsmAtlasSettings(enabled=False)).available())

    def test_disabled_and_invalid_identifiers_fail_before_network(self) -> None:
        with self.assertRaises(ModelServiceDisabledError):
            EsmAtlasClient(EsmAtlasSettings(enabled=False)).fetch_structure("MGYP000000000001")
        client = EsmAtlasClient(EsmAtlasSettings(enabled=True))
        for identifier in ("", "not-an-mgyp-id", "MGYP12/34"):
            with self.subTest(identifier=identifier), self.assertRaises(ValueError):
                client.fetch_structure(identifier)


if __name__ == "__main__":
    unittest.main()
