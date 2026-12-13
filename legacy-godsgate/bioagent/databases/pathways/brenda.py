from __future__ import annotations

from bioagent.databases.common import SeededConnector


class BRENDAConnector(SeededConnector):
    name = "brenda"
    accepted_inputs = ["enzyme", "protein", "pathway", "ec"]
    output_types = ["source_record", "claim_record"]
    trust_level = "curated"
    provider = "BRENDA"
    database_name = "BRENDA"
    base_url = "https://www.brenda-enzymes.org/search_result.php?quicksearch="
    source_note = "Enzyme function, substrate, and kinetics context."
    trust_score = 0.93
    claim_template = "{database_name} provides enzyme-function and kinetics context for {query}."
    specialty = "enzyme"
    routed_subreason = "enzyme_kinetics"

    def can_handle(self, task) -> float:
        lowered = (task.normalized_query or "").lower()
        if task.task_intent == "enzyme_function_lookup" and any(term in lowered for term in ("glycosyl", "carbohydrate-active", "cell wall", "cazy", "protease", "peptidase", "caspase", "merops")):
            return 0.72
        if task.task_intent == "enzyme_function_lookup":
            return 1.0
        if task.task_intent == "pathway_lookup":
            return 0.58
        return 0.0
