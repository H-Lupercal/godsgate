from __future__ import annotations

from bioagent.databases.common import SeededConnector


class CAZyConnector(SeededConnector):
    name = "cazy"
    accepted_inputs = ["enzyme", "protein", "pathway", "glyco"]
    output_types = ["source_record", "claim_record"]
    trust_level = "curated"
    provider = "CAZy"
    database_name = "CAZy"
    base_url = "https://www.cazy.org/search?page=recherche&recherche="
    source_note = "Carbohydrate-active enzyme specialization."
    trust_score = 0.91
    claim_template = "{database_name} provides carbohydrate-active enzyme context for {query}."
    specialty = "glyco"
    routed_subreason = "carbohydrate_active_enzyme"

    def can_handle(self, task) -> float:
        lowered = (task.normalized_query or "").lower()
        if task.task_intent == "enzyme_function_lookup" and any(term in lowered for term in ("glycosyl", "carbohydrate-active", "cell wall", "cazy")):
            return 0.98
        if task.task_intent == "enzyme_function_lookup":
            return 0.52
        return 0.0
