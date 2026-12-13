from __future__ import annotations

import unittest

from bioagent.research import intent_contract
from bioagent.research.intent_contract import (
    ALLOWED_PAPER_TYPES,
    ALLOWED_REQUIRED_GATES,
    REQUIRED_GATES_BY_PAPER_TYPE,
    ManuscriptIntentContract,
    gates_for_paper_type,
    parse_hermes_intent_contract,
)


class ManuscriptIntentContractTests(unittest.TestCase):
    def test_explicit_novelty_detection_treats_preprint_as_format_not_opt_in(self) -> None:
        self.assertFalse(
            intent_contract.explicit_novelty_requested(
                "Build a preprint-level synthesis around TP53, metabolic stress, ferroptosis, and tumor suppression."
            )
        )
        self.assertFalse(
            intent_contract.explicit_novelty_requested(
                "Write a cited research paper reviewing APOE epsilon 4 and Alzheimer disease risk."
            )
        )

    def test_explicit_novelty_detection_accepts_original_or_novelty_claims(self) -> None:
        self.assertTrue(intent_contract.explicit_novelty_requested("Assess whether this sequence is novel."))
        self.assertTrue(intent_contract.explicit_novelty_requested("Generate an original research preprint claiming a new mechanism."))

    def test_literature_review_contract_disables_novelty_gate(self) -> None:
        contract = ManuscriptIntentContract.from_payload(
            {
                "paper_type": "literature_review",
                "novelty_status": "established_known_topic",
                "novelty_required": False,
                "should_execute_pipeline": False,
                "required_gates": ["style_within_range"],
                "classification_queries": ["APOE epsilon 4 Alzheimer disease risk meta analysis"],
                "rationale": "The prompt requests a grounded review of an established association.",
            }
        )

        self.assertEqual(contract.paper_type, "literature_review")
        self.assertEqual(contract.novelty_status, "established_known_topic")
        self.assertFalse(contract.novelty_required)
        self.assertFalse(contract.should_execute_pipeline)
        self.assertEqual(contract.required_gates, REQUIRED_GATES_BY_PAPER_TYPE["literature_review"])
        self.assertIn("resolved_evidence_present", contract.required_gates)
        self.assertEqual(contract.raw_contract["required_gates"], ["style_within_range"])
        self.assertEqual(contract.classification_queries, ["APOE epsilon 4 Alzheimer disease risk meta analysis"])
        self.assertEqual(contract.classification_status, "classified")
        self.assertFalse(contract.blocks_manuscript)

    def test_required_gates_are_deterministic_for_same_classification(self) -> None:
        base_payload = {
            "paper_type": "literature_review",
            "novelty_status": "established_known_topic",
            "novelty_required": False,
            "should_execute_pipeline": False,
            "classification_queries": ["APOE epsilon 4 Alzheimer disease risk meta analysis"],
            "rationale": "Known-topic review.",
        }
        first = ManuscriptIntentContract.from_payload({**base_payload, "required_gates": ["style_within_range"]})
        second = ManuscriptIntentContract.from_payload({**base_payload, "required_gates": ["citations_valid"]})

        self.assertEqual(first.required_gates, second.required_gates)
        self.assertEqual(first.required_gates, gates_for_paper_type("literature_review", novelty_required=False))

    def test_every_paper_type_uses_code_owned_required_gates(self) -> None:
        evidence_types = ALLOWED_PAPER_TYPES - {"feasibility_or_review_plan"}
        self.assertEqual(set(REQUIRED_GATES_BY_PAPER_TYPE), ALLOWED_PAPER_TYPES)

        for paper_type in sorted(ALLOWED_PAPER_TYPES):
            with self.subTest(paper_type=paper_type):
                contract = ManuscriptIntentContract.from_payload(
                    {
                        "paper_type": paper_type,
                        "novelty_status": "unknown",
                        "novelty_required": False,
                        "should_execute_pipeline": paper_type in {"original_research", "analysis_report"},
                        "required_gates": ["style_within_range"],
                        "rationale": f"Classified as {paper_type}.",
                    }
                )

                self.assertEqual(contract.required_gates, REQUIRED_GATES_BY_PAPER_TYPE[paper_type])
                self.assertIn("intent_classification_complete", contract.required_gates)
                self.assertTrue(set(contract.required_gates).issubset(ALLOWED_REQUIRED_GATES))
                if paper_type in evidence_types:
                    self.assertIn("resolved_evidence_present", contract.required_gates)
                else:
                    self.assertNotIn("resolved_evidence_present", contract.required_gates)

    def test_novel_preprint_contract_requires_novelty_gate(self) -> None:
        contract = ManuscriptIntentContract.from_payload(
            {
                "paper_type": "novel_synthesis_preprint",
                "novelty_status": "unknown",
                "novelty_required": True,
                "should_execute_pipeline": False,
                "required_gates": ["resolved_evidence_present", "novelty_supported"],
                "rationale": "The prompt asks Godsgate to claim a new mechanism.",
            }
        )

        self.assertEqual(contract.paper_type, "novel_synthesis_preprint")
        self.assertTrue(contract.novelty_required)
        self.assertIn("novelty_supported", contract.required_gates)
        self.assertIn("results_consistent", contract.required_gates)

    def test_novelty_gate_is_removed_when_novelty_is_not_required(self) -> None:
        contract = ManuscriptIntentContract.from_payload(
            {
                "paper_type": "novel_synthesis_preprint",
                "novelty_status": "review_only",
                "novelty_required": False,
                "should_execute_pipeline": False,
                "required_gates": ["novelty_supported"],
                "rationale": "Novel paper type without a novelty claim.",
            }
        )

        self.assertNotIn("novelty_supported", contract.required_gates)
        self.assertIn("results_consistent", contract.required_gates)

    def test_malformed_hermes_payload_becomes_invalid_contract(self) -> None:
        contract = parse_hermes_intent_contract(
            {
                "paper_type": "review",
                "novelty_status": "brand_new",
                "novelty_required": "sometimes",
            }
        )

        self.assertEqual(contract.classification_status, "invalid")
        self.assertTrue(contract.blocks_manuscript)
        self.assertIn("hermes_intent_classification_invalid", contract.blocking_issues)
        self.assertEqual(contract.required_gates, ["intent_classification_complete"])

    def test_unavailable_hermes_contract_uses_release_blocker_and_intent_gate(self) -> None:
        contract = ManuscriptIntentContract.unavailable()

        self.assertEqual(contract.classification_status, "unavailable")
        self.assertTrue(contract.blocks_manuscript)
        self.assertEqual(contract.required_gates, ["intent_classification_complete"])
        self.assertEqual(contract.blocking_issues, ["hermes_required_unavailable"])


if __name__ == "__main__":
    unittest.main()
