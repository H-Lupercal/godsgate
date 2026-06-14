from __future__ import annotations

import urllib.parse

from bioagent.databases.common import SeededConnector


class UniProtConnector(SeededConnector):
    name = "uniprot"
    accepted_inputs = ["protein", "gene", "accession"]
    output_types = ["source_record", "protein_annotation", "sequence_record"]
    trust_level = "curated"
    provider = "UniProt Consortium"
    database_name = "UniProt"
    base_url = "https://rest.uniprot.org/uniprotkb/search?"
    source_note = "Protein annotation context."
    trust_score = 0.96

    def can_handle(self, task) -> float:
        if task.task_intent == "protein_function":
            return 1.0
        if task.task_intent == "gene_metadata":
            return 0.78
        if task.task_intent == "sequence_lookup" and task.biological_object == "accession":
            return 0.72
        return 0.0

    def build_url(self, normalized_query: str) -> str:
        query = f"gene_exact:{normalized_query.strip()}"
        return f"{self.base_url}{urllib.parse.urlencode({'query': query, 'format': 'json', 'size': '1'})}"
