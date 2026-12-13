from __future__ import annotations

from bioagent.databases.common import SeededConnector


class ENAConnector(SeededConnector):
    name = "ena"
    accepted_inputs = ["accession", "sequence", "nucleotide"]
    output_types = ["source_record", "claim_record"]
    trust_level = "reference"
    provider = "EMBL-EBI"
    database_name = "ENA"
    base_url = "https://www.ebi.ac.uk/ena/browser/search/"
    source_note = "Secondary nucleotide archive mirror and accession coverage."
    trust_score = 0.79
    claim_template = "{database_name} provides secondary nucleotide-archive context for {query}."
    specialty = "archive"
    routed_subreason = "archive_mirror"
    overlap_group = "nucleotide_archives"
    fallback_tier = "secondary"

    def can_handle(self, task) -> float:
        lowered = (task.normalized_query or "").lower()
        if task.task_intent == "sequence_lookup" and any(term in lowered for term in ("ena", "european nucleotide archive")):
            return 0.8
        if task.task_intent == "sequence_lookup":
            return 0.68
        return 0.0
