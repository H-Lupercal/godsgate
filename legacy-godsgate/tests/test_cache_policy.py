from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest

from bioagent.config import RetrievalSettings
from bioagent.models import SourceRecord, SequenceRecord, SequenceType
from bioagent.pipeline.retrieval import RetrievalOrchestrator


class CachePolicyTests(unittest.TestCase):
    def test_strict_offline_never_uses_remote(self) -> None:
        settings = RetrievalSettings(
            enabled=True,
            remote_fallback=True,
            persist_remote_results=True,
            cache_policy="strict_offline",
        )
        orchestrator = RetrievalOrchestrator(settings=settings, default_organism="Homo_sapiens")

        # local miss
        orchestrator.local_mirror.fetch_accession = lambda accession: None
        # remote would have returned, but should never be called
        orchestrator.ncbi.fetch_accession = lambda accession: SequenceRecord(
            identifier=accession,
            sequence="MKTAYIAKQ",
            sequence_type=SequenceType.PROTEIN,
            source="NCBI",
        )

        record = orchestrator.fetch_accession("P99999")
        self.assertIsNone(record)

    def test_refresh_on_stale_uses_remote_when_stale(self) -> None:
        stale_time = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat(timespec="seconds").replace("+00:00", "Z")
        settings = RetrievalSettings(
            enabled=True,
            remote_fallback=True,
            persist_remote_results=False,
            cache_policy="refresh_on_stale",
            cache_ttl_seconds=60,
        )
        orchestrator = RetrievalOrchestrator(settings=settings, default_organism="Homo_sapiens")

        orchestrator.local_mirror.fetch_accession = lambda accession: SequenceRecord(
            identifier=accession,
            sequence="OLDSEQ",
            sequence_type=SequenceType.PROTEIN,
            source="local_mirror",
            metadata={"cached_at": stale_time},
        )
        orchestrator.ncbi.fetch_accession = lambda accession: SequenceRecord(
            identifier=accession,
            sequence="NEWSEQ",
            sequence_type=SequenceType.PROTEIN,
            source="NCBI",
            metadata={"cached_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")},
        )

        record = orchestrator.fetch_accession("P99999", sources=["local_mirror", "ncbi"])
        self.assertIsNotNone(record)
        self.assertEqual(record.sequence, "NEWSEQ")

    def test_refresh_on_stale_respects_explicit_source_restrictions(self) -> None:
        stale_time = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat(timespec="seconds").replace("+00:00", "Z")
        settings = RetrievalSettings(
            enabled=True,
            remote_fallback=True,
            persist_remote_results=False,
            cache_policy="refresh_on_stale",
            cache_ttl_seconds=60,
        )
        orchestrator = RetrievalOrchestrator(settings=settings, default_organism="Homo_sapiens")
        calls = {"ncbi": 0, "ensembl": 0, "uniprot": 0}

        orchestrator.local_mirror.fetch_accession = lambda accession: SequenceRecord(
            identifier=accession,
            sequence="OLDSEQ",
            sequence_type=SequenceType.PROTEIN,
            source="local_mirror",
            metadata={"cached_at": stale_time},
        )

        def _ncbi(accession: str) -> SequenceRecord:
            calls["ncbi"] += 1
            return SequenceRecord(
                identifier=accession,
                sequence="NEWSEQ",
                sequence_type=SequenceType.PROTEIN,
                source="NCBI",
                metadata={"cached_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")},
            )

        def _disallowed(provider: str):
            def _loader(accession: str) -> SequenceRecord:
                calls[provider] += 1
                raise AssertionError(f"{provider} should not be called when sources exclude it")

            return _loader

        orchestrator.ncbi.fetch_accession = _ncbi
        orchestrator.ensembl.fetch_accession = _disallowed("ensembl")
        orchestrator.uniprot.fetch_accession = _disallowed("uniprot")
        orchestrator.database_service.collect_database_evidence = lambda accession: SimpleNamespace(  # type: ignore[method-assign]
            source_records=[
                SourceRecord(
                    source_id="S-uniprot",
                    url="https://example.org/uniprot",
                    title="UniProt route",
                    provider="UniProt",
                    database_name="UniProt",
                    accessions=[accession],
                ),
                SourceRecord(
                    source_id="S-ncbi",
                    url="https://example.org/ncbi",
                    title="NCBI route",
                    provider="NCBI",
                    database_name="NCBI Protein",
                    accessions=[accession],
                ),
            ]
        )

        record = orchestrator.fetch_accession("P99999", sources=["local_mirror", "ncbi"])

        self.assertIsNotNone(record)
        self.assertEqual(record.sequence, "NEWSEQ")
        self.assertGreaterEqual(calls["ncbi"], 1)
        self.assertEqual(calls["ensembl"], 0)
        self.assertEqual(calls["uniprot"], 0)

    def test_refresh_on_stale_keeps_local_when_fresh(self) -> None:
        fresh_time = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        settings = RetrievalSettings(
            enabled=True,
            remote_fallback=True,
            persist_remote_results=False,
            cache_policy="refresh_on_stale",
            cache_ttl_seconds=3600,
        )
        orchestrator = RetrievalOrchestrator(settings=settings, default_organism="Homo_sapiens")

        orchestrator.local_mirror.fetch_accession = lambda accession: SequenceRecord(
            identifier=accession,
            sequence="LOCALSEQ",
            sequence_type=SequenceType.PROTEIN,
            source="local_mirror",
            metadata={"cached_at": fresh_time},
        )
        called = {"remote": 0}

        def _remote(_accession: str):
            called["remote"] += 1
            return SequenceRecord(
                identifier=_accession,
                sequence="REMOTESEQ",
                sequence_type=SequenceType.PROTEIN,
                source="NCBI",
            )

        orchestrator.ncbi.fetch_accession = _remote
        record = orchestrator.fetch_accession("P99999")
        self.assertEqual(record.sequence, "LOCALSEQ")
        self.assertEqual(called["remote"], 0)

    def test_immutable_snapshot_returns_local_when_present(self) -> None:
        settings = RetrievalSettings(
            enabled=True,
            remote_fallback=True,
            persist_remote_results=True,
            cache_policy="immutable_snapshot",
        )
        orchestrator = RetrievalOrchestrator(settings=settings, default_organism="Homo_sapiens")

        orchestrator.local_mirror.fetch_accession = lambda accession: SequenceRecord(
            identifier=accession,
            sequence="SNAPSHOTSEQ",
            sequence_type=SequenceType.PROTEIN,
            source="local_mirror",
            metadata={"cached_at": "2020-01-01T00:00:00Z"},
        )
        called = {"remote": 0}

        def _remote(_accession: str):
            called["remote"] += 1
            return SequenceRecord(
                identifier=_accession,
                sequence="REMOTESEQ",
                sequence_type=SequenceType.PROTEIN,
                source="NCBI",
            )

        orchestrator.ncbi.fetch_accession = _remote
        record = orchestrator.fetch_accession("P99999")
        self.assertEqual(record.sequence, "SNAPSHOTSEQ")
        self.assertEqual(called["remote"], 0)


if __name__ == "__main__":
    unittest.main()
