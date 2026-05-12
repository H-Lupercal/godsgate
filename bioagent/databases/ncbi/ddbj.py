from __future__ import annotations

from bioagent.databases.common import SeededConnector


class DDBJConnector(SeededConnector):
    name = "ddbj"
    accepted_inputs = ["accession", "sequence", "nucleotide"]
    output_types = ["source_record", "claim_record"]
    trust_level = "reference"
    provider = "DDBJ"
    database_name = "DDBJ"
    base_url = "https://getentry.ddbj.nig.ac.jp/search/get_entry?query="
    source_note = "Secondary Japanese nucleotide archive mirror and accession coverage."
    trust_score = 0.77
    claim_template = "{database_name} provides secondary nucleotide-archive context for {query}."
    specialty = "archive"
    routed_subreason = "archive_mirror"
    overlap_group = "nucleotide_archives"
    fallback_tier = "secondary"

    def can_handle(self, task) -> float:
        lowered = (task.normalized_query or "").lower()
        if task.task_intent == "sequence_lookup" and any(term in lowered for term in ("ddbj", "japanese archive")):
            return 0.76
        if task.task_intent == "sequence_lookup":
            return 0.64
        return 0.0
