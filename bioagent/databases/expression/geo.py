from __future__ import annotations

from bioagent.databases.common import SeededConnector


class GEOConnector(SeededConnector):
    name = "geo"
    accepted_inputs = ["dataset", "expression"]
    output_types = ["source_record"]
    trust_level = "experimental"
    provider = "NCBI"
    database_name = "GEO"
    base_url = "https://www.ncbi.nlm.nih.gov/gds/?term="
    source_note = "Expression dataset context."
    trust_score = 0.92

    def can_handle(self, task) -> float:
        if task.task_intent == "expression_dataset_lookup":
            return 1.0
        if "expression" in (task.normalized_query or "").lower():
            return 0.7
        return 0.0
