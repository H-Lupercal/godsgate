from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from bioagent.models import FunctionHypothesis, PipelineState, SequenceRecord, SequenceType
from bioagent.pipeline.reporting import write_report


class ReportProvenanceTests(unittest.TestCase):
    def test_report_splits_function_synthesis_homology_and_database_provenance(self) -> None:
        with tempfile.TemporaryDirectory(prefix="godsgate-report-provenance-") as tempdir:
            state = PipelineState(
                run_id="report-provenance-test",
                input_value="P61626",
                started_at=PipelineState.now_iso(),
                output_dir=tempdir,
            )
            record = SequenceRecord(
                identifier="P61626",
                sequence="MKALIVLGLVLLSVTVQGKVFERCELARTLKRLGMDGYRGISLANWMCLAKWESGYNTRATNYNAGDRSTDYGIFQINSRYWCNDGKTPGAVNACHLSCSALLQDNIADAVACAKRVVRDPQGIRAWVAWRNRCQNRDVRQYVQGCGV",
                sequence_type=SequenceType.PROTEIN,
                organism="Homo sapiens",
                source="uniprot",
            )
            inference = FunctionHypothesis(
                summary="Likely lysozyme C.",
                confidence=0.97,
                rationale=["Entity identity is supported by accession metadata."],
                source="heuristic",
            )
            provenance = {
                "function_inference": {"source": "heuristic"},
                "report_synthesis": {"source": "template"},
                "homology_backend": ["local_blast"],
                "database_scope": {
                    "scientific_quality": "curated_panel",
                    "record_count": 3,
                    "publication_ready": False,
                    "label": "curated_panel (3 records, not publication-ready)",
                },
            }

            paths = write_report(
                state,
                record,
                {"length": len(record.sequence), "gc_content": "n/a"},
                {"hits": [], "search_provenance": []},
                {"ranked_hits": [], "consensus_terms": []},
                [],
                inference,
                inference_quality={
                    "search_space_limited": True,
                    "summary_downgraded": True,
                    "downgrade_reasons": ["limited_search_space"],
                },
                provenance=provenance,
            )

            markdown = Path(paths["markdown"]).read_text(encoding="utf-8")
            payload = json.loads(Path(paths["json"]).read_text(encoding="utf-8"))

            self.assertIn("- Function inference source: `heuristic`", markdown)
            self.assertIn("- Report synthesis source: `template`", markdown)
            self.assertIn("- Homology backend: `local_blast`", markdown)
            self.assertIn("- Database scope: `curated_panel (3 records, not publication-ready)`", markdown)
            self.assertIn("Homology search scope was limited", markdown)
            self.assertEqual(payload["provenance"]["function_inference"]["source"], "heuristic")
            self.assertEqual(payload["provenance"]["report_synthesis"]["source"], "template")
            self.assertEqual(payload["provenance"]["homology_backend"], ["local_blast"])
            self.assertEqual(payload["provenance"]["database_scope"]["scientific_quality"], "curated_panel")

    def test_report_surfaces_readiness_tiers_and_candidate_novelty_annotation(self) -> None:
        with tempfile.TemporaryDirectory(prefix="godsgate-report-readiness-") as tempdir:
            state = PipelineState(
                run_id="report-readiness-test",
                input_value="P61626",
                started_at=PipelineState.now_iso(),
                output_dir=tempdir,
            )
            record = SequenceRecord(
                identifier="P61626",
                sequence="MKALIVLGLVLLSVTVQGKVFERCELARTLKRLGMDGYRGISLANWMCLAKWESGYNTRATNYNAGDRSTDYGIFQINSRYWCNDGKTPGAVNACHLSCSALLQDNIADAVACAKRVVRDPQGIRAWVAWRNRCQNRDVRQYVQGCGV",
                sequence_type=SequenceType.PROTEIN,
                organism="Homo sapiens",
                source="uniprot",
            )
            inference = FunctionHypothesis(
                summary="Likely lysozyme C.",
                confidence=0.97,
                rationale=["Entity identity is supported by accession metadata."],
                source="heuristic",
            )

            paths = write_report(
                state,
                record,
                {"length": len(record.sequence), "gc_content": "n/a"},
                {"hits": [], "search_provenance": []},
                {"ranked_hits": [], "consensus_terms": []},
                [],
                inference,
                readiness_tiers={
                    "answer_ready": True,
                    "publication_grade": False,
                    "novelty_assessed": "candidate_within_scope",
                    "publication_blocking_reasons": ["limited_search_space"],
                    "novelty_requirements_to_establish": [
                        "Complete a publication-grade sequence similarity search against remote NCBI BLAST, an institutional full database, or a user-provided publication-ready reference database."
                    ],
                },
                novelty_annotation={
                    "status": "candidate_within_scope",
                    "scope": "curated_panel",
                    "note": "No broader novelty claim is established.",
                    "requirements_to_establish": [
                        "Complete a publication-grade sequence similarity search against remote NCBI BLAST, an institutional full database, or a user-provided publication-ready reference database."
                    ],
                },
            )

            markdown = Path(paths["markdown"]).read_text(encoding="utf-8")
            payload = json.loads(Path(paths["json"]).read_text(encoding="utf-8"))

            self.assertIn("## Readiness & Novelty", markdown)
            self.assertIn("- Answer ready: `true`", markdown)
            self.assertIn("- Publication grade: `false`", markdown)
            self.assertIn("- Novelty: `candidate_within_scope`", markdown)
            self.assertIn("limited_search_space", markdown)
            self.assertIn("Complete a publication-grade sequence similarity search", markdown)
            self.assertEqual(payload["readiness_tiers"]["publication_grade"], False)
            self.assertEqual(
                payload["readiness_tiers"]["novelty_requirements_to_establish"],
                [
                    "Complete a publication-grade sequence similarity search against remote NCBI BLAST, an institutional full database, or a user-provided publication-ready reference database."
                ],
            )
            self.assertEqual(payload["novelty_annotation"]["status"], "candidate_within_scope")


if __name__ == "__main__":
    unittest.main()
