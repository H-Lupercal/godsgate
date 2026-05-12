from __future__ import annotations

from bioagent.databases.common import SeededConnector


class SMARTConnector(SeededConnector):
    name = "smart"
    accepted_inputs = ["protein", "sequence", "motif", "domain"]
    output_types = ["source_record", "claim_record"]
    trust_level = "curated"
    provider = "SMART"
    database_name = "SMART"
    base_url = "https://smart.embl.de/smart/do_annotation.pl?BLAST=DUMMY&ACC="
    source_note = "Domain architecture evidence, especially helpful for signaling and extracellular proteins."
    trust_score = 0.84
    claim_template = "{database_name} provides domain-architecture context for {query}."
    specialty = "architecture"
    routed_subreason = "domain_architecture"
    overlap_group = "domain_specialists"
    fallback_tier = "secondary"

    def can_handle(self, task) -> float:
        lowered = (task.normalized_query or "").lower()
        if task.task_intent == "domain_annotation" and any(term in lowered for term in ("architecture", "signaling", "extracellular", "smart")):
            return 0.8
        if task.task_intent == "domain_annotation":
            return 0.62
        return 0.0
