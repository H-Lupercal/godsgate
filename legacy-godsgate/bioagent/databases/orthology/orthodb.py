from __future__ import annotations

from bioagent.databases.common import SeededConnector


class OrthoDBConnector(SeededConnector):
    name = "orthodb"
    accepted_inputs = ["gene", "protein", "orthology"]
    output_types = ["source_record", "claim_record"]
    trust_level = "curated"
    provider = "OrthoDB"
    database_name = "OrthoDB"
    base_url = "https://www.orthodb.org/?query="
    source_note = "Curated orthology context."
    trust_score = 0.9
    claim_template = "{database_name} provides curated orthology context for {query}."
    specialty = "orthology"
    routed_subreason = "curated_orthology"
    overlap_group = "orthology_secondary"
    fallback_tier = "primary"

    def can_handle(self, task) -> float:
        if task.task_intent == "orthology_lookup":
            return 1.0
        return 0.0
