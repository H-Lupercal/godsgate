from __future__ import annotations

from bioagent.databases.common import SeededConnector


class CDDConnector(SeededConnector):
    name = "cdd"
    accepted_inputs = ["protein", "sequence", "domain"]
    output_types = ["source_record", "domain_hit"]
    trust_level = "curated"
    provider = "NCBI"
    database_name = "CDD"
    base_url = "https://www.ncbi.nlm.nih.gov/Structure/cdd/wrpsb.cgi?search="
    source_note = "NCBI conserved domain context."
    trust_score = 0.9
    specialty = "domain"
    routed_subreason = "conserved_domain"
    overlap_group = "domain_specialists"
    fallback_tier = "primary"

    def can_handle(self, task) -> float:
        if task.task_intent == "domain_annotation":
            return 0.92
        if task.task_intent == "protein_function":
            return 0.74
        return 0.0
