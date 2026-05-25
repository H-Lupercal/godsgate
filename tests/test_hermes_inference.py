from __future__ import annotations

import unittest
import urllib.error
import urllib.request

from bioagent.agent.hermes_inference import HermesInferenceClient
from bioagent.config import HermesSettings
from bioagent.models import BlastHit, DomainAnnotation, EntityEvidence, FunctionHypothesis, SequenceRecord, SequenceType
from bioagent.pipeline.inference import FunctionInferenceEngine


class _StubHermesInferenceClient:
    def __init__(self, result):
        self.result = result
        self.calls: list[object] = []

    def infer(self, record, hits, domains, consensus_terms, entity_evidence=None, alignment_summary=None):
        self.calls.append((record, hits, domains, consensus_terms, entity_evidence, alignment_summary))
        return self.result


class _FakeResponse:
    def __init__(self, payload: str) -> None:
        self.payload = payload.encode("utf-8")

    def read(self) -> bytes:
        return self.payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None


class HermesInferenceTests(unittest.TestCase):
    def test_inference_engine_uses_hermes_result_when_available(self) -> None:
        stub = _StubHermesInferenceClient(
            result=FunctionHypothesis(
                summary="Hermes ATPase hypothesis.",
                confidence=0.8,
                rationale=["Hermes reviewed the homolog evidence."],
                supporting_terms=["ATPase"],
                recommended_next_steps=["Inspect motifs."],
                source="hermes",
            )
        )
        engine = FunctionInferenceEngine(hermes=stub)
        record = SequenceRecord(identifier="q", sequence="MKT", sequence_type=SequenceType.PROTEIN)
        hits = [BlastHit(accession="P1", description="ATPase", organism="x", identity=40.0, coverage=60.0, evalue=1e-10, bitscore=100.0, source_program="blastp")]
        result = engine.infer(record, hits, [], ["ATPase"])
        self.assertEqual(len(stub.calls), 1)
        self.assertEqual(result.source, "hermes")
        self.assertEqual(result.summary, "Hermes ATPase hypothesis.")

    def test_inference_engine_falls_back_to_heuristic_when_hermes_unavailable(self) -> None:
        stub = _StubHermesInferenceClient(result=None)
        engine = FunctionInferenceEngine(hermes=stub)
        record = SequenceRecord(identifier="q", sequence="MKT", sequence_type=SequenceType.PROTEIN)
        hits = [BlastHit(accession="P1", description="ATPase", organism="x", identity=40.0, coverage=60.0, evalue=1e-10, bitscore=100.0, source_program="blastp")]
        result = engine.infer(record, hits, [DomainAnnotation(name="ABC", accession=None, description="ATPase domain")], ["ATPase"])
        self.assertEqual(result.source, "heuristic")
        self.assertTrue(result.summary)

    def test_inference_engine_prefers_entity_metadata_summary_when_available(self) -> None:
        stub = _StubHermesInferenceClient(result=None)
        engine = FunctionInferenceEngine(hermes=stub)
        record = SequenceRecord(identifier="P04637", sequence="MKT", sequence_type=SequenceType.PROTEIN)
        evidence = EntityEvidence(
            entity_id="7157",
            entity_type="protein",
            canonical_name="tumor suppressor p53",
            description="Tumor suppressor involved in cell cycle arrest, apoptosis, senescence, DNA repair, and changes in metabolism.",
            organism="Homo sapiens",
            source="NCBI",
            confidence=0.9,
        )
        result = engine.infer(record, [], [], [], evidence)
        self.assertEqual(result.source, "heuristic")
        self.assertIn("Tumor suppressor", result.summary)

    def test_inference_engine_marks_smoke_test_hits_as_non_biological_evidence(self) -> None:
        stub = _StubHermesInferenceClient(result=None)
        engine = FunctionInferenceEngine(hermes=stub)
        record = SequenceRecord(identifier="q", sequence="ATGGCC", sequence_type=SequenceType.DNA)
        hits = [
            BlastHit(
                accession="TEST_NT_001",
                description="TEST_NT_001 smoke_test_nucleotide_hit",
                organism="N/A",
                identity=100.0,
                coverage=76.0,
                evalue=1.5e-19,
                bitscore=73.1,
                source_program="blastn",
            )
        ]
        result = engine.infer(record, hits, [], ["smoke", "test", "nucleotide"])
        self.assertEqual(result.source, "heuristic")
        self.assertEqual(result.summary, "Matched smoke-test BLAST seed data; biological function remains unresolved.")
        self.assertLessEqual(result.confidence, 0.3)
        self.assertTrue(any("smoke-test" in line for line in result.rationale))

    def test_low_information_raw_protein_is_downgraded_to_unresolved(self) -> None:
        stub = _StubHermesInferenceClient(result=None)
        engine = FunctionInferenceEngine(hermes=stub)
        record = SequenceRecord(
            identifier="raw",
            sequence="MARRKRRQRRRAPQNVGGSSESSSSTKSKKKRKVVVDDDDEE",
            sequence_type=SequenceType.PROTEIN,
            source="user_input",
        )
        domains = [DomainAnnotation(name="Tat", accession=None, description="Tat-like region")]
        result = engine.infer(record, [], domains, ["Tat"])
        self.assertEqual(result.summary, "Function unresolved for this protein sequence.")
        self.assertLessEqual(result.confidence, 0.35)
        self.assertTrue(result.quality.get("summary_downgraded"))

    def test_low_complexity_raw_protein_sets_quality_flag(self) -> None:
        stub = _StubHermesInferenceClient(result=None)
        engine = FunctionInferenceEngine(hermes=stub)
        record = SequenceRecord(
            identifier="raw",
            sequence="MGGGGGGSSSSSSDEDEDEKKKKQQQQQ",
            sequence_type=SequenceType.PROTEIN,
            source="user_input",
        )
        result = engine.infer(record, [], [], [])
        self.assertEqual(result.summary, "Function unresolved for this protein sequence.")
        self.assertTrue(result.quality.get("low_complexity"))

    def test_hermes_client_returns_none_when_disabled(self) -> None:
        client = HermesInferenceClient(HermesSettings(enabled=False))
        record = SequenceRecord(identifier="q", sequence="MKT", sequence_type=SequenceType.PROTEIN)
        result = client.infer(record, [], [], [])
        self.assertIsNone(result)

    def test_hermes_client_returns_none_for_malformed_json_response(self) -> None:
        client = HermesInferenceClient(HermesSettings(base_url="http://hermes.local", timeout_seconds=1))
        record = SequenceRecord(identifier="q", sequence="MKT", sequence_type=SequenceType.PROTEIN)
        original = urllib.request.urlopen
        try:
            urllib.request.urlopen = lambda request, timeout=0: _FakeResponse("not-json")
            result = client.infer(record, [], [], [])
        finally:
            urllib.request.urlopen = original
        self.assertIsNone(result)

    def test_hermes_client_returns_none_when_hypothesis_missing(self) -> None:
        client = HermesInferenceClient(HermesSettings(base_url="http://hermes.local", timeout_seconds=1))
        record = SequenceRecord(identifier="q", sequence="MKT", sequence_type=SequenceType.PROTEIN)
        original = urllib.request.urlopen
        try:
            urllib.request.urlopen = lambda request, timeout=0: _FakeResponse('{"confidence": 0.7}')
            result = client.infer(record, [], [], [])
        finally:
            urllib.request.urlopen = original
        self.assertIsNone(result)

    def test_hermes_client_parses_valid_json_response(self) -> None:
        client = HermesInferenceClient(HermesSettings(base_url="http://hermes.local", timeout_seconds=1))
        record = SequenceRecord(identifier="q", sequence="MKT", sequence_type=SequenceType.PROTEIN)
        original = urllib.request.urlopen
        try:
            urllib.request.urlopen = lambda request, timeout=0: _FakeResponse(
                '{"hypothesis":"ATPase-like protein","confidence":0.7,"rationale":["match"],"supporting_terms":["ATPase"],"recommended_next_steps":["inspect motifs"]}'
            )
            result = client.infer(record, [], [], [])
        finally:
            urllib.request.urlopen = original
        assert result is not None
        self.assertEqual(result.source, "hermes")
        self.assertEqual(result.summary, "ATPase-like protein")

    def test_hermes_client_falls_back_to_otto_native_generate_on_legacy_404(self) -> None:
        client = HermesInferenceClient(HermesSettings(base_url="http://otto.local", timeout_seconds=1))
        record = SequenceRecord(identifier="q", sequence="MKT", sequence_type=SequenceType.PROTEIN)
        requested_urls: list[str] = []
        original = urllib.request.urlopen

        def _fake_urlopen(request, timeout=0):
            requested_urls.append(request.full_url)
            if request.full_url.endswith("/v1/inference/function"):
                raise urllib.error.HTTPError(request.full_url, 404, "Not Found", hdrs=None, fp=None)
            return _FakeResponse(
                '{"status":"ok","data":{"hypothesis":"Otto ATPase hypothesis","confidence":0.72,"rationale":["native"],"supporting_terms":["ATPase"],"recommended_next_steps":["inspect motifs"]}}'
            )

        try:
            urllib.request.urlopen = _fake_urlopen
            result = client.infer(record, [], [], ["ATPase"])
        finally:
            urllib.request.urlopen = original

        assert result is not None
        self.assertEqual(result.summary, "Otto ATPase hypothesis")
        self.assertTrue(any(url.endswith("/otto/v1/generate") for url in requested_urls))


if __name__ == "__main__":
    unittest.main()
