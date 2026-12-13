from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from bioagent.config import DatabaseSettings, RetrievalSettings, Settings
from bioagent.models import IdentifierKind, PipelineInput, QueryKind, SequenceRecord, SequenceType
from bioagent.integrations.local_mirror import LocalMirrorClient
from bioagent.pipeline.input_parser import parse_input
from bioagent.pipeline.retrieval import InvalidIdentifierError, OrganismHintRequiredError, RetrievalOrchestrator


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
            gene_record = orchestrator.resolve(
                PipelineInput(
                    query="TP53",
                    kind=QueryKind.GENE_SYMBOL,
                    organism_hint="Homo sapiens",
                )
            )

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
            orchestrator._fetch_via_database_router = lambda raw_input, identifier_kind=IdentifierKind.UNKNOWN: calls.append(raw_input) or None  # type: ignore[method-assign]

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
        orchestrator._fetch_via_database_router = lambda raw_input, identifier_kind=IdentifierKind.UNKNOWN: calls.append(raw_input) or None  # type: ignore[method-assign]
        orchestrator.local_mirror.fetch_gene_symbol = lambda key, organism: None  # type: ignore[method-assign]

        record = orchestrator.fetch_gene_symbol("TP53", "Homo_sapiens", strategy="local_only")

        self.assertIsNone(record)
        self.assertEqual(calls, [])

    def test_remote_first_still_allows_database_router_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            orchestrator = RetrievalOrchestrator(
                settings=RetrievalSettings(local_mirror_root=tempdir, prefer_local_mirror=False),
                settings_root=Settings(
                    retrieval=RetrievalSettings(local_mirror_root=tempdir, prefer_local_mirror=False),
                    databases=DatabaseSettings(enabled=True, route_retrieval=True),
                ),
                default_organism="Homo_sapiens",
            )

            expected = SequenceRecord(
                identifier="NP_000537.3",
                sequence="MEEPQSDPSVEPPLSQETFSDLWKLLPENNVLSPLPSQAMDDLMLSPDDI"
                "EQWFTEDPGPDEAPRMPEAAPPVAPAPAAPTPAAPAPSWPLSSSVPSQKTYQGSYGFRLGFLHSGTAKSVT"
                "CTYSPALNKMFCQLAKTCPVQLWVDSTPPPGTRVRAMAIYKQSQHMTEVVRRCPHHERCSDSDGLAPPQHLIR"
                "VEGNLRVEYLDDRNTFRHSVVVPYEPPEVGSDCTTIHYNYMCNSSCMGGMNRRPILTIITLEDSSGNLLGRNS"
                "FEVRVCACPGRDRRTEEENLRKKGEPHHELPPGSTKRALPNNTSSSPQPKKKPLDGEYFTLQIRGRERFEMFRE"
                "LNEALELKDAQAGKEPGGSRAHSSHLKSKKGQSTSRHKKLMFKTEGPDSD",
                sequence_type=SequenceType.PROTEIN,
                organism="Homo sapiens",
                source="ncbi",
                annotations={"header": "NP_000537.3 cellular tumor antigen p53 isoform a [Homo sapiens]", "gene_symbol": "TP53"},
            )
            calls: list[str] = []

            def _router(raw_input: str, identifier_kind=IdentifierKind.UNKNOWN, allowed_sources=None):
                calls.append(raw_input)
                return expected

            orchestrator._fetch_via_database_router = _router  # type: ignore[method-assign]
            orchestrator.ncbi.fetch_gene_symbol = lambda key, organism: None  # type: ignore[method-assign]
            orchestrator.ensembl.fetch_gene_symbol = lambda key, organism: None  # type: ignore[method-assign]
            orchestrator.uniprot.fetch_gene_symbol = lambda key, organism: None  # type: ignore[method-assign]

            record = orchestrator.fetch_gene_symbol("TP53", "Homo_sapiens", strategy="remote_first")

            self.assertIs(record, expected)
            self.assertEqual(calls, ["TP53"])

    def test_gene_symbol_resolution_skips_placeholder_local_record(self) -> None:
        orchestrator = RetrievalOrchestrator(
            settings=RetrievalSettings(prefer_local_mirror=True),
            settings_root=Settings(databases=DatabaseSettings(enabled=False, route_retrieval=False)),
            default_organism="Homo_sapiens",
        )

        orchestrator.local_mirror.fetch_gene_symbol = lambda key, organism: SequenceRecord(  # type: ignore[method-assign]
            identifier="ROUTED",
            sequence="MKTAYIAKQ",
            sequence_type=SequenceType.PROTEIN,
            organism="Homo sapiens",
            source="local_mirror",
        )
        expected = SequenceRecord(
            identifier="NP_000537.3",
            sequence="MEEPQSDPSVEPPLSQETFSDLWKLLPENNVLSPLPSQAMDDLMLSPDDI"
            "EQWFTEDPGPDEAPRMPEAAPPVAPAPAAPTPAAPAPSWPLSSSVPSQKTYQGSYGFRLGFLHSGTAKSVT"
            "CTYSPALNKMFCQLAKTCPVQLWVDSTPPPGTRVRAMAIYKQSQHMTEVVRRCPHHERCSDSDGLAPPQHLIR"
            "VEGNLRVEYLDDRNTFRHSVVVPYEPPEVGSDCTTIHYNYMCNSSCMGGMNRRPILTIITLEDSSGNLLGRNS"
            "FEVRVCACPGRDRRTEEENLRKKGEPHHELPPGSTKRALPNNTSSSPQPKKKPLDGEYFTLQIRGRERFEMFRE"
            "LNEALELKDAQAGKEPGGSRAHSSHLKSKKGQSTSRHKKLMFKTEGPDSD",
            sequence_type=SequenceType.PROTEIN,
            organism="Homo sapiens",
            source="NCBI",
            annotations={"header": "NP_000537.3 cellular tumor antigen p53 isoform a [Homo sapiens]", "gene_symbol": "TP53"},
        )
        orchestrator.ncbi.fetch_gene_symbol = lambda key, organism: expected  # type: ignore[method-assign]

        def _disallowed_ensembl(key: str, organism: str) -> SequenceRecord:
            raise AssertionError("Ensembl should not be called when sources exclude it")

        def _disallowed_uniprot(key: str, organism: str) -> SequenceRecord:
            raise AssertionError("UniProt should not be called when sources exclude it")

        orchestrator.ensembl.fetch_gene_symbol = _disallowed_ensembl  # type: ignore[method-assign]
        orchestrator.uniprot.fetch_gene_symbol = _disallowed_uniprot  # type: ignore[method-assign]

        record = orchestrator.fetch_gene_symbol("TP53", "Homo_sapiens", strategy="local_first", sources=["local_mirror", "ncbi"])

        self.assertIs(record, expected)

    def test_ensembl_gene_accession_is_normalized_to_protein(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            orchestrator = RetrievalOrchestrator(
                settings=RetrievalSettings(local_mirror_root=tempdir, prefer_local_mirror=False),
                settings_root=Settings(
                    retrieval=RetrievalSettings(local_mirror_root=tempdir, prefer_local_mirror=False),
                    databases=DatabaseSettings(enabled=False, route_retrieval=False),
                ),
                default_organism="Homo_sapiens",
            )
            orchestrator.ncbi.fetch_accession = lambda accession: None  # type: ignore[method-assign]
            orchestrator.uniprot.fetch_accession = lambda accession: None  # type: ignore[method-assign]
            orchestrator.ensembl.fetch_accession = lambda accession: SequenceRecord(  # type: ignore[method-assign]
                identifier=accession,
                sequence="ATGGAGGAGCCGCAGTCAGATCCTTCAGAGCCTCTGTCCTCTGACTGCTCTTTTCACTGACTGGAAGTAA",
                sequence_type=SequenceType.DNA,
                organism="Homo sapiens",
                source="Ensembl",
                annotations={"display_name": "TP53", "gene_symbol": "TP53"},
            )
            orchestrator.fetch_gene_symbol = lambda gene_symbol, organism, strategy=None, sources=None: SequenceRecord(  # type: ignore[method-assign]
                identifier="P04637",
                sequence="MEEPQSDPSVEPPLSQETFSDLWKLLPENNVLSPLPSQAMDDLMLSPDDI",
                sequence_type=SequenceType.PROTEIN,
                organism="Homo sapiens",
                source="UniProt",
                annotations={"gene_symbol": gene_symbol, "protein_name": "Cellular tumor antigen p53", "reviewed": True},
            )

            record = orchestrator.resolve(
                PipelineInput(query="ENSG00000141510", kind=QueryKind.ACCESSION, identifier_kind=IdentifierKind.ENSEMBL_GENE),
                sources=["ensembl"],
            )

            self.assertEqual(record.sequence_type, SequenceType.PROTEIN)
            self.assertEqual(record.identifier, "P04637")
            self.assertEqual(record.metadata["normalization"]["identifier_kind"], "ensembl_gene")

    def test_invalid_provider_payload_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            orchestrator = RetrievalOrchestrator(
                settings=RetrievalSettings(local_mirror_root=tempdir, prefer_local_mirror=False),
                settings_root=Settings(
                    retrieval=RetrievalSettings(local_mirror_root=tempdir, prefer_local_mirror=False),
                    databases=DatabaseSettings(enabled=False, route_retrieval=False),
                ),
                default_organism="Homo_sapiens",
            )
            orchestrator.ncbi.fetch_accession = lambda accession: SequenceRecord(  # type: ignore[method-assign]
                identifier=accession,
                sequence="ERROR:FAILEDTOUNDERSTANDID:ENSG00000141510",
                sequence_type=SequenceType.UNKNOWN,
                source="NCBI",
                annotations={"header": None},
            )
            orchestrator.ensembl.fetch_accession = lambda accession: None  # type: ignore[method-assign]
            orchestrator.uniprot.fetch_accession = lambda accession: None  # type: ignore[method-assign]

            with self.assertRaises(LookupError):
                orchestrator.resolve(
                    PipelineInput(query="ENSG00000141510", kind=QueryKind.ACCESSION, identifier_kind=IdentifierKind.ENSEMBL_GENE)
                )

    def test_mixed_case_gene_symbol_prefers_mouse_organism(self) -> None:
        orchestrator = RetrievalOrchestrator(
            settings=RetrievalSettings(prefer_local_mirror=False),
            settings_root=Settings(databases=DatabaseSettings(enabled=False, route_retrieval=False)),
            default_organism="Homo_sapiens",
        )

        def fake_fetch_gene_symbol(symbol: str, organism: str, strategy=None, sources=None):
            if organism == "Mus_musculus":
                return SequenceRecord(
                    identifier="NP_mouse",
                    sequence="MEEPQSDPSVEPPLSQETFSDLWKLLPENNVLSPLPSQAMDDLMLSPDDI",
                    sequence_type=SequenceType.PROTEIN,
                    organism="Mus musculus",
                    source="NCBI",
                    annotations={"gene_symbol": "Trp53", "protein_name": "cellular tumor antigen p53"},
                )
            return SequenceRecord(
                identifier="NP_human",
                sequence="MEEPQSDPSVEPPLSQETFSDLWKLLPENNVLSPLPSQAMDDLMLSPDDI",
                sequence_type=SequenceType.PROTEIN,
                organism="Homo sapiens",
                source="NCBI",
                annotations={"gene_symbol": "TP53", "protein_name": "cellular tumor antigen p53"},
            )

        orchestrator.fetch_gene_symbol = fake_fetch_gene_symbol  # type: ignore[method-assign]

        record = orchestrator.resolve(
            PipelineInput(
                query="Trp53",
                kind=QueryKind.GENE_SYMBOL,
                identifier_kind=IdentifierKind.GENE_SYMBOL,
                organism_hint="Mus musculus",
            )
        )

        self.assertEqual(record.organism, "Mus musculus")
        self.assertEqual(record.metadata["normalization"]["selected_organism"], "Mus musculus")
        self.assertEqual(record.metadata["normalization"]["organism_selection_basis"], "user_supplied_hint")

    def test_uppercase_gene_symbol_still_prefers_default_organism(self) -> None:
        orchestrator = RetrievalOrchestrator(
            settings=RetrievalSettings(prefer_local_mirror=False),
            settings_root=Settings(databases=DatabaseSettings(enabled=False, route_retrieval=False)),
            default_organism="Homo_sapiens",
        )

        calls: list[str] = []

        def fake_fetch_gene_symbol(symbol: str, organism: str, strategy=None, sources=None):
            calls.append(organism)
            return SequenceRecord(
                identifier="NP_human",
                sequence="MEEPQSDPSVEPPLSQETFSDLWKLLPENNVLSPLPSQAMDDLMLSPDDI",
                sequence_type=SequenceType.PROTEIN,
                organism="Homo sapiens",
                source="NCBI",
                annotations={"gene_symbol": "TP53", "protein_name": "cellular tumor antigen p53"},
            )

        orchestrator.fetch_gene_symbol = fake_fetch_gene_symbol  # type: ignore[method-assign]

        record = orchestrator.resolve(
            PipelineInput(
                query="TP53",
                kind=QueryKind.GENE_SYMBOL,
                identifier_kind=IdentifierKind.GENE_SYMBOL,
                organism_hint="Homo sapiens",
            )
        )

        self.assertEqual(record.organism, "Homo sapiens")
        self.assertEqual(calls, ["Homo_sapiens"])
        self.assertEqual(record.metadata["normalization"]["organism_selection_basis"], "user_supplied_hint")

    def test_gene_symbol_without_organism_hint_requires_disambiguation(self) -> None:
        orchestrator = RetrievalOrchestrator(
            settings=RetrievalSettings(prefer_local_mirror=False),
            settings_root=Settings(databases=DatabaseSettings(enabled=False, route_retrieval=False)),
            default_organism="Homo_sapiens",
        )
        with self.assertRaises(OrganismHintRequiredError):
            orchestrator.resolve(PipelineInput(query="Trp53", kind=QueryKind.GENE_SYMBOL, identifier_kind=IdentifierKind.GENE_SYMBOL))

    def test_malformed_ensembl_identifier_raises_invalid_identifier(self) -> None:
        orchestrator = RetrievalOrchestrator(
            settings=RetrievalSettings(prefer_local_mirror=False),
            settings_root=Settings(databases=DatabaseSettings(enabled=False, route_retrieval=False)),
            default_organism="Homo_sapiens",
        )
        with self.assertRaises(InvalidIdentifierError):
            orchestrator.resolve(
                PipelineInput(
                    query="ENSG_FAKE_000000001",
                    kind=QueryKind.ACCESSION,
                    identifier_kind=IdentifierKind.UNKNOWN,
                    identifier_issue="malformed_ensembl_identifier",
                )
            )

    def test_gibberish_identifier_does_not_trigger_organism_hint(self) -> None:
        orchestrator = RetrievalOrchestrator(
            settings=RetrievalSettings(prefer_local_mirror=False),
            settings_root=Settings(databases=DatabaseSettings(enabled=False, route_retrieval=False)),
            default_organism="Homo_sapiens",
        )
        parsed = parse_input("XYZ_NOT_REAL_123")
        with self.assertRaises(LookupError) as ctx:
            orchestrator.resolve(parsed)
        self.assertNotIsInstance(ctx.exception, OrganismHintRequiredError)

    def test_natural_language_input_does_not_trigger_organism_hint(self) -> None:
        orchestrator = RetrievalOrchestrator(
            settings=RetrievalSettings(prefer_local_mirror=False),
            settings_root=Settings(databases=DatabaseSettings(enabled=False, route_retrieval=False)),
            default_organism="Homo_sapiens",
        )
        parsed = parse_input("Compare the roles of APOE4, TREM2, and microglia in Alzheimer's disease progression.")
        with self.assertRaises(LookupError) as ctx:
            orchestrator.resolve(parsed)
        self.assertNotIsInstance(ctx.exception, OrganismHintRequiredError)

    def test_ensembl_protein_resolution_is_enriched_with_ncbi_metadata(self) -> None:
        orchestrator = RetrievalOrchestrator(
            settings=RetrievalSettings(prefer_local_mirror=False),
            settings_root=Settings(
                retrieval=RetrievalSettings(prefer_local_mirror=False),
                databases=DatabaseSettings(enabled=False, route_retrieval=False),
            ),
            default_organism="Homo_sapiens",
        )
        orchestrator.ncbi.fetch_accession = lambda accession: None  # type: ignore[method-assign]
        orchestrator.uniprot.fetch_accession = lambda accession: None  # type: ignore[method-assign]
        orchestrator.ensembl.fetch_accession = lambda accession: SequenceRecord(  # type: ignore[method-assign]
            identifier=accession,
            sequence="MEEPQSDPSVEPPLSQETFSDLWKLLPENNVLSPLPSQAMDDLMLSPDDI",
            sequence_type=SequenceType.PROTEIN,
            organism="homo sapiens",
            source="Ensembl",
            annotations={"display_name": "TP53-201", "gene_symbol": "TP53", "object_type": "Translation"},
            metadata={"Parent": "ENST00000269305"},
        )
        orchestrator.ncbi.fetch_gene_symbol = lambda gene_symbol, organism: SequenceRecord(  # type: ignore[method-assign]
            identifier="NP_000537.3",
            sequence="MEEPQSDPSVEPPLSQETFSDLWKLLPENNVLSPLPSQAMDDLMLSPDDI",
            sequence_type=SequenceType.PROTEIN,
            organism="Homo sapiens",
            source="NCBI",
            annotations={
                "gene_symbol": "TP53",
                "protein_name": "cellular tumor antigen p53 isoform a",
                "entity_summary": "Tumor suppressor involved in cell cycle arrest and DNA repair.",
                "aliases": ["P53"],
            },
            metadata={"gene_metadata": {"summary": "Tumor suppressor involved in cell cycle arrest and DNA repair."}},
        )

        record = orchestrator.resolve(
            PipelineInput(query="ENSP00000269305", kind=QueryKind.ACCESSION, identifier_kind=IdentifierKind.ENSEMBL_PROTEIN)
        )

        entity = record.metadata["entity_evidence"]
        self.assertEqual(record.annotations["protein_name"], "cellular tumor antigen p53 isoform a")
        self.assertIn("NCBI", record.metadata["metadata_enriched_from"])
        self.assertEqual(entity["canonical_name"], "cellular tumor antigen p53 isoform a")

    def test_normalization_respects_local_mirror_only_source_restriction_for_metadata_enrichment(self) -> None:
        orchestrator = RetrievalOrchestrator(
            settings=RetrievalSettings(prefer_local_mirror=True),
            settings_root=Settings(retrieval=RetrievalSettings(prefer_local_mirror=True), databases=DatabaseSettings(enabled=False, route_retrieval=False)),
            default_organism="Homo_sapiens",
        )
        enrichment_calls = {"ncbi": 0}
        orchestrator.local_mirror.fetch_accession = lambda accession: SequenceRecord(  # type: ignore[method-assign]
            identifier=accession,
            sequence="M" * 80,
            sequence_type=SequenceType.PROTEIN,
            organism="Homo sapiens",
            source="local_mirror",
            annotations={"gene_symbol": "TP53", "protein_name": "TP53-201"},
        )

        def _ncbi_enrichment(gene_symbol: str, organism: str) -> SequenceRecord:
            enrichment_calls["ncbi"] += 1
            raise AssertionError("NCBI enrichment should not run when sources are restricted to local_mirror")

        orchestrator.ncbi.fetch_gene_symbol = _ncbi_enrichment  # type: ignore[method-assign]

        record = orchestrator.resolve(
            PipelineInput(query="P04637", kind=QueryKind.ACCESSION, identifier_kind=IdentifierKind.UNIPROT_PROTEIN),
            sources=["local_mirror"],
        )

        self.assertEqual(record.source, "local_mirror")
        self.assertEqual(enrichment_calls["ncbi"], 0)

    def test_partial_ensembl_gene_name_is_replaced_by_enriched_name(self) -> None:
        orchestrator = RetrievalOrchestrator(
            settings=RetrievalSettings(prefer_local_mirror=False),
            settings_root=Settings(
                retrieval=RetrievalSettings(prefer_local_mirror=False),
                databases=DatabaseSettings(enabled=False, route_retrieval=False),
            ),
            default_organism="Homo_sapiens",
        )
        orchestrator.ncbi.fetch_accession = lambda accession: None  # type: ignore[method-assign]
        orchestrator.uniprot.fetch_accession = lambda accession: None  # type: ignore[method-assign]
        orchestrator.ensembl.fetch_accession = lambda accession: SequenceRecord(  # type: ignore[method-assign]
            identifier="ENSP00000275493",
            sequence="M" * 120,
            sequence_type=SequenceType.PROTEIN,
            organism="homo sapiens",
            source="Ensembl",
            annotations={"display_name": "EGFR", "gene_symbol": "EGFR", "protein_name": "epidermal growth factor receptor, partial"},
        )
        orchestrator.ncbi.fetch_gene_symbol = lambda gene_symbol, organism: SequenceRecord(  # type: ignore[method-assign]
            identifier="NP_EGFR",
            sequence="M" * 120,
            sequence_type=SequenceType.PROTEIN,
            organism="Homo sapiens",
            source="NCBI",
            annotations={
                "gene_symbol": "EGFR",
                "protein_name": "epidermal growth factor receptor",
                "entity_summary": "Receptor tyrosine kinase involved in growth signaling.",
            },
            metadata={"gene_metadata": {"summary": "Receptor tyrosine kinase involved in growth signaling."}},
        )

        record = orchestrator.resolve(
            PipelineInput(query="ENSG00000146648", kind=QueryKind.ACCESSION, identifier_kind=IdentifierKind.ENSEMBL_GENE)
        )

        self.assertEqual(record.annotations["protein_name"], "epidermal growth factor receptor")
        self.assertNotIn("partial", record.annotations["protein_name"].lower())
        self.assertEqual(record.metadata["entity_evidence"]["canonical_name"], "epidermal growth factor receptor")

    def test_hbb_refseq_transcript_prefers_clean_canonical_name(self) -> None:
        orchestrator = RetrievalOrchestrator(
            settings=RetrievalSettings(prefer_local_mirror=False, remote_fallback=False),
            settings_root=Settings(
                retrieval=RetrievalSettings(prefer_local_mirror=False, remote_fallback=False),
                databases=DatabaseSettings(enabled=False, route_retrieval=False),
            ),
            default_organism="Homo_sapiens",
        )
        orchestrator.fetch_accession = lambda accession, identifier_kind=IdentifierKind.UNKNOWN, strategy=None, sources=None: SequenceRecord(  # type: ignore[method-assign]
            identifier="ENSP00000333994",
            sequence="M" * 147,
            sequence_type=SequenceType.PROTEIN,
            organism="Homo sapiens",
            source="Ensembl",
            annotations={"display_name": "HBB", "gene_symbol": "HBB", "protein_name": "hemoglobin subunit beta, partial"},
            metadata={"description": "hemoglobin subunit beta [Source:HGNC Symbol;Acc:HGNC:4827]"},
        )
        record = orchestrator.resolve(
            PipelineInput(query="NM_000518.5", kind=QueryKind.ACCESSION, identifier_kind=IdentifierKind.REFSEQ_NUCLEOTIDE)
        )
        self.assertEqual(record.annotations["protein_name"], "hemoglobin subunit beta")
        self.assertIn("canonical_name_replaced", record.metadata["normalization"]["quality_flags"])

    def test_hla_translation_preserves_full_gene_symbol(self) -> None:
        orchestrator = RetrievalOrchestrator(
            settings=RetrievalSettings(prefer_local_mirror=False, remote_fallback=False),
            settings_root=Settings(
                retrieval=RetrievalSettings(prefer_local_mirror=False, remote_fallback=False),
                databases=DatabaseSettings(enabled=False, route_retrieval=False),
            ),
            default_organism="Homo_sapiens",
        )
        orchestrator.fetch_accession = lambda accession, identifier_kind=IdentifierKind.UNKNOWN, strategy=None, sources=None: SequenceRecord(  # type: ignore[method-assign]
            identifier="ENSP00000366005",
            sequence="M" * 365,
            sequence_type=SequenceType.PROTEIN,
            organism="homo sapiens",
            source="Ensembl",
            annotations={"display_name": "HLA-A-203", "gene_symbol": "HLA", "protein_name": "MHC class I antigen"},
            metadata={"display_name": "HLA-A-203"},
        )
        record = orchestrator.resolve(
            PipelineInput(query="ENSP00000366005", kind=QueryKind.ACCESSION, identifier_kind=IdentifierKind.ENSEMBL_PROTEIN)
        )
        self.assertEqual(record.annotations["gene_symbol"], "HLA-A")

    def test_refseq_nucleotide_normalization_sets_canonical_organism(self) -> None:
        orchestrator = RetrievalOrchestrator(
            settings=RetrievalSettings(prefer_local_mirror=False, remote_fallback=False),
            settings_root=Settings(
                retrieval=RetrievalSettings(prefer_local_mirror=False, remote_fallback=False),
                databases=DatabaseSettings(enabled=False, route_retrieval=False),
            ),
            default_organism="Homo_sapiens",
        )
        orchestrator.fetch_accession = lambda accession, identifier_kind=IdentifierKind.UNKNOWN, strategy=None, sources=None: SequenceRecord(  # type: ignore[method-assign]
            identifier=accession,
            sequence="ATGGAGGAGCCGCAGTCAGATCCTTCAGAGCCTCTGTCCTCTGACTGCTCTTTTCACTGACTGGAAGTAA",
            sequence_type=SequenceType.DNA,
            source="NCBI",
            annotations={"header": "NM_000546.6 Homo sapiens tumor protein p53 (TP53), transcript variant 1, mRNA"},
        )
        orchestrator.fetch_gene_symbol = lambda gene_symbol, organism, strategy=None, sources=None: SequenceRecord(  # type: ignore[method-assign]
            identifier="ENSP00000269305",
            sequence="MEEPQSDPSVEPPLSQETFSDLWKLLPENNVLSPLPSQAMDDLMLSPDDI",
            sequence_type=SequenceType.PROTEIN,
            source="Ensembl",
            annotations={"gene_symbol": gene_symbol, "protein_name": "Cellular tumor antigen p53"},
            metadata={"species": "homo_sapiens"},
        )

        record = orchestrator.resolve(
            PipelineInput(query="NM_000546.6", kind=QueryKind.ACCESSION, identifier_kind=IdentifierKind.REFSEQ_NUCLEOTIDE)
        )

        self.assertEqual(record.organism, "Homo sapiens")
        self.assertEqual(record.metadata["normalization"]["selected_organism"], "Homo sapiens")

    def test_ensembl_gene_normalization_sets_canonical_organism(self) -> None:
        orchestrator = RetrievalOrchestrator(
            settings=RetrievalSettings(prefer_local_mirror=False, remote_fallback=False),
            settings_root=Settings(
                retrieval=RetrievalSettings(prefer_local_mirror=False, remote_fallback=False),
                databases=DatabaseSettings(enabled=False, route_retrieval=False),
            ),
            default_organism="Homo_sapiens",
        )
        orchestrator.fetch_accession = lambda accession, identifier_kind=IdentifierKind.UNKNOWN, strategy=None, sources=None: SequenceRecord(  # type: ignore[method-assign]
            identifier="ENSP00000269305",
            sequence="MEEPQSDPSVEPPLSQETFSDLWKLLPENNVLSPLPSQAMDDLMLSPDDI",
            sequence_type=SequenceType.PROTEIN,
            source="Ensembl",
            annotations={"display_name": "TP53", "gene_symbol": "TP53", "protein_name": "Cellular tumor antigen p53"},
            metadata={"species": "homo_sapiens"},
        )

        record = orchestrator.resolve(
            PipelineInput(query="ENSG00000141510", kind=QueryKind.ACCESSION, identifier_kind=IdentifierKind.ENSEMBL_GENE)
        )

        self.assertEqual(record.organism, "Homo sapiens")
        self.assertEqual(record.metadata["normalization"]["selected_organism"], "Homo sapiens")

    def test_ncbi_protein_accession_sets_canonical_organism(self) -> None:
        orchestrator = RetrievalOrchestrator(
            settings=RetrievalSettings(prefer_local_mirror=False, remote_fallback=False),
            settings_root=Settings(
                retrieval=RetrievalSettings(prefer_local_mirror=False, remote_fallback=False),
                databases=DatabaseSettings(enabled=False, route_retrieval=False),
            ),
            default_organism="Homo_sapiens",
        )
        orchestrator.fetch_accession = lambda accession, identifier_kind=IdentifierKind.UNKNOWN, strategy=None, sources=None: SequenceRecord(  # type: ignore[method-assign]
            identifier=accession,
            sequence="MEEPQSDPSVEPPLSQETFSDLWKLLPENNVLSPLPSQAMDDLMLSPDDI",
            sequence_type=SequenceType.PROTEIN,
            source="NCBI",
            annotations={"header": "NP_000537.3 cellular tumor antigen p53 isoform a [Homo sapiens]"},
        )

        record = orchestrator.resolve(
            PipelineInput(query="NP_000537.3", kind=QueryKind.ACCESSION, identifier_kind=IdentifierKind.REFSEQ_PROTEIN)
        )

        self.assertEqual(record.organism, "Homo sapiens")
        self.assertEqual(record.metadata["normalization"]["selected_organism"], "Homo sapiens")


if __name__ == "__main__":
    unittest.main()
