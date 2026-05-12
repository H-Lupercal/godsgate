from __future__ import annotations

from bioagent.databases.common import SeededConnector


class CATHConnector(SeededConnector):
    name = "cath"
    accepted_inputs = ["protein", "structure", "accession"]
    output_types = ["source_record", "claim_record"]
    trust_level = "curated"
    provider = "CATH"
    database_name = "CATH"
    base_url = "https://www.cathdb.info/search?q="
    source_note = "Structural classification evidence."
    trust_score = 0.88
    claim_template = "{database_name} provides structural classification context for {query}."
    specialty = "structure"
    routed_subreason = "structural_classification"
    overlap_group = "structural_classification"
    fallback_tier = "primary"

    def can_handle(self, task) -> float:
        lowered = (task.normalized_query or "").lower()
        if task.task_intent == "structure_lookup" and any(term in lowered for term in ("classification", "cath", "fold class", "topology")):
            return 0.96
        if task.task_intent == "structure_lookup":
            return 0.78
        return 0.0
