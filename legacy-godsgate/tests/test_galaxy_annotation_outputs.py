from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from bioagent.pipeline.galaxy_outputs import normalize_dynamic_galaxy_outputs


class GalaxyAnnotationOutputTests(unittest.TestCase):
    def test_prokaryotic_annotation_outputs_are_normalized_to_stable_roles(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            raw_gff = root / "raw.gff3"
            raw_proteins = root / "raw.faa"
            raw_summary = root / "raw.txt"
            gff_text = "##gff-version 3\ncontig1\tBakta\tgene\t1\t9\t.\t+\t.\tID=gene1\n"
            proteins_text = ">gene1\nMSTNPKPQR\n"
            summary_text = "Bakta annotated 1 CDS\n"
            raw_gff.write_text(gff_text, encoding="utf-8")
            raw_proteins.write_text(proteins_text, encoding="utf-8")
            raw_summary.write_text(summary_text, encoding="utf-8")

            summary = normalize_dynamic_galaxy_outputs(
                {
                    "analysis_subtype": "genome_annotation_prokaryotic",
                    "input_files": {"genome_fasta": str(root / "genome.fna")},
                    "expected_output_roles": ["annotation_gff", "proteins_fasta", "summary"],
                },
                output_dir=root / "normalized",
                provenance={"server_name": "base", "job_id": "job-1"},
                downloaded_outputs={
                    "annotation_gff": str(raw_gff),
                    "proteins_fasta": str(raw_proteins),
                    "summary": str(raw_summary),
                },
            )

            artifacts = summary["artifacts"]
            self.assertEqual(Path(artifacts["annotation_gff"]).read_text(encoding="utf-8"), gff_text)
            self.assertEqual(Path(artifacts["proteins_fasta"]).read_text(encoding="utf-8"), proteins_text)
            self.assertEqual(Path(artifacts["summary"]).read_text(encoding="utf-8"), summary_text)
            self.assertEqual(summary["methods_provenance"]["analysis_origin"], "downloaded_galaxy_outputs")


if __name__ == "__main__":
    unittest.main()
