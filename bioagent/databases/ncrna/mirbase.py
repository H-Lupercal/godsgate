from __future__ import annotations

from bioagent.databases.common import SeededConnector


class MiRBaseConnector(SeededConnector):
    name = "mirbase"
    accepted_inputs = ["transcript", "ncrna", "mirna"]
    output_types = ["source_record", "claim_record"]
    trust_level = "curated"
    provider = "miRBase"
    database_name = "miRBase"
    base_url = "https://www.mirbase.org/search.shtml?q="
    source_note = "MicroRNA-specific context."
    trust_score = 0.91
    claim_template = "{database_name} provides microRNA-specific evidence for {query}."

    def can_handle(self, task) -> float:
        lowered = (task.normalized_query or "").lower()
        if task.task_intent == "noncoding_rna_lookup" and any(term in lowered for term in ("mirna", "microrna")):
            return 1.0
        if task.task_intent == "noncoding_rna_lookup":
            return 0.7
        return 0.0
