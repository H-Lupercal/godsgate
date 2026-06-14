from __future__ import annotations

from bioagent.databases.common import SeededConnector


class SCOPConnector(SeededConnector):
    name = "scop"
    accepted_inputs = ["protein", "structure", "accession"]
    output_types = ["source_record", "claim_record"]
    trust_level = "curated"
    provider = "SCOP"
    database_name = "SCOP"
    base_url = "https://scop.mrc-lmb.cam.ac.uk/"
    source_note = "Secondary structural classification evidence."
    trust_score = 0.8
    claim_template = "{database_name} provides secondary structural-classification context for {query}."
    specialty = "structure"
    routed_subreason = "secondary_structural_classification"
    overlap_group = "structural_classification"
    fallback_tier = "secondary"

    def can_handle(self, task) -> float:
        lowered = (task.normalized_query or "").lower()
        if task.task_intent == "structure_lookup" and "scop" in lowered:
            return 0.76
        if task.task_intent == "structure_lookup" and any(term in lowered for term in ("structural class", "fold family")):
            return 0.7
        if task.task_intent == "structure_lookup":
            return 0.58
        return 0.0

    def build_url(self, normalized_query: str) -> str:
        return self.base_url
