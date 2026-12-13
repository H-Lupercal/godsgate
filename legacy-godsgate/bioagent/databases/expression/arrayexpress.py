from __future__ import annotations

from bioagent.databases.common import SeededConnector


class ArrayExpressConnector(SeededConnector):
    name = "arrayexpress"
    accepted_inputs = ["dataset", "expression"]
    output_types = ["source_record", "claim_record"]
    trust_level = "experimental"
    provider = "EMBL-EBI"
    database_name = "ArrayExpress"
    base_url = "https://www.ebi.ac.uk/biostudies/arrayexpress/studies?query="
    source_note = "Secondary expression dataset context."
    trust_score = 0.86
    claim_template = "{database_name} provides secondary expression dataset context for {query}."

    def can_handle(self, task) -> float:
        if task.task_intent == "expression_dataset_lookup":
            return 0.82
        return 0.0
