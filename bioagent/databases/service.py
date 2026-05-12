from __future__ import annotations

from bioagent.config import Settings
from bioagent.databases.registry import DatabaseRegistry
from bioagent.databases.connectors import build_connectors
from bioagent.databases.router import classify_task, collect_database_evidence, route_task


class DatabaseService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.registry = DatabaseRegistry(build_connectors(settings), settings.databases)

    def classify_task(self, raw_input: str):
        return classify_task(raw_input)

    def route_task(self, raw_input: str):
        return route_task(self.classify_task(raw_input), self.registry)

    def collect_database_evidence(self, raw_input: str):
        return collect_database_evidence(self.classify_task(raw_input), self.registry)

    def describe_connectors(self):
        return [connector.capability_metadata() for connector in self.registry.enabled_connectors()]


def build_database_service(settings: Settings) -> DatabaseService:
    return DatabaseService(settings)
