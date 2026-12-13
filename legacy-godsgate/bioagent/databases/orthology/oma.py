from __future__ import annotations

from bioagent.databases.common import SeededConnector


class OMAConnector(SeededConnector):
    name = "oma"
    accepted_inputs = ["gene", "protein", "orthology"]
    output_types = ["source_record", "claim_record"]
    trust_level = "inferred"
    provider = "OMA"
    database_name = "OMA"
    base_url = "https://omabrowser.org/oma/home/"
    source_note = "Secondary orthology evidence."
    trust_score = 0.8
    claim_template = "{database_name} provides secondary orthology context for {query}."
    specialty = "orthology"
    routed_subreason = "secondary_orthology"
    overlap_group = "orthology_secondary"
    fallback_tier = "secondary"

    def can_handle(self, task) -> float:
        lowered = (task.normalized_query or "").lower()
        if task.task_intent == "orthology_lookup" and ("orthologous matrix" in lowered or " oma " in f" {lowered} "):
            return 0.9
        if task.task_intent == "orthology_lookup":
            return 0.64
        return 0.0

    def build_url(self, normalized_query: str) -> str:
        return self.base_url
