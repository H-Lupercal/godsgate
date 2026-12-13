from __future__ import annotations

import unittest
from unittest.mock import patch

from bioagent.config import Settings, settings_to_toml
from bioagent.controller import AutonomousBioPipeline
from bioagent.integrations.bionemo_nim import parse_complex_response
from bioagent.integrations.design_mode import parse_design_candidates
from bioagent.integrations.function_prediction import parse_function_prediction_output
from bioagent.models import LocalizationPrediction
from bioagent.research.execution import build_capability_status
from bioagent.tools.registry import build_tool_registry


class AiModelToolsExecutionTests(unittest.TestCase):
    def test_settings_round_trip_includes_ai_model_sections(self) -> None:
        settings = Settings.load("configs/system.example.toml")
        rendered = settings_to_toml(settings)

        for section in (
            "[protein_features]",
            "[function_prediction]",
            "[bionemo]",
            "[structure_prediction]",
            "[esm]",
            "[esm_atlas]",
            "[local_complex]",
            "[design_mode]",
            "[alphafold3]",
            "[track_only]",
        ):
            self.assertIn(section, rendered)

    def test_manifest_exposes_ai_model_tools(self) -> None:
        registry = build_tool_registry(AutonomousBioPipeline(Settings()))
        manifest = registry.manifest()
        names = {item["name"] for item in manifest}

        self.assertIn("get_hosted_setup_status", names)
        self.assertIn("repair_hosted_setup", names)
        setup = registry.call("get_hosted_setup_status")
        self.assertIn("providers", setup)
        self.assertNotIn("token_value", str(setup))
        repair = next(item for item in manifest if item["name"] == "repair_hosted_setup")
        self.assertEqual(
            set(repair["input_schema"]["properties"]),
            {"provider", "action"},
        )
        self.assertNotIn("secret", str(repair).lower())

        for name in (
            "predict_membrane_topology",
            "predict_signal_peptide",
            "predict_subcellular_localization",
            "predict_enzyme_function",
            "predict_complex_affinity",
            "predict_structure_nim",
            "score_genomic_variant",
            "predict_protein_structure",
            "embed_protein_sequence",
            "fetch_metagenomic_structure",
            "predict_complex_local",
            "design_protein_backbone",
            "design_protein_sequence",
            "dock_ligand",
            "predict_complex_alphafold3",
        ):
            self.assertIn(name, names)

        esm_atlas = next(item for item in manifest if item["name"] == "fetch_metagenomic_structure")
        self.assertEqual(
            {error["type"] for error in esm_atlas["errors"]},
            {"ModelServiceDisabledError", "ModelServiceNotFoundError", "ModelServiceRequestError"},
        )

    def test_default_capability_status_blocks_ai_model_tools_honestly(self) -> None:
        with patch("bioagent.agent.hermes_inference.HermesInferenceClient.readiness_probe", return_value={"ok": False}):
            status = build_capability_status(Settings())

        self.assertEqual(status["protein_topology"]["blocker"], "disabled")
        self.assertEqual(status["function_prediction_ec"]["blocker"], "license_not_accepted")
        self.assertEqual(status["complex_affinity_boltz2_nim"]["blocker"], "disabled")
        self.assertEqual(status["structure_prediction"]["blocker"], "disabled")
        self.assertEqual(status["protein_embeddings_esm"]["blocker"], "disabled")
        self.assertEqual(status["complex_prediction_boltz2_local"]["blocker"], "disabled")
        self.assertEqual(status["protein_design_rfdiffusion"]["blocker"], "unsafe_design_mode_disabled")
        self.assertEqual(status["complex_prediction_alphafold3"]["blocker"], "disabled")
        self.assertEqual(status["pathology_imaging_gigatime"]["blocker"], "disabled")

    def test_controller_wraps_mocked_prediction_as_model_evidence(self) -> None:
        pipeline = AutonomousBioPipeline(Settings())

        class FakeProteinFeatures:
            def predict_localization(self, sequence: str, sequence_id: str = "query") -> LocalizationPrediction:
                return LocalizationPrediction(
                    sequence_id=sequence_id,
                    top_localization="Extracellular",
                    likelihoods={"Extracellular": 0.91},
                    probability=0.91,
                    model_version="fixture",
                    source_url="https://example.test/deeploc",
                )

        pipeline.protein_features = FakeProteinFeatures()
        record = pipeline.predict_subcellular_localization("MKTLLILAV", "seq1")

        self.assertEqual(record["tool"], "predict_subcellular_localization")
        self.assertEqual(record["claim_tier"], "predicted_high")
        self.assertEqual(record["prediction"]["top_localization"], "Extracellular")

    def test_parsers_preserve_scores_and_hypothesis_candidates(self) -> None:
        complex_prediction = parse_complex_response(
            {
                "structures": [
                    {
                        "format": "mmcif",
                        "structure": "data_complex\n_atom_site.id 1\n",
                    }
                ],
                "confidence_scores": [80, 70],
                "affinity_pred_value": -8.2,
                "affinity_probability_binary": 0.73,
            },
            components=[{"id": "A", "sequence": "MKT"}],
        )
        function_prediction = parse_function_prediction_output("ec_number,score\n1.1.1.1,0.88\n", sequence_id="seq1")
        design = parse_design_candidates('{"candidates":[{"sequence":"MKT","candidate_id":"c1"}]}', method="ProteinMPNN")

        self.assertAlmostEqual(complex_prediction.mean_confidence or 0, 0.75)
        self.assertAlmostEqual(complex_prediction.affinity_pred_value or 0, -8.2)
        self.assertEqual(function_prediction.ec_numbers, ["1.1.1.1"])
        self.assertEqual(design[0].candidate_id, "c1")


if __name__ == "__main__":
    unittest.main()
