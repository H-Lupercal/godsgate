from __future__ import annotations

import urllib.parse

from bioagent.databases.common import SeededConnector


class EnsemblConnector(SeededConnector):
    name = "ensembl"
    accepted_inputs = ["gene", "transcript", "accession"]
    output_types = ["source_record", "sequence_record"]
    trust_level = "curated"
    provider = "Ensembl"
    database_name = "Ensembl"
    base_url = "https://rest.ensembl.org"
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

    def build_url(self, normalized_query: str) -> str:
        query = normalized_query.strip()
        if query.upper().startswith(("ENSG", "ENST", "ENSP")):
            return f"{self.base_url}/lookup/id/{urllib.parse.quote(query)}?content-type=application/json"
        return f"{self.base_url}/lookup/symbol/homo_sapiens/{urllib.parse.quote(query)}?content-type=application/json"
