from __future__ import annotations

from bioagent.databases.common import SeededConnector


class UCSCConnector(SeededConnector):
    name = "ucsc"
    accepted_inputs = ["gene", "genome", "coordinate", "browser"]
    output_types = ["source_record", "claim_record"]
    trust_level = "reference"
    provider = "UCSC"
    database_name = "UCSC Genome Browser"
    base_url = "https://genome.ucsc.edu/cgi-bin/hgTracks?position="
    source_note = "Genome browser and coordinate context."
    trust_score = 0.83
    claim_template = "{database_name} provides genome-browser context for {query}."
    specialty = "browser"
    routed_subreason = "genome_browser_coordinate"

    def can_handle(self, task) -> float:
        if task.task_intent == "genome_browser_lookup":
            return 0.82
        return 0.0
