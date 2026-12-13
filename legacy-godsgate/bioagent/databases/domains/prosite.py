from __future__ import annotations

from bioagent.databases.common import SeededConnector


class PROSITEConnector(SeededConnector):
    name = "prosite"
    accepted_inputs = ["protein", "sequence", "motif", "domain"]
    output_types = ["source_record", "claim_record"]
    trust_level = "curated"
    provider = "PROSITE"
    database_name = "PROSITE"
    base_url = "https://prosite.expasy.org/cgi-bin/prosite/prosite-search-ac?query="
    source_note = "Motif, pattern, and functional site context."
    trust_score = 0.89
    claim_template = "{database_name} provides motif-level evidence for {query}."
    specialty = "domain"
    routed_subreason = "motif_pattern"
    overlap_group = "domain_specialists"
    fallback_tier = "primary"

    def can_handle(self, task) -> float:
        if task.task_intent == "domain_annotation":
            return 0.82
        if task.task_intent == "protein_function":
            return 0.55
        return 0.0

    def build_url(self, normalized_query: str) -> str:
        return f"{self.base_url}{normalized_query}"
