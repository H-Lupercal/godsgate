from __future__ import annotations

from bioagent.databases.common import SeededConnector


class NCBIBlastConnector(SeededConnector):
    name = "ncbi_blast"
    accepted_inputs = ["sequence", "protein", "dna", "rna"]
    output_types = ["source_record"]
    trust_level = "experimental"
    provider = "NCBI"
    database_name = "NCBI BLAST"
    base_url = "https://blast.ncbi.nlm.nih.gov/Blast.cgi?PAGE_TYPE=BlastSearch&QUERY="
    source_note = "Similarity search context against configured nr/nt."
    trust_score = 0.91

    def can_handle(self, task) -> float:
        if task.task_intent == "homology_search":
            return 1.0
        if task.task_intent == "sequence_lookup" and task.biological_object == "sequence":
            return 0.78
        return 0.0
