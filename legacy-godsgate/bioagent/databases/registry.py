from __future__ import annotations

from dataclasses import dataclass

from bioagent.config import DatabaseSettings


@dataclass
class DatabaseRegistry:
    connectors: list
    settings: DatabaseSettings

    def enabled_connectors(self) -> list:
        enabled = set(self.settings.enabled_connectors or [])
        return [connector for connector in self.connectors if connector.name in enabled]

    def by_name(self, name: str):
        for connector in self.enabled_connectors():
            if connector.name == name:
                return connector
        return None

    def rank_for_task(self, task) -> list[tuple[float, object]]:
        ranked: list[tuple[float, object]] = []
        for connector in self.enabled_connectors():
            score = connector.can_handle(task)
            if score > 0:
                if connector.name in self.settings.trust_overrides:
                    score += float(self.settings.trust_overrides[connector.name])
                ranked.append((score, connector))
        ranked.sort(key=lambda item: item[0], reverse=True)
        return ranked
