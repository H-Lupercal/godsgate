from __future__ import annotations

from bioagent.databases.common import SeededConnector


class EnsemblGenomesConnector(SeededConnector):
    name = "ensembl_genomes"
    accepted_inputs = ["gene", "transcript", "accession", "organism"]
    output_types = ["source_record"]
    trust_level = "curated"
    provider = "Ensembl"
    database_name = "Ensembl Genomes"
    base_url = "https://www.ensemblgenomes.org/"
    source_note = "Non-vertebrate genome annotation context."
    trust_score = 0.9

    def can_handle(self, task) -> float:
        if task.task_intent == "gene_metadata":
            return 0.72
        if task.biological_object == "organism":
            return 0.68
        return 0.0

    def build_url(self, normalized_query: str) -> str:
        return self.base_url
