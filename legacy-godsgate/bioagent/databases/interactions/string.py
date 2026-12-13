from __future__ import annotations

from bioagent.databases.common import SeededConnector


class STRINGConnector(SeededConnector):
    name = "string"
    accepted_inputs = ["gene", "protein", "interaction"]
    output_types = ["source_record", "claim_record"]
    trust_level = "predicted"
    provider = "STRING"
    database_name = "STRING"
    base_url = "https://string-db.org/cgi/search?search="
    source_note = "Association and interaction network context; predictive evidence should be treated cautiously."
    trust_score = 0.8
    claim_template = "{database_name} suggests interaction-network context for {query}."
    confidence = "low"
    paper_section = "Discussion"

    def can_handle(self, task) -> float:
        if task.task_intent == "interaction_network_lookup":
            return 1.0
        if task.task_intent == "protein_function":
            return 0.48
        return 0.0
