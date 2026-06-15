from __future__ import annotations

import unittest

from bioagent.models import BlastHit, EntityEvidence, SequenceRecord, SequenceType
from bioagent.pipeline.inference import _inference_quality


class InferenceQualityScopeTests(unittest.TestCase):
    def _record(self) -> SequenceRecord:
        return SequenceRecord(
            identifier="P61626",
            sequence="MKALIVLGLVLLSVTVQGKVFERCELARTLKRLGMDGYRGISLANWMCLAKWESGYNTRATNYNAGDRSTDYGIFQINSRYWCNDGKTPGAVNACHLSCSALLQDNIADAVACAKRVVRDPQGIRAWVAWRNRCQNRDVRQYVQGCGV",
            sequence_type=SequenceType.PROTEIN,
            organism="Homo sapiens",
            source="uniprot",
        )

    def _hit(self) -> BlastHit:
        return BlastHit(
            accession="LYZ_LOCAL_PANEL",
            description="lysozyme C curated local panel hit",
            organism="Homo sapiens",
            identity=99.0,
            coverage=95.0,
            evalue=1e-80,
            bitscore=250.0,
            source_program="blastp",
            annotations={"execution_backend": "local_blast", "remote": False},
        )

    def _entity(self) -> EntityEvidence:
        return EntityEvidence(
            entity_id="P61626",
            entity_type="protein",
            canonical_name="lysozyme C",
            confidence=0.97,
            source="uniprot",
        )

    def test_search_space_limited_downgrades_summary_without_lowering_identity_confidence(self) -> None:
        quality = _inference_quality(
            record=self._record(),
            hits=[self._hit()],
            domains=[],
            entity_evidence=self._entity(),
            evidence_state={"search_space_limited": True},
        )

        self.assertTrue(quality["search_space_limited"])
        self.assertTrue(quality["summary_downgraded"])
        self.assertIn("limited_search_space", quality["downgrade_reasons"])
        self.assertFalse(quality["environment_limited"])

    def test_confident_entity_without_scope_limit_keeps_old_summary_downgrade_rule(self) -> None:
        quality = _inference_quality(
            record=self._record(),
            hits=[self._hit()],
            domains=[],
            entity_evidence=self._entity(),
            evidence_state={},
        )

        self.assertFalse(quality["search_space_limited"])
        self.assertFalse(quality["summary_downgraded"])
        self.assertNotIn("limited_search_space", quality["downgrade_reasons"])

    def test_remote_timeout_shape_does_not_mark_search_space_limited(self) -> None:
        quality = _inference_quality(
            record=self._record(),
            hits=[],
            domains=[],
            entity_evidence=None,
            evidence_state={"environment_limited": True},
        )

        self.assertFalse(quality["search_space_limited"])
        self.assertTrue(quality["environment_limited"])
        self.assertIn("environment_limited", quality["downgrade_reasons"])


if __name__ == "__main__":
    unittest.main()
