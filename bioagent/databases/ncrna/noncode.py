from __future__ import annotations

from bioagent.databases.common import SeededConnector
from bioagent.integrations.modal_gateway import ModalGatewayClient


class NONCODEConnector(SeededConnector):
    name = "noncode"
    accepted_inputs = ["transcript", "ncrna", "lncrna"]
    output_types = ["source_record", "claim_record"]
    trust_level = "curated"
    provider = "NONCODE"
    database_name = "NONCODE"
    base_url = "http://www.noncode.org/search.php?keyword="
    source_note = "Long noncoding RNA context."
    trust_score = 0.9
    claim_template = "{database_name} provides noncoding RNA context for {query}."

    def __init__(self, settings, gateway: ModalGatewayClient | None = None) -> None:
        super().__init__(settings)
        self.gateway = gateway or ModalGatewayClient(settings.modal_gateway)

    def _fetch(self, query):
        payload = self.gateway.execute(
            "noncode_lookup", {"query": query.normalized_query}
        )
        return {
            **dict(payload),
            "query": query.normalized_query,
            "seed_only": False,
            "execution_backend": "modal_connector_relay",
        }

    def can_handle(self, task) -> float:
        if task.task_intent == "noncoding_rna_lookup":
            return 0.88
        return 0.0
