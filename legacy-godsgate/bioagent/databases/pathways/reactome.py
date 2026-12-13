from __future__ import annotations

from bioagent.databases.common import SeededConnector


class ReactomeConnector(SeededConnector):
    name = "reactome"
    accepted_inputs = ["pathway", "gene", "protein"]
    output_types = ["source_record", "claim_record"]
    trust_level = "curated"
    provider = "Reactome"
    database_name = "Reactome"
    base_url = "https://reactome.org/content/query?q="
    source_note = "Curated pathway source, especially strong for eukaryotic context."
    trust_score = 0.96
    claim_template = "{database_name} provides curated pathway evidence for {query}."
    specialty = "pathway"
    routed_subreason = "primary_curated_pathway"
    overlap_group = "pathway_secondary"
    fallback_tier = "primary"

    def can_handle(self, task) -> float:
        if task.task_intent == "pathway_lookup":
            return 0.98
        if task.task_intent == "protein_function":
            return 0.62
        return 0.0
