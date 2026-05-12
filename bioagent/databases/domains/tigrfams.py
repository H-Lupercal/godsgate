from __future__ import annotations

from bioagent.databases.common import SeededConnector


class TIGRFAMsConnector(SeededConnector):
    name = "tigrfams"
    accepted_inputs = ["protein", "sequence", "domain", "family"]
    output_types = ["source_record", "claim_record"]
    trust_level = "curated"
    provider = "TIGRFAMs"
    database_name = "TIGRFAMs"
    base_url = "https://www.jcvi.org/cgi-bin/tigrfams/HmmReportPage.cgi?acc="
    source_note = "Prokaryotic protein family specialization."
    trust_score = 0.81
    claim_template = "{database_name} provides prokaryotic-family context for {query}."
    specialty = "prokaryotic_family"
    routed_subreason = "prokaryotic_family"
    overlap_group = "domain_specialists"
    fallback_tier = "secondary"

    def can_handle(self, task) -> float:
        lowered = (task.normalized_query or "").lower()
        if task.task_intent == "domain_annotation" and any(term in lowered for term in ("tigrfam", "bacterial family", "prokaryotic family", "operon-associated")):
            return 0.58
        if task.task_intent == "domain_annotation":
            return 0.42
        return 0.0
