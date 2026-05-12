import unittest

from protein_function_agent.utils.input_parser import InputValidationError
from protein_function_agent.tools.sequence_classifier import classify_sequence
from protein_function_agent.utils.normalization import normalize_user_input


class SequenceClassifierTests(unittest.TestCase):
    def test_classifies_coding_dna_and_translates(self) -> None:
        sequence = "ATG" + "GCT" * 40 + "TAA"

        result = classify_sequence(sequence)

        self.assertTrue(result.is_valid)
        self.assertEqual(result.probable_type, "dna")
        self.assertGreaterEqual(result.coding_plausibility, 0.8)
        self.assertTrue(result.translation_candidates)
        self.assertTrue(result.translation_candidates[0].protein_sequence.startswith("MAAA"))

    def test_classifies_protein_sequence(self) -> None:
        sequence = "MTEYKLVVVGAGGVGKSALTIQLIQNHFVDEYDPTIEDSYRKQV"

        result = classify_sequence(sequence)

        self.assertTrue(result.is_valid)
        self.assertEqual(result.probable_type, "protein")
        self.assertEqual(result.coding_plausibility, 1.0)

    def test_normalizer_keeps_short_gene_symbol_as_identifier(self) -> None:
        normalized = normalize_user_input("BRCA1")

        self.assertEqual(normalized.input_mode, "identifier")
        self.assertEqual(normalized.candidate_sequence_type, "unknown")

    def test_normalizes_clean_dna_input(self) -> None:
        normalized = normalize_user_input("ATGGCTGCTGCTTAA")

        self.assertEqual(normalized.input_mode, "sequence")
        self.assertEqual(normalized.candidate_sequence_type, "dna")
        self.assertEqual(normalized.normalized_value, "ATGGCTGCTGCTTAA")

    def test_normalizes_clean_rna_input(self) -> None:
        normalized = normalize_user_input("AUGGCGGCGUAA")

        self.assertEqual(normalized.input_mode, "sequence")
        self.assertEqual(normalized.candidate_sequence_type, "rna")
        self.assertEqual(normalized.normalized_value, "AUGGCGGCGUAA")

    def test_normalizes_clean_protein_input(self) -> None:
        normalized = normalize_user_input("MTEYKLVVVGAGGVGKSALTIQLIQNHFVDEYDPTIEDSYRKQV")

        self.assertEqual(normalized.input_mode, "sequence")
        self.assertEqual(normalized.candidate_sequence_type, "protein")
        self.assertEqual(normalized.normalized_value, "MTEYKLVVVGAGGVGKSALTIQLIQNHFVDEYDPTIEDSYRKQV")

    def test_normalizes_fasta_input(self) -> None:
        raw = ">example protein\nmteyklvvvgaggvgksaltiq\nliqnhfvdeydptiedsy"

        normalized = normalize_user_input(raw)

        self.assertEqual(normalized.input_mode, "sequence")
        self.assertEqual(normalized.candidate_sequence_type, "protein")
        self.assertEqual(normalized.normalized_value, "MTEYKLVVVGAGGVGKSALTIQLIQNHFVDEYDPTIEDSY")

    def test_rejects_multi_record_fasta_input(self) -> None:
        raw = ">first\nATGGCTGCTTAA\n>second\nATGCCGGAATAA"

        with self.assertRaises(InputValidationError) as context:
            normalize_user_input(raw)

        self.assertIn("Multiple sequence candidates detected", str(context.exception))

    def test_normalizes_lowercase_multiline_input(self) -> None:
        raw = "atggctgct\nccggaataa"

        normalized = normalize_user_input(raw)

        self.assertEqual(normalized.candidate_sequence_type, "dna")
        self.assertEqual(normalized.normalized_value, "ATGGCTGCTCCGGAATAA")

    def test_normalizes_input_with_spaces_and_numbering(self) -> None:
        raw = "1 atg gct gct ccg 12\n13 gaa taa 21"

        normalized = normalize_user_input(raw)

        self.assertEqual(normalized.candidate_sequence_type, "dna")
        self.assertEqual(normalized.normalized_value, "ATGGCTGCTCCGGAATAA")

    def test_extracts_sequence_from_surrounding_text(self) -> None:
        raw = "Here is the sequence: atg gct gct ccg gaa taa"

        normalized = normalize_user_input(raw)

        self.assertEqual(normalized.candidate_sequence_type, "dna")
        self.assertEqual(normalized.normalized_value, "ATGGCTGCTCCGGAATAA")

    def test_rejects_multiple_mixed_sequence_blocks(self) -> None:
        raw = "DNA: ATGGCTGCTCCGGAATAA\nProtein: MTEYKLVVVGAGGVGKSALTIQLIQNHF"

        with self.assertRaises(InputValidationError) as context:
            normalize_user_input(raw)

        self.assertIn("Multiple sequence candidates detected", str(context.exception))

    def test_truncated_sequence_marker_fails_validation(self) -> None:
        with self.assertRaises(InputValidationError) as context:
            normalize_user_input("ATGGCTGCT...")

        self.assertIn("appears truncated", str(context.exception))

    def test_invalid_mixed_garbage_fails_validation(self) -> None:
        with self.assertRaises(InputValidationError) as context:
            normalize_user_input("hello world 123 !!!")

        self.assertIn("recognizable DNA, RNA, or protein sequence", str(context.exception))

    def test_accession_input_behavior_is_unchanged(self) -> None:
        for value in ("BRCA1", "P01308", "NM_000546", "sp|P04637|P53_HUMAN"):
            with self.subTest(value=value):
                normalized = normalize_user_input(value)

                self.assertEqual(normalized.input_mode, "identifier")
                self.assertEqual(normalized.normalized_value, value)
                self.assertEqual(normalized.candidate_sequence_type, "unknown")


if __name__ == "__main__":
    unittest.main()
