from __future__ import annotations

import unittest

from bioagent.research.intent_contract import ManuscriptIntentContract, parse_hermes_intent_contract


class ManuscriptIntentContractTests(unittest.TestCase):
    def test_literature_review_contract_disables_novelty_gate(self) -> None:
        contract = ManuscriptIntentContract.from_payload(
            {
                "paper_type": "literature_review",
                "novelty_status": "established_known_topic",
                "novelty_required": False,
                "should_execute_pipeline": False,
                "required_gates": ["resolved_evidence_present", "claims_supported", "citations_valid"],
                "classification_queries": ["APOE epsilon 4 Alzheimer disease risk meta analysis"],
                "rationale": "The prompt requests a grounded review of an established association.",
            }
        )

        self.assertEqual(contract.paper_type, "literature_review")
        self.assertEqual(contract.novelty_status, "established_known_topic")
        self.assertFalse(contract.novelty_required)
        self.assertFalse(contract.should_execute_pipeline)
        self.assertEqual(contract.required_gates, ["resolved_evidence_present", "claims_supported", "citations_valid"])
        self.assertEqual(contract.classification_queries, ["APOE epsilon 4 Alzheimer disease risk meta analysis"])
        self.assertEqual(contract.classification_status, "classified")
        self.assertFalse(contract.blocks_manuscript)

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
