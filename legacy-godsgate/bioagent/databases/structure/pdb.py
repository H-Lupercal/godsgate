from __future__ import annotations

from bioagent.databases.common import SeededConnector


class PDBConnector(SeededConnector):
    name = "pdb"
    accepted_inputs = ["protein", "structure", "accession"]
    output_types = ["source_record"]
    trust_level = "experimental"
    provider = "RCSB"
    database_name = "PDB"
    base_url = "https://www.rcsb.org/search?query="
    source_note = "3D structure evidence context."
    trust_score = 0.91

    def can_handle(self, task) -> float:
        if task.task_intent == "structure_lookup":
            return 1.0
        if task.task_intent == "protein_function":
            return 0.63
        return 0.0
