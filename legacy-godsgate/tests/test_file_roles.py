from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from bioagent.research.file_roles import detect_file_role, detect_roles, route_eligibility


class FileRoleDetectionTests(unittest.TestCase):
    def test_detects_sequence_and_annotation_roles(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            fixtures = {
                "genome.fna": ("genome_fasta", ">chr1\nATGCGTACGTAGCTAGCTAGCTAGCTANNN\n"),
                "protein.faa": ("protein_fasta", ">prot\nMEEPQSDPSVEPPLSQETFSDLWKLLPEN\n"),
                "reads.fastq": ("fastq", "@r1\nACGTACGT\n+\nFFFFFFFF\n"),
                "genes.gff3": ("gff_gtf", "##gff-version 3\nchr1\t.\tgene\t1\t10\t.\t+\t.\tID=gene1\n"),
                "variants.vcf": ("vcf", "##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n"),
            }

            for name, (role, content) in fixtures.items():
                path = root / name
                path.write_text(content, encoding="utf-8")
                detected = detect_file_role(path)
                self.assertEqual(detected.role, role, name)
                self.assertFalse(detected.ambiguous, name)
                self.assertGreaterEqual(detected.confidence, 0.85, name)

    def test_detects_binary_magic_roles(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            fixtures = {
                "alignments.bam": ("bam", b"BAM\1fixture"),
                "matrix.h5ad": ("anndata_h5ad", b"\x89HDF\r\n\x1a\nfixture"),
                "plot.png": ("image", b"\x89PNG\r\n\x1a\nfixture"),
                "photo.jpg": ("image", b"\xff\xd8\xfffixture"),
                "image.tif": ("image", b"II*\x00fixture"),
            }

            for name, (role, payload) in fixtures.items():
                path = root / name
                path.write_bytes(payload)
                detected = detect_file_role(path)
                self.assertEqual(detected.role, role, name)
                self.assertFalse(detected.ambiguous, name)
                self.assertGreaterEqual(detected.confidence, 0.85, name)

    def test_distinguishes_count_matrix_from_sample_sheet(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            count_matrix = root / "counts.tsv"
            sample_sheet = root / "samples.tsv"
            count_matrix.write_text("gene_id\tcontrol_1\tstress_1\nGeneA\t10\t20\nGeneB\t30\t5\n", encoding="utf-8")
            sample_sheet.write_text("sample_id\tcondition\ncontrol_1\tcontrol\nstress_1\tstress\n", encoding="utf-8")

            count_detection = detect_file_role(count_matrix)
            sample_detection = detect_file_role(sample_sheet)

        self.assertEqual(count_detection.role, "count_matrix")
        self.assertEqual(sample_detection.role, "sample_sheet")
        self.assertFalse(count_detection.ambiguous)
        self.assertFalse(sample_detection.ambiguous)

    def test_unknown_and_short_fasta_are_flagged_ambiguous(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            unknown = root / "notes.txt"
            short_fasta = root / "short.fa"
            unknown.write_text("this is not a supported bioinformatics input\n", encoding="utf-8")
            short_fasta.write_text(">tiny\nATGC\n", encoding="utf-8")

            unknown_detection = detect_file_role(unknown)
            short_detection = detect_file_role(short_fasta)

        self.assertEqual(unknown_detection.role, "unknown")
        self.assertTrue(unknown_detection.ambiguous)
        self.assertEqual(short_detection.role, "genome_fasta")
        self.assertTrue(short_detection.ambiguous)

    def test_route_eligibility_pairs_count_matrix_and_sample_sheet_for_galaxy(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            count_matrix = root / "counts.tsv"
            sample_sheet = root / "samples.tsv"
            protein = root / "protein.faa"
            garbage = root / "garbage.bin"
            count_matrix.write_text("gene_id\tcontrol_1\tstress_1\nGeneA\t10\t20\nGeneB\t30\t5\n", encoding="utf-8")
            sample_sheet.write_text("sample_id\tcondition\ncontrol_1\tcontrol\nstress_1\tstress\n", encoding="utf-8")
            protein.write_text(">prot\nMEEPQSDPSVEPPLSQETFSDLWKLLPEN\n", encoding="utf-8")
            garbage.write_bytes(b"not a recognized input")

            detections = detect_roles([count_matrix, sample_sheet, protein, garbage])
            eligibility = route_eligibility(detections)

        self.assertTrue(eligibility["count_matrix"]["galaxy"])
        self.assertTrue(eligibility["sample_sheet"]["galaxy"])
        self.assertTrue(eligibility["protein_fasta"]["local"])
        self.assertFalse(eligibility["unknown"]["galaxy"])
        self.assertTrue(eligibility["unknown"]["ambiguous"])


if __name__ == "__main__":
    unittest.main()
