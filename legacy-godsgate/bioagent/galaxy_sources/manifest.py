from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
import re
import tomllib


TRUSTED_SOURCE_KINDS = {"tool", "workflow"}
TRUSTED_SOURCE_PROVIDERS = {"iwc", "iuc", "workflowhub", "dockstore", "gtn", "manual"}
VALID_INPUTS_BY = {"step_id", "step_index", "name"}


@dataclass
class TrustedSourceEntry:
    source_id: str
    kind: str = "tool"
    provider: str = "manual"
    analysis_subtypes: list[str] = field(default_factory=list)
    tool_id: str = ""
    tool_version: str = ""
    workflow_trs_id: str = ""
    source_repo: str = ""
    source_path: str = ""
    content_path: str = ""
    source_ref: str = ""
    source_url: str = ""
    content_sha256: str = ""
    input_roles: dict[str, str] = field(default_factory=dict)
    inputs_by: str = "step_id"
    output_roles: dict[str, str] = field(default_factory=dict)
    parameters: dict[str, Any] = field(default_factory=dict)
    selection_keywords: list[str] = field(default_factory=list)
    description: str = ""
    homepage: str = ""
    license: str = ""

    @classmethod
    def from_dict(cls, source_id: str, payload: dict[str, Any]) -> "TrustedSourceEntry":
        return cls(
            source_id=_safe_identifier(source_id),
            kind=_normalize_choice(payload.get("kind"), TRUSTED_SOURCE_KINDS, default="tool"),
            provider=_normalize_choice(payload.get("provider"), TRUSTED_SOURCE_PROVIDERS, default="manual"),
            analysis_subtypes=_string_list(payload.get("analysis_subtypes")),
            tool_id=str(payload.get("tool_id") or "").strip(),
            tool_version=str(payload.get("tool_version") or "").strip(),
            workflow_trs_id=str(payload.get("workflow_trs_id") or "").strip(),
            source_repo=str(payload.get("source_repo") or "").strip(),
            source_path=str(payload.get("source_path") or "").strip(),
            content_path=str(payload.get("content_path") or "").strip(),
            source_ref=str(payload.get("source_ref") or "").strip(),
            source_url=str(payload.get("source_url") or "").strip(),
            content_sha256=str(payload.get("content_sha256") or "").strip(),
            input_roles=_string_dict(payload.get("input_roles")),
            inputs_by=_normalize_choice(payload.get("inputs_by"), VALID_INPUTS_BY, default="step_id"),
            output_roles=_string_dict(payload.get("output_roles")),
            parameters=_plain_dict(payload.get("parameters")),
            selection_keywords=_string_list(payload.get("selection_keywords")),
            description=str(payload.get("description") or "").strip(),
            homepage=str(payload.get("homepage") or "").strip(),
            license=str(payload.get("license") or "").strip(),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": self.kind,
            "provider": self.provider,
            "analysis_subtypes": list(self.analysis_subtypes),
            "tool_id": self.tool_id,
            "tool_version": self.tool_version,
            "workflow_trs_id": self.workflow_trs_id,
            "source_repo": self.source_repo,
            "source_path": self.source_path,
            "content_path": self.content_path,
            "source_ref": self.source_ref,
            "source_url": self.source_url,
            "content_sha256": self.content_sha256,
            "input_roles": dict(self.input_roles),
            "inputs_by": self.inputs_by,
            "output_roles": dict(self.output_roles),
            "parameters": dict(self.parameters),
            "selection_keywords": list(self.selection_keywords),
            "description": self.description,
            "homepage": self.homepage,
            "license": self.license,
        }

    def supports(self, analysis_subtype: str) -> bool:
        return str(analysis_subtype).strip() in set(self.analysis_subtypes)

    @property
    def content_pinned(self) -> bool:
        return bool(self.content_sha256.strip())

    @property
    def ref_pinned(self) -> bool:
        return bool(self.source_ref.strip())


class TrustedSourceCatalog:
    def __init__(self, path: str | Path, entries: list[TrustedSourceEntry] | None = None) -> None:
        self.path = Path(path)
        self.entries = list(entries or [])

    @classmethod
    def load(cls, path: str | Path) -> "TrustedSourceCatalog":
        catalog_path = Path(path)
        if not catalog_path.is_file():
            return cls(catalog_path, [])
        with catalog_path.open("rb") as handle:
            raw = tomllib.load(handle)
        source_payloads = dict(raw.get("sources", {}) or {})
        entries = [
            TrustedSourceEntry.from_dict(str(source_id), dict(payload or {}))
            for source_id, payload in sorted(source_payloads.items())
            if isinstance(payload, dict)
        ]
        return cls(catalog_path, entries)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(self.to_toml(), encoding="utf-8")

    def to_toml(self) -> str:
        lines = ["[catalog]", "version = 1", ""]
        for entry in sorted(self.entries, key=lambda item: item.source_id):
            lines.append(f"[sources.{entry.source_id}]")
            payload = entry.to_dict()
            payload.pop("source_id", None)
            for key, value in payload.items():
                lines.append(f"{key} = {_toml_value(value)}")
            lines.append("")
        return "\n".join(lines).strip() + "\n"

    def get(self, source_id: str) -> TrustedSourceEntry | None:
        desired = _safe_identifier(source_id)
        return next((entry for entry in self.entries if entry.source_id == desired), None)

    def entries_for(self, *, kind: str | None = None, analysis_subtype: str | None = None) -> list[TrustedSourceEntry]:
        desired_kind = str(kind or "").strip().lower()
        desired_subtype = str(analysis_subtype or "").strip()
        return [
            entry
            for entry in self.entries
            if (not desired_kind or entry.kind == desired_kind)
            and (not desired_subtype or entry.supports(desired_subtype))
        ]

    def tools(self) -> list[TrustedSourceEntry]:
        return self.entries_for(kind="tool")

    def workflows(self) -> list[TrustedSourceEntry]:
        return self.entries_for(kind="workflow")


def diff_catalogs(current: TrustedSourceCatalog, proposed: TrustedSourceCatalog) -> list[dict[str, Any]]:
    """Return per-source field changes between trusted-source catalogs."""

    current_by_id = {entry.source_id: entry for entry in current.entries}
    proposed_by_id = {entry.source_id: entry for entry in proposed.entries}
    diffs: list[dict[str, Any]] = []
    for source_id in sorted(set(current_by_id) | set(proposed_by_id)):
        current_entry = current_by_id.get(source_id)
        proposed_entry = proposed_by_id.get(source_id)
        if current_entry is None and proposed_entry is not None:
            diffs.append({"source_id": source_id, "status": "added", "changes": {"entry": {"from": None, "to": proposed_entry.to_dict()}}})
            continue
        if proposed_entry is None and current_entry is not None:
            diffs.append({"source_id": source_id, "status": "removed", "changes": {"entry": {"from": current_entry.to_dict(), "to": None}}})
            continue
        if current_entry is None or proposed_entry is None:
            continue
        current_payload = current_entry.to_dict()
        proposed_payload = proposed_entry.to_dict()
        changes = {
            key: {"from": current_payload.get(key), "to": proposed_payload.get(key)}
            for key in sorted(set(current_payload) | set(proposed_payload))
            if current_payload.get(key) != proposed_payload.get(key)
        }
        diffs.append({"source_id": source_id, "status": "changed" if changes else "unchanged", "changes": changes})
    return diffs


def _safe_identifier(value: str) -> str:
    text = re.sub(r"[^A-Za-z0-9_]+", "_", str(value or "").strip().lower()).strip("_")
    return text or "source"


def _normalize_choice(value: object, choices: set[str], *, default: str) -> str:
    text = str(value or default).strip().lower()
    return text if text in choices else default


def _string_list(value: object) -> list[str]:
    if isinstance(value, (list, tuple, set)):
        return [str(item).strip() for item in value if str(item).strip()]
    if value is None:
        return []
    text = str(value).strip()
    return [text] if text else []


def _string_dict(value: object) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    return {str(key).strip(): str(item).strip() for key, item in value.items() if str(key).strip() and str(item).strip()}


def _plain_dict(value: object) -> dict[str, Any]:
    return dict(value or {}) if isinstance(value, dict) else {}


def _toml_value(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(item) for item in value) + "]"
    if isinstance(value, dict):
        parts = [f"{str(key)} = {_toml_value(item)}" for key, item in value.items()]
        return "{ " + ", ".join(parts) + " }"
    if value is None:
        return '""'
    escaped = str(value).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'
