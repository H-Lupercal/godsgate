from __future__ import annotations

import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from bioagent.config import Settings
from bioagent.controller import AutonomousBioPipeline
from bioagent.integrations.model_service import ModelBlocker, ModelServiceRequestError
from bioagent.integrations.alphamissense import AlphaMissenseClient
from bioagent.models import to_jsonable
from bioagent.tools.registry import build_tool_registry

from bioagent.research.model_evidence import (
    ClaimTier,
    HYPOTHESIS_ONLY_TOOLS,
    ModelEvidenceRecord,
    TierPolicy,
    build_model_evidence,
    gate_model_claim,
    validate_model_evidence,
    write_model_evidence_artifact,
)


class ModelEvidenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.policy = TierPolicy(
            high_classes=frozenset({"likely_pathogenic", "likely_benign"}),
            low_classes=frozenset({"ambiguous"}),
            high_score_min=0.564,
            low_score_max=0.34,
        )

    def test_gate_maps_verified_classes_to_prediction_tiers(self) -> None:
        pathogenic, blockers, warnings = gate_model_claim(
            confidence_value=0.91,
            calibration_class="likely_pathogenic",
            policy=self.policy,
        )
        benign, _, _ = gate_model_claim(
            confidence_value=0.12,
            calibration_class="likely_benign",
            policy=self.policy,
        )
        ambiguous, _, _ = gate_model_claim(
            confidence_value=0.44,
            calibration_class="ambiguous",
            policy=self.policy,
        )

        self.assertEqual(pathogenic, ClaimTier.PREDICTED_HIGH)
        self.assertEqual(benign, ClaimTier.PREDICTED_HIGH)
        self.assertEqual(ambiguous, ClaimTier.PREDICTED_LOW)
        self.assertEqual(blockers, [])
        self.assertEqual(warnings, [])

    def test_gate_handles_unknown_or_missing_confidence_honestly(self) -> None:
        unknown, blockers, warnings = gate_model_claim(
            confidence_value=0.77,
            calibration_class="surprising",
            policy=self.policy,
        )
        missing, missing_blockers, missing_warnings = gate_model_claim(
            confidence_value=None,
            calibration_class="",
            policy=self.policy,
        )

        self.assertEqual(unknown, ClaimTier.PREDICTED_LOW)
        self.assertEqual(blockers, [])
        self.assertIn("unrecognized_calibration_class:surprising", warnings)
        self.assertEqual(missing, ClaimTier.HYPOTHESIS)
        self.assertIn("model_confidence_missing", missing_blockers)
        self.assertEqual(missing_warnings, [])

    def test_gate_never_assigns_observed_to_model_outputs(self) -> None:
        for confidence in (None, 0.0, 0.2, 0.5, 0.9):
            for calibration_class in ("", "likely_pathogenic", "likely_benign", "ambiguous", "unknown"):
                tier, _, _ = gate_model_claim(
                    confidence_value=confidence,
                    calibration_class=calibration_class,
                    policy=self.policy,
                )
                self.assertNotEqual(tier, ClaimTier.OBSERVED)

    def test_build_model_evidence_round_trips_and_carries_gate_results(self) -> None:
        record = build_model_evidence(
            model="AlphaMissense",
            model_version="AlphaMissense canonical aa substitutions",
            tool="predict_variant_effect",
            input_ref={"uniprot_accession": "P04637", "protein_variant": "R175H"},
            prediction={
                "uniprot_accession": "P04637",
                "protein_variant": "R175H",
                "am_pathogenicity": 0.88,
                "am_class": "likely_pathogenic",
            },
            confidence_name="am_pathogenicity",
            confidence_value=0.88,
            calibration_class="likely_pathogenic",
            provenance={
                "backend": "alphamissense-dataset",
                "input_hash": "sha256:input",
                "executed_at": "2026-07-13T12:00:00Z",
                "source": "AlphaMissense",
                "source_url": "https://console.cloud.google.com/storage/browser/dm_alphamissense",
                "license": "CC-BY-NC-SA-4.0",
                "access_date": "2026-07-04",
                "dataset_version": "fixture",
            },
            policy=self.policy,
        )

        payload = record.to_dict()
        restored = ModelEvidenceRecord.from_dict(payload)

        self.assertEqual(record.claim_tier, ClaimTier.PREDICTED_HIGH.value)
        self.assertEqual(record.blockers, [])
        self.assertEqual(restored.to_dict(), payload)

    def test_source_record_is_predicted_not_observed_and_keeps_full_payload(self) -> None:
        record = build_model_evidence(
            model="AlphaMissense",
            model_version="fixture",
            tool="predict_variant_effect",
            input_ref={"uniprot_accession": "P04637", "protein_variant": "R175H"},
            prediction={"protein_variant": "R175H", "am_pathogenicity": 0.88, "am_class": "likely_pathogenic"},
            confidence_name="am_pathogenicity",
            confidence_value=0.88,
            calibration_class="likely_pathogenic",
            provenance={
                "backend": "alphamissense-dataset",
                "input_hash": "sha256:input",
                "executed_at": "2026-07-13T12:00:00Z",
                "source": "AlphaMissense",
                "source_url": "https://console.cloud.google.com/storage/browser/dm_alphamissense",
                "license": "CC-BY-NC-SA-4.0",
                "access_date": "2026-07-04",
                "dataset_version": "fixture",
            },
            policy=self.policy,
        )

        source = record.to_source_record()

        self.assertEqual(source.source_type, "model_prediction")
        self.assertEqual(source.provider, "AlphaMissense")
        self.assertEqual(source.database_name, "AlphaMissense")
        self.assertEqual(source.evidence_level, "predicted")
        self.assertIn("predicted, not observed", source.notes)
        self.assertIn("not for clinical", source.notes.lower())
        self.assertEqual(source.metadata["model_evidence"], record.to_dict())

    def test_write_model_evidence_artifact_writes_json_for_records_and_empty_lists(self) -> None:
        record = build_model_evidence(
            model="AlphaMissense",
            model_version="fixture",
            tool="predict_variant_effect",
            input_ref={"uniprot_accession": "P04637", "protein_variant": "R175H"},
            prediction={"protein_variant": "R175H", "am_pathogenicity": 0.88, "am_class": "likely_pathogenic"},
            confidence_name="am_pathogenicity",
            confidence_value=0.88,
            calibration_class="likely_pathogenic",
            provenance={
                "backend": "alphamissense-dataset",
                "input_hash": "sha256:input",
                "executed_at": "2026-07-13T12:00:00Z",
                "source": "AlphaMissense",
                "source_url": "",
                "license": "CC-BY-NC-SA-4.0",
                "access_date": "2026-07-04",
            },
            policy=self.policy,
        )
        with tempfile.TemporaryDirectory() as tempdir:
            path = Path(write_model_evidence_artifact([record], tempdir))
            empty_path = Path(write_model_evidence_artifact([], Path(tempdir) / "empty"))

            payload = json.loads(path.read_text(encoding="utf-8"))
            empty_payload = json.loads(empty_path.read_text(encoding="utf-8"))

        self.assertEqual(payload[0]["model"], "AlphaMissense")
        self.assertEqual(empty_payload, [])

    def test_validate_rejects_observed_model_evidence(self) -> None:
        record = self._build_record()
        record.claim_tier = ClaimTier.OBSERVED.value

        with self.assertRaisesRegex(ValueError, "observed"):
            validate_model_evidence(record)

    def test_hypothesis_only_tools_cannot_be_promoted_by_confidence(self) -> None:
        self.assertEqual(
            HYPOTHESIS_ONLY_TOOLS,
            frozenset(
                {
                    "embed_protein_sequence",
                    "design_protein_backbone",
                    "design_protein_sequence",
                    "dock_ligand",
                }
            ),
        )
        for tool in HYPOTHESIS_ONLY_TOOLS:
            with self.subTest(tool=tool):
                record = self._build_record(
                    tool=tool,
                    confidence_value=0.99,
                    calibration_class="likely_pathogenic",
                )
                self.assertEqual(record.claim_tier, ClaimTier.HYPOTHESIS.value)

    def test_embedding_without_confidence_remains_a_hypothesis(self) -> None:
        record = self._build_record(
            tool="embed_protein_sequence",
            confidence_value=None,
            calibration_class="",
        )

        self.assertEqual(record.claim_tier, ClaimTier.HYPOTHESIS.value)
        self.assertEqual(record.tool, "embed_protein_sequence")
        self.assertIn("model_confidence_missing", record.blockers)

    def test_non_finite_confidence_is_rejected(self) -> None:
        for confidence in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(confidence=confidence):
                with self.assertRaisesRegex(ValueError, "finite"):
                    self._build_record(confidence_value=confidence)

    def test_new_records_require_identity_and_execution_provenance(self) -> None:
        for field in ("model", "tool"):
            with self.subTest(field=field):
                kwargs = {field: ""}
                with self.assertRaisesRegex(ValueError, field):
                    self._build_record(**kwargs)

        for key in ("backend", "input_hash", "executed_at"):
            with self.subTest(provenance_key=key):
                provenance = self._provenance()
                provenance.pop(key)
                with self.assertRaisesRegex(ValueError, key):
                    self._build_record(provenance=provenance)

    def test_lookup_tools_preserve_fixture_identity_provenance_and_prediction_tiers(self) -> None:
        fixture_root = Path(__file__).parent / "fixtures" / "model_lookups"
        alphafold_metadata = json.loads(
            (fixture_root / "alphafold_prediction.json").read_text(encoding="utf-8")
        )
        alphafold_structure = (fixture_root / "alphafold_structure.cif").read_text(encoding="utf-8")
        esm_structure = (fixture_root / "esm_atlas_structure.pdb").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tempdir:
            predictions = Path(tempdir) / "alphamissense.tsv"
            predictions.write_text(
                "uniprot_id\tprotein_variant\tam_pathogenicity\tam_class\n"
                "P04637\tR175H\t0.88\tlikely_pathogenic\n",
                encoding="utf-8",
            )
            settings = Settings()
            settings.alphamissense.predictions_path = str(predictions)
            settings.alphamissense.dataset_version = "fixture-v1"
            settings.esm_atlas.enabled = True
            pipeline = AutonomousBioPipeline(settings)
            # This deterministic fixture explicitly exercises the legacy parser;
            # production pipeline construction routes AlphaMissense to Modal.
            pipeline.alphamissense = AlphaMissenseClient(settings.alphamissense)
            registry = build_tool_registry(pipeline)

            with patch(
                "bioagent.integrations.alphafold.http_get_json",
                return_value=alphafold_metadata,
            ), patch(
                "bioagent.integrations.alphafold.http_get_text",
                return_value=alphafold_structure,
            ):
                alphafold = to_jsonable(registry.call("fetch_alphafold_structure", accession="P69905"))
            alphamissense = registry.call(
                "predict_variant_effect",
                uniprot_accession="P04637",
                protein_variant="R175H",
            )
            with patch("bioagent.integrations.esm_atlas.http_get_text", return_value=esm_structure):
                esm_atlas = registry.call(
                    "fetch_metagenomic_structure",
                    identifier="MGYP002537940442",
                )

        self.assertEqual(alphafold["uniprot_accession"], "P69905")
        self.assertEqual(alphafold["model_version"], "6")
        self.assertEqual(alphafold["structure_format"], "cif")
        self.assertAlmostEqual(alphafold["mean_plddt"], 98.06)
        self.assertIn("model_v6.cif", alphafold["source_url"])

        self.assertEqual(alphamissense["input_ref"]["uniprot_accession"], "P04637")
        self.assertEqual(alphamissense["model_version"], "fixture-v1")
        self.assertEqual(alphamissense["claim_tier"], ClaimTier.PREDICTED_HIGH.value)
        self.assertEqual(alphamissense["provenance"]["license"], "CC-BY-NC-SA-4.0")
        alpha_source = ModelEvidenceRecord.from_dict(alphamissense).to_source_record()
        self.assertIn("not for clinical", alpha_source.notes.lower())

        self.assertEqual(esm_atlas["input_ref"]["query_id"], "MGYP002537940442")
        self.assertEqual(esm_atlas["model"], "ESMFold")
        self.assertEqual(esm_atlas["model_version"], "v0")
        self.assertEqual(esm_atlas["prediction"]["structure_format"], "pdb")
        self.assertAlmostEqual(esm_atlas["confidence_value"], 0.825)
        self.assertEqual(esm_atlas["claim_tier"], ClaimTier.PREDICTED_HIGH.value)

    def test_esmatlas_provider_failure_is_not_returned_as_structure_evidence(self) -> None:
        settings = Settings()
        settings.esm_atlas.enabled = True
        registry = build_tool_registry(AutonomousBioPipeline(settings))
        with patch(
            "bioagent.integrations.esm_atlas.http_get_text",
            side_effect=urllib.error.URLError("offline"),
        ):
            with self.assertRaises(ModelServiceRequestError) as caught:
                registry.call("fetch_metagenomic_structure", identifier="MGYP002537940442")

        self.assertEqual(caught.exception.blocker, ModelBlocker.PROVIDER_UNAVAILABLE.value)

    def _build_record(self, **overrides: object) -> ModelEvidenceRecord:
        values: dict[str, object] = {
            "model": "fixture-model",
            "model_version": "1.0",
            "tool": "predict_variant_effect",
            "input_ref": {"sequence_id": "seq1"},
            "prediction": {"score": 0.9},
            "confidence_name": "score",
            "confidence_value": 0.9,
            "calibration_class": "likely_pathogenic",
            "provenance": self._provenance(),
            "policy": self.policy,
        }
        values.update(overrides)
        return build_model_evidence(**values)  # type: ignore[arg-type]

    @staticmethod
    def _provenance() -> dict[str, object]:
        return {
            "backend": "fixture-backend",
            "input_hash": "sha256:input",
            "executed_at": "2026-07-13T12:00:00Z",
        }


if __name__ == "__main__":
    unittest.main()
