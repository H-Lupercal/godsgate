from __future__ import annotations

from bioagent.databases.common import SeededConnector


class PfamConnector(SeededConnector):
    name = "pfam"
    accepted_inputs = ["protein", "sequence", "domain"]
    output_types = ["source_record", "domain_hit"]
    trust_level = "curated"
    provider = "Pfam"
    database_name = "Pfam"
    base_url = "https://www.ebi.ac.uk/interpro/search/text/"
    source_note = "Protein domain and family context."
    trust_score = 0.93
    specialty = "domain"
    routed_subreason = "primary_domain_family"
    overlap_group = "domain_specialists"
    fallback_tier = "primary"

    def can_handle(self, task) -> float:
        if task.task_intent == "domain_annotation":
            return 1.0
        if task.task_intent == "protein_function":
            return 0.82
        return 0.0
