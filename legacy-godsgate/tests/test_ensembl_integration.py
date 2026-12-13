from __future__ import annotations

import unittest
from unittest.mock import patch

from bioagent.integrations.ensembl import EnsemblClient
from bioagent.models import SequenceType


class EnsemblIntegrationTests(unittest.TestCase):
    def test_fetch_accession_retries_without_expand_for_translation_ids(self) -> None:
        client = EnsemblClient()
        calls: list[str] = []

        def fake_safe_http_call(func, url: str, *, timeout: int = 30, headers=None):
            calls.append(url)
            if url.endswith('/lookup/id/ENSP00000269305?expand=1'):
                return None
            if url.endswith('/lookup/id/ENSP00000269305'):
                return {
                    'id': 'ENSP00000269305',
                    'object_type': 'Translation',
                    'display_name': 'TP53-201',
                    'species': 'homo_sapiens',
                }
            if url.endswith('/sequence/id/ENSP00000269305?type=protein'):
                return {
                    'seq': 'MEEPQSDPSVEPPLSQETFSDLWKLLPENNVLSPLPSQAMDDLMLSPDDI'
                }
            raise AssertionError(url)

        with patch('bioagent.integrations.ensembl.safe_http_call', side_effect=fake_safe_http_call):
            record = client.fetch_accession('ENSP00000269305')

        self.assertIsNotNone(record)
        assert record is not None
        self.assertEqual(record.identifier, 'ENSP00000269305')
        self.assertEqual(record.sequence_type, SequenceType.PROTEIN)
        self.assertEqual(record.organism, 'homo sapiens')
        self.assertEqual(record.annotations['display_name'], 'TP53-201')
        self.assertEqual(
            calls[:2],
            [
                'https://rest.ensembl.org/lookup/id/ENSP00000269305?expand=1',
                'https://rest.ensembl.org/lookup/id/ENSP00000269305',
            ],
        )

    def test_translation_lookup_uses_parent_transcript_context_when_display_name_missing(self) -> None:
        client = EnsemblClient()
        calls: list[str] = []

        def fake_safe_http_call(func, url: str, *, timeout: int = 30, headers=None):
            calls.append(url)
            if url.endswith('/lookup/id/ENSP00000269305?expand=1'):
                return None
            if url.endswith('/lookup/id/ENSP00000269305'):
                return {
                    'id': 'ENSP00000269305',
                    'object_type': 'Translation',
                    'display_name': None,
                    'species': 'homo_sapiens',
                    'Parent': 'ENST00000269305',
                }
            if url.endswith('/lookup/id/ENST00000269305?expand=1'):
                return {
                    'id': 'ENST00000269305',
                    'object_type': 'Transcript',
                    'display_name': 'TP53-201',
                    'species': 'homo_sapiens',
                }
            if url.endswith('/sequence/id/ENSP00000269305?type=protein'):
                return {
                    'seq': 'MEEPQSDPSVEPPLSQETFSDLWKLLPENNVLSPLPSQAMDDLMLSPDDI'
                }
            raise AssertionError(url)

        with patch('bioagent.integrations.ensembl.safe_http_call', side_effect=fake_safe_http_call):
            record = client.fetch_accession('ENSP00000269305')

        self.assertIsNotNone(record)
        assert record is not None
        self.assertEqual(record.annotations['display_name'], 'TP53-201')
        self.assertEqual(record.annotations['gene_symbol'], 'TP53')
        self.assertIn('https://rest.ensembl.org/lookup/id/ENST00000269305?expand=1', calls)

    def test_translation_lookup_keeps_hla_family_symbol_with_numeric_suffix_removed_only(self) -> None:
        client = EnsemblClient()

        def fake_safe_http_call(func, url: str, *, timeout: int = 30, headers=None):
            if url.endswith('/lookup/id/ENSP00000366005?expand=1'):
                return {
                    'id': 'ENSP00000366005',
                    'object_type': 'Translation',
                    'display_name': 'HLA-A-203',
                    'species': 'homo_sapiens',
                }
            if url.endswith('/sequence/id/ENSP00000366005?type=protein'):
                return {'seq': 'M' * 40}
            raise AssertionError(url)

        with patch('bioagent.integrations.ensembl.safe_http_call', side_effect=fake_safe_http_call):
            record = client.fetch_accession('ENSP00000366005')

        self.assertIsNotNone(record)
        assert record is not None
        self.assertEqual(record.annotations['gene_symbol'], 'HLA-A')


if __name__ == '__main__':
    unittest.main()
