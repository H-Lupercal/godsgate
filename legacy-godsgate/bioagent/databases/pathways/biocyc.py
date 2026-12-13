from __future__ import annotations

from bioagent.databases.common import SeededConnector


class BioCycConnector(SeededConnector):
    name = "biocyc"
    accepted_inputs = ["pathway", "gene", "protein", "organism"]
    output_types = ["source_record", "claim_record"]
    trust_level = "curated"
    provider = "BioCyc"
    database_name = "BioCyc"
    base_url = "https://biocyc.org/gene-search.shtml?search="
    source_note = "Organism-specific pathway and metabolic-map context."
    trust_score = 0.85
    claim_template = "{database_name} provides organism-specific pathway context for {query}."
    specialty = "pathway"
    routed_subreason = "organism_specific_pathway"
    overlap_group = "pathway_secondary"
    fallback_tier = "secondary"

    def can_handle(self, task) -> float:
        lowered = (task.normalized_query or "").lower()
        if task.task_intent == "pathway_lookup" and any(term in lowered for term in ("organism-specific pathway", "biocyc", "metabolic map", "strain pathway")):
            return 1.0
        if task.task_intent == "pathway_lookup":
            return 0.66
        return 0.0
