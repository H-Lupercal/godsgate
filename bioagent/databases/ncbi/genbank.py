from __future__ import annotations

from bioagent.databases.common import SeededConnector


class GenBankConnector(SeededConnector):
    name = "ncbi_genbank"
    accepted_inputs = ["sequence", "accession", "dna", "rna"]
    output_types = ["source_record", "sequence_record"]
    trust_level = "reference"
    provider = "NCBI"
    database_name = "GenBank"
    base_url = "https://www.ncbi.nlm.nih.gov/nuccore/?term="
    source_note = "Primary nucleotide archive context."
    trust_score = 0.88
    overlap_group = "nucleotide_archives"
    fallback_tier = "primary"
    specialty = "archive"
    routed_subreason = "primary_nucleotide_archive"

    def can_handle(self, task) -> float:
        if task.task_intent == "sequence_lookup":
            return 0.82
        if task.biological_object == "accession":
            return 0.72
        return 0.0
