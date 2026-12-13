from __future__ import annotations

from bioagent.databases.common import SeededConnector


class SuperfamilyConnector(SeededConnector):
    name = "superfamily"
    accepted_inputs = ["protein", "structure", "accession"]
    output_types = ["source_record", "claim_record"]
    trust_level = "inferred"
    provider = "SUPERFAMILY"
    database_name = "SUPERFAMILY"
    base_url = "https://supfam.org/SUPERFAMILY/cgi-bin/search.cgi?query="
    source_note = "Secondary structural superfamily evidence."
    trust_score = 0.76
    claim_template = "{database_name} provides secondary structural-superfamily context for {query}."
    specialty = "structure"
    routed_subreason = "secondary_structural_classification"
    overlap_group = "structural_classification"
    fallback_tier = "secondary"

    def can_handle(self, task) -> float:
        lowered = (task.normalized_query or "").lower()
        if task.task_intent == "structure_lookup" and "superfamily" in lowered:
            return 0.72
        if task.task_intent == "structure_lookup":
            return 0.54
        return 0.0

