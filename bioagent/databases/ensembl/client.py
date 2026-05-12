from __future__ import annotations

from bioagent.databases.common import SeededConnector


class EnsemblConnector(SeededConnector):
    name = "ensembl"
    accepted_inputs = ["gene", "transcript", "accession"]
    output_types = ["source_record", "sequence_record"]
    trust_level = "curated"
    provider = "Ensembl"
    database_name = "Ensembl"
    base_url = "https://www.ensembl.org/Multi/Search/Results?q="
    source_note = "Genome and transcript annotation context."
    trust_score = 0.94

    def can_handle(self, task) -> float:
        if task.task_intent == "gene_metadata":
            return 0.94
        if task.task_intent == "genome_browser_lookup":
            return 0.9
        if task.biological_object in {"transcript", "accession"}:
            return 0.75
        return 0.0
