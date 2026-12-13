from __future__ import annotations

from bioagent.config import Settings
from bioagent.databases.base import QueryPlan
from bioagent.databases.ncrna.noncode import NONCODEConnector
from bioagent.databases.orthology.eggnog import EggNOGConnector


class _Gateway:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, object]]] = []

    def execute(self, operation: str, payload: dict[str, object]) -> dict[str, object]:
        self.calls.append((operation, payload))
        return {"accessions": ["resolved-1"], "version": "fixture"}


def _query(name: str, value: str) -> QueryPlan:
    return QueryPlan(
        connector_name=name,
        query=value,
        normalized_query=value,
        parameters={},
        accepted_inputs=[],
    )


def test_eggnog_uses_hosted_connector_relay() -> None:
    gateway = _Gateway()
    connector = EggNOGConnector(Settings(), gateway=gateway)  # type: ignore[arg-type]

    result = connector.submit(_query("eggnog", "TP53"))

    assert result["query"] == "TP53"
    assert result["accessions"] == ["resolved-1"]
    assert gateway.calls == [("eggnog_lookup", {"query": "TP53"})]


def test_noncode_uses_hosted_connector_relay() -> None:
    gateway = _Gateway()
    connector = NONCODEConnector(Settings(), gateway=gateway)  # type: ignore[arg-type]

    result = connector.submit(_query("noncode", "MALAT1"))

    assert result["query"] == "MALAT1"
    assert result["seed_only"] is False
    assert gateway.calls == [("noncode_lookup", {"query": "MALAT1"})]
