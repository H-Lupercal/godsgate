from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from bioagent.config import DatabaseSettings, RetrievalSettings, Settings
from bioagent.models import PipelineInput, QueryKind, SequenceRecord, SequenceType
from bioagent.integrations.local_mirror import LocalMirrorClient
from bioagent.pipeline.retrieval import RetrievalOrchestrator


class LocalMirrorRetrievalTests(unittest.TestCase):
    def test_accession_and_gene_symbol_resolution_from_local_mirror(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            accession_dir = root / "accessions"
            gene_dir = root / "gene_symbols" / "Homo_sapiens"
            accession_dir.mkdir(parents=True, exist_ok=True)
            gene_dir.mkdir(parents=True, exist_ok=True)

            accession_dir.joinpath("P01234.fasta").write_text(">P01234\nMKTAYIAKQRQISFVKSHFSRQ\n", encoding="utf-8")
            gene_dir.joinpath("TP53.fasta").write_text(">TP53\nATGGCCATTGTAATGGGCCGCTGAAAGGGTGCCCGATAG\n", encoding="utf-8")

            orchestrator = RetrievalOrchestrator(
                settings_root=Settings(
                    retrieval=RetrievalSettings(
                        enabled=False,
                        remote_fallback=False,
                        local_mirror_root=tempdir,
                        prefer_local_mirror=True,
                    ),
                    databases=DatabaseSettings(enabled=True, route_retrieval=True),
                ),
                settings=RetrievalSettings(
                    enabled=False,
                    remote_fallback=False,
                    local_mirror_root=tempdir,
                    prefer_local_mirror=True,
                ),
                default_organism="Homo_sapiens",
            )

            accession_record = orchestrator.resolve(PipelineInput(query="P01234", kind=QueryKind.ACCESSION))
            gene_record = orchestrator.resolve(PipelineInput(query="TP53", kind=QueryKind.GENE_SYMBOL))

            self.assertEqual(accession_record.identifier, "P01234")
            self.assertEqual(accession_record.source, "local_mirror")
            self.assertEqual(gene_record.identifier, "TP53")
            self.assertEqual(gene_record.organism, "Homo sapiens")

    def test_structured_metadata_is_persisted_for_cached_records(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            mirror = LocalMirrorClient(tempdir)
            record = SequenceRecord(
                identifier="P99999",
                sequence="MKTAYIAKQ",
                sequence_type=SequenceType.PROTEIN,
                organism="Testus organismus",
                source="UniProt",
                annotations={"gene_symbol": "ATP1"},
                metadata={"provenance": "unit-test"},
            )
            mirror.store_accession("P99999", record)

            loaded = mirror.fetch_accession("P99999")

            self.assertIsNotNone(loaded)
            self.assertEqual(loaded.organism, "Testus organismus")
            self.assertEqual(loaded.annotations["gene_symbol"], "ATP1")
            self.assertEqual(loaded.metadata["provenance"], "unit-test")

    def test_local_first_uses_local_mirror_before_database_router(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            gene_dir = root / "gene_symbols" / "Homo_sapiens"
            gene_dir.mkdir(parents=True, exist_ok=True)
            gene_dir.joinpath("TP53.fasta").write_text(">TP53\nATGGCCATTGTAATGGGCCGCTGAAAGGGTGCCCGATAG\n", encoding="utf-8")

            orchestrator = RetrievalOrchestrator(
                settings=RetrievalSettings(local_mirror_root=tempdir, prefer_local_mirror=True),
                settings_root=Settings(
                    retrieval=RetrievalSettings(local_mirror_root=tempdir, prefer_local_mirror=True),
                    databases=DatabaseSettings(enabled=True, route_retrieval=True),
                ),
                default_organism="Homo_sapiens",
            )

            calls: list[str] = []
            orchestrator._fetch_via_database_router = lambda raw_input: calls.append(raw_input) or None  # type: ignore[method-assign]

            record = orchestrator.fetch_gene_symbol("TP53", "Homo_sapiens", strategy="local_first")

            self.assertIsNotNone(record)
            self.assertEqual(record.identifier, "TP53")
            self.assertEqual(calls, [])

    def test_local_only_never_invokes_database_router(self) -> None:
        orchestrator = RetrievalOrchestrator(
            settings=RetrievalSettings(prefer_local_mirror=True),
            settings_root=Settings(databases=DatabaseSettings(enabled=True, route_retrieval=True)),
            default_organism="Homo_sapiens",
        )

        calls: list[str] = []
        orchestrator._fetch_via_database_router = lambda raw_input: calls.append(raw_input) or None  # type: ignore[method-assign]
        orchestrator.local_mirror.fetch_gene_symbol = lambda key, organism: None  # type: ignore[method-assign]

        record = orchestrator.fetch_gene_symbol("TP53", "Homo_sapiens", strategy="local_only")

        self.assertIsNone(record)
        self.assertEqual(calls, [])

    def test_remote_first_still_allows_database_router_resolution(self) -> None:
        orchestrator = RetrievalOrchestrator(
            settings=RetrievalSettings(prefer_local_mirror=False),
            settings_root=Settings(databases=DatabaseSettings(enabled=True, route_retrieval=True)),
            default_organism="Homo_sapiens",
        )

        expected = SequenceRecord(
            identifier="ROUTED",
            sequence="MKTAYIAKQ",
            sequence_type=SequenceType.PROTEIN,
            organism="Homo sapiens",
            source="ncbi",
        )
        calls: list[str] = []
        orchestrator._fetch_via_database_router = lambda raw_input: calls.append(raw_input) or expected  # type: ignore[method-assign]

        record = orchestrator.fetch_gene_symbol("TP53", "Homo_sapiens", strategy="remote_first")

        self.assertIs(record, expected)
        self.assertEqual(calls, ["TP53"])


if __name__ == "__main__":
    unittest.main()
