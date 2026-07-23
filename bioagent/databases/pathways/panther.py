from __future__ import annotations

import urllib.parse

from bioagent.databases.common import SeededConnector


class PANTHERConnector(SeededConnector):
    name = "panther"
    accepted_inputs = ["gene", "protein", "pathway", "orthology"]
    output_types = ["source_record", "claim_record"]
    trust_level = "inferred"
    provider = "PANTHER"
    database_name = "PANTHER"
    base_url = "https://pantherdb.org/services/oai/pantherdb/geneinfo"
    source_note = "Gene family, GO, and pathway classification context."
    trust_score = 0.84
    claim_template = "{database_name} provides family and pathway classification context for {query}."
    confidence = "low"

    def build_url(self, normalized_query: str) -> str:
        query = urllib.parse.urlencode({"geneInputList": normalized_query, "organism": "9606"})
        return f"{self.base_url}?{query}"

    def can_handle(self, task) -> float:
        if task.task_intent == "orthology_lookup":
            return 0.58
        if task.task_intent == "pathway_lookup":
            return 0.6
        if task.task_intent == "protein_function":
            return 0.52
        return 0.0
