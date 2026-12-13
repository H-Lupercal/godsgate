from __future__ import annotations

from bioagent.databases.common import SeededConnector
from bioagent.integrations.modal_gateway import ModalGatewayClient


class EggNOGConnector(SeededConnector):
    name = "eggnog"
    accepted_inputs = ["gene", "protein", "orthology"]
    output_types = ["source_record", "claim_record"]
    trust_level = "inferred"
    provider = "eggNOG"
    database_name = "eggNOG"
    base_url = "https://eggnog-mapper.embl.de/?query="
    source_note = "Orthology and broad functional annotation context."
    trust_score = 0.87
    claim_template = "{database_name} suggests orthology-based functional context for {query}."
    confidence = "low"
    specialty = "orthology"
    routed_subreason = "broad_orthology_context"
    overlap_group = "orthology_secondary"
    fallback_tier = "secondary"

    def __init__(self, settings, gateway: ModalGatewayClient | None = None) -> None:
        super().__init__(settings)
        self.gateway = gateway or ModalGatewayClient(settings.modal_gateway)

    def _fetch(self, query):
        payload = self.gateway.execute(
            "eggnog_lookup", {"query": query.normalized_query}
        )
        return {
            **dict(payload),
            "query": query.normalized_query,
            "seed_only": False,
            "execution_backend": "modal_connector_relay",
        }

    def can_handle(self, task) -> float:
        if task.task_intent == "orthology_lookup":
            return 0.88
        if task.task_intent == "protein_function":
            return 0.58
        return 0.0
