from __future__ import annotations

import unittest
import urllib.request

from bioagent.agent.hermes_inference import HermesInferenceClient
from bioagent.config import HermesSettings
from bioagent.models import BlastHit, DomainAnnotation, FunctionHypothesis, SequenceRecord, SequenceType
from bioagent.pipeline.inference import FunctionInferenceEngine


class _StubHermesInferenceClient:
    def __init__(self, result):
        self.result = result
        self.calls: list[object] = []

    def infer(self, record, hits, domains, consensus_terms, alignment_summary=None):
        self.calls.append((record, hits, domains, consensus_terms, alignment_summary))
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


if __name__ == "__main__":
    unittest.main()
