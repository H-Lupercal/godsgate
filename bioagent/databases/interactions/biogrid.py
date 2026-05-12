from __future__ import annotations

from bioagent.databases.common import SeededConnector


class BioGRIDConnector(SeededConnector):
    name = "biogrid"
    accepted_inputs = ["gene", "protein", "interaction"]
    output_types = ["source_record", "claim_record"]
    trust_level = "experimental"
    provider = "BioGRID"
    database_name = "BioGRID"
    base_url = "https://thebiogrid.org/search.php?search="
    source_note = "Curated physical and genetic interaction evidence."
    trust_score = 0.91
    claim_template = "{database_name} provides curated interaction evidence for {query}."
    specialty = "interaction"
    routed_subreason = "curated_interaction_evidence"

    def can_handle(self, task) -> float:
        if task.task_intent == "interaction_network_lookup":
            return 1.0
        return 0.0
