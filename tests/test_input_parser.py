from __future__ import annotations

import unittest

from bioagent.models import IdentifierKind, QueryKind, SequenceType
from bioagent.pipeline.input_parser import detect_sequence_type, needs_organism_disambiguation, parse_input


class InputParserTests(unittest.TestCase):
    def test_gene_symbol_like_tp53_is_not_treated_as_accession(self) -> None:
        parsed = parse_input("TP53")
        self.assertEqual(parsed.kind, QueryKind.GENE_SYMBOL)

    def test_uniprot_accession_still_parses_as_accession(self) -> None:
        parsed = parse_input("P04637")
        self.assertEqual(parsed.kind, QueryKind.ACCESSION)
        self.assertEqual(parsed.identifier_kind, IdentifierKind.UNIPROT_PROTEIN)

    def test_refseq_accession_still_parses_as_accession(self) -> None:
        parsed = parse_input("NM_000546.6")
        self.assertEqual(parsed.kind, QueryKind.ACCESSION)
        self.assertEqual(parsed.identifier_kind, IdentifierKind.REFSEQ_NUCLEOTIDE)

    def test_ensembl_accession_types_are_classified(self) -> None:
        self.assertEqual(parse_input("ENSG00000141510").identifier_kind, IdentifierKind.ENSEMBL_GENE)
        self.assertEqual(parse_input("ENST00000269305").identifier_kind, IdentifierKind.ENSEMBL_TRANSCRIPT)
        self.assertEqual(parse_input("ENSP00000269305").identifier_kind, IdentifierKind.ENSEMBL_PROTEIN)

    def test_natural_language_question_parses_as_free_text(self) -> None:
        parsed = parse_input("What is the biological function of TP53 in Homo sapiens?")
        self.assertEqual(parsed.kind, QueryKind.FREE_TEXT)
        self.assertTrue(parsed.is_natural_language)

    def test_gene_symbol_organism_hint_is_parsed(self) -> None:
        parsed = parse_input("TP53 [Homo sapiens]")
        self.assertEqual(parsed.kind, QueryKind.GENE_SYMBOL)
        self.assertEqual(parsed.query, "TP53")
        self.assertEqual(parsed.organism_hint, "Homo sapiens")

    def test_needs_organism_disambiguation_only_for_bare_gene_symbols(self) -> None:
        self.assertTrue(needs_organism_disambiguation("TP53"))
        self.assertFalse(needs_organism_disambiguation("TP53 [Homo sapiens]"))
        self.assertFalse(needs_organism_disambiguation("P04637"))
        self.assertFalse(needs_organism_disambiguation(">seq\nMEEPQSDPSVEPPLSQETFSDLWKLLPEN"))

    def test_accession_organism_hint_is_parsed(self) -> None:
        parsed = parse_input("ENSG00000141510 (Homo sapiens)")
        self.assertEqual(parsed.kind, QueryKind.ACCESSION)
        self.assertEqual(parsed.query, "ENSG00000141510")
        self.assertEqual(parsed.organism_hint, "Homo sapiens")

    def test_malformed_ensembl_identifier_is_not_treated_as_gene_symbol(self) -> None:
        parsed = parse_input("ENSG_FAKE_000000001")
        self.assertEqual(parsed.kind, QueryKind.ACCESSION)
        self.assertEqual(parsed.identifier_issue, "malformed_ensembl_identifier")

    def test_gibberish_identifier_is_not_treated_as_gene_symbol(self) -> None:
        parsed = parse_input("XYZ_NOT_REAL_123")
        self.assertNotEqual(parsed.kind, QueryKind.GENE_SYMBOL)
        self.assertEqual(parsed.kind, QueryKind.ACCESSION)
        self.assertEqual(parsed.identifier_kind, IdentifierKind.UNKNOWN)

    def test_multigene_sentence_is_not_treated_as_gene_symbol(self) -> None:
        parsed = parse_input("Compare the roles of APOE4, TREM2, and microglia in Alzheimer's disease progression.")
        self.assertEqual(parsed.kind, QueryKind.FREE_TEXT)
        self.assertTrue(parsed.is_natural_language)

    def test_iupac_dna_is_not_misclassified_as_protein(self) -> None:
        sequence = "ATGGCNRYKMSWBDHVNATGGCCATTGTAATGGGCCGCTGAAAGGGTGCCCGATAG"
        self.assertEqual(detect_sequence_type(sequence), SequenceType.DNA)

        parsed = parse_input(f">iupac_dna\n{sequence}")
        self.assertEqual(parsed.kind, QueryKind.FASTA)
        self.assertEqual(parsed.sequence_type, SequenceType.DNA)

    def test_short_ambiguous_dna_raw_sequence_is_accepted(self) -> None:
        parsed = parse_input("nnnatgryswkmbdhvn")
        self.assertEqual(parsed.kind, QueryKind.RAW_SEQUENCE)
        self.assertEqual(parsed.sequence_type, SequenceType.DNA)


if __name__ == "__main__":
    unittest.main()
