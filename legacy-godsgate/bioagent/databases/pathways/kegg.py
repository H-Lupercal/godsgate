from __future__ import annotations

from bioagent.databases.common import SeededConnector


class KEGGConnector(SeededConnector):
    name = "kegg"
    accepted_inputs = ["pathway", "gene", "protein", "enzyme"]
    output_types = ["source_record", "claim_record"]
    trust_level = "curated"
    provider = "KEGG"
    database_name = "KEGG"
    base_url = "https://www.genome.jp/dbget-bin/www_bfind_sub?mode=bfind&max_hit=1000&locale=en&serv=kegg&dbkey=genes&keywords="
    source_note = "Pathway and metabolism context."
    trust_score = 0.94
    claim_template = "{database_name} provides pathway context for {query}."
    specialty = "pathway"
    routed_subreason = "primary_pathway_context"
    overlap_group = "pathway_secondary"
    fallback_tier = "primary"

    def can_handle(self, task) -> float:
        if task.task_intent == "pathway_lookup":
            return 0.96
        if task.task_intent == "protein_function":
            return 0.64
        return 0.0
