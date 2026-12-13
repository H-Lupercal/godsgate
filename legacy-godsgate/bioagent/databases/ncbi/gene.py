from __future__ import annotations

from bioagent.databases.common import SeededConnector
from bioagent.utils import http_get_text


class NCBIGeneConnector(SeededConnector):
    name = "ncbi_gene"
    accepted_inputs = ["gene", "accession", "symbol"]
    output_types = ["source_record"]
    trust_level = "curated"
    provider = "NCBI"
    database_name = "NCBI Gene"
    base_url = "https://www.ncbi.nlm.nih.gov/gene/?term="
    source_note = "Gene-centric database context."
    trust_score = 0.95

    def can_handle(self, task) -> float:
        if task.task_intent == "gene_metadata":
            return 1.0 if task.biological_object == "gene" else 0.9
        return 0.0

    def _fetch(self, query):
        url = self.build_url(query.normalized_query)
        response = http_get_text(url, timeout=self.settings.databases.timeout_seconds)
        return {"query": query.normalized_query, "url": url, "html_available": bool(response)}
