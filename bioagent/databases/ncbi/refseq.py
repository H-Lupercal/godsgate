from __future__ import annotations

from bioagent.databases.common import SeededConnector


class RefSeqConnector(SeededConnector):
    name = "ncbi_refseq"
    accepted_inputs = ["sequence", "accession", "protein", "gene"]
    output_types = ["source_record", "sequence_record"]
    trust_level = "curated"
    provider = "NCBI"
    database_name = "RefSeq"
    base_url = "https://www.ncbi.nlm.nih.gov/refseq/?term="
    source_note = "Curated reference sequence context."
    trust_score = 0.93
    overlap_group = "nucleotide_archives"
    fallback_tier = "primary"
    specialty = "archive"
    routed_subreason = "curated_reference_sequence"

    def can_handle(self, task) -> float:
        if task.task_intent == "sequence_lookup":
            return 0.95 if task.biological_object == "accession" else 0.86
        if task.task_intent == "protein_function":
            return 0.86
        return 0.0
