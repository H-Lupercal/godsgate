from __future__ import annotations

from bioagent.databases.common import SeededConnector


class MEROPSConnector(SeededConnector):
    name = "merops"
    accepted_inputs = ["enzyme", "protein", "protease"]
    output_types = ["source_record", "claim_record"]
    trust_level = "curated"
    provider = "MEROPS"
    database_name = "MEROPS"
    base_url = "https://www.ebi.ac.uk/merops/search.shtml?q="
    source_note = "Protease and peptidase specialization."
    trust_score = 0.9
    claim_template = "{database_name} provides protease and peptidase context for {query}."
    specialty = "protease"
    routed_subreason = "protease_specialization"

    def can_handle(self, task) -> float:
        lowered = (task.normalized_query or "").lower()
        if task.task_intent == "enzyme_function_lookup" and any(term in lowered for term in ("protease", "peptidase", "caspase", "merops")):
            return 0.97
        if task.task_intent == "enzyme_function_lookup":
            return 0.5
        return 0.0
