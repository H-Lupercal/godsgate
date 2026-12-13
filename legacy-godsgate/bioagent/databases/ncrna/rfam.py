from __future__ import annotations

from bioagent.databases.common import SeededConnector


class RfamConnector(SeededConnector):
    name = "rfam"
    accepted_inputs = ["rna", "transcript", "sequence"]
    output_types = ["source_record"]
    trust_level = "curated"
    provider = "Rfam"
    database_name = "Rfam"
    base_url = "https://rfam.org/search?query="
    source_note = "RNA family context."
    trust_score = 0.92

    def can_handle(self, task) -> float:
        lowered = (task.normalized_query or "").lower()
        if task.task_intent == "noncoding_rna_lookup" and any(term in lowered for term in ("mirna", "microrna")):
            return 0.66
        if task.task_intent == "noncoding_rna_lookup":
            return 1.0
        if task.sequence_type == "RNA":
            return 0.78
        return 0.0
