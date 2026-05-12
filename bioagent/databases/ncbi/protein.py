from __future__ import annotations

from bioagent.databases.common import SeededConnector


class NCBIProteinConnector(SeededConnector):
    name = "ncbi_protein"
    accepted_inputs = ["protein", "accession", "sequence"]
    output_types = ["source_record", "sequence_record"]
    trust_level = "reference"
    provider = "NCBI"
    database_name = "NCBI Protein"
    base_url = "https://www.ncbi.nlm.nih.gov/protein/?term="
    source_note = "Protein record and NCBI ecosystem context."
    trust_score = 0.9

    def can_handle(self, task) -> float:
        if task.task_intent == "protein_function":
            return 0.9
        if task.biological_object == "accession":
            return 0.75
        return 0.0
