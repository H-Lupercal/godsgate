from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TYPE_CHECKING
import re
import tomllib

if TYPE_CHECKING:
    from bioagent.galaxy_capabilities.models import GalaxyCapabilityCandidate
    from bioagent.galaxy_sources import TrustedSourceEntry


VALID_TOOL_STATUSES = {"trusted_validated", "trusted_provenance", "candidate", "disabled"}
TRUSTED_TOOL_STATUSES = {"trusted_validated", "trusted_provenance"}


@dataclass
class GalaxyToolRegistryEntry:
    registry_id: str
    server_name: str = "base"
    tool_id: str = ""
    tool_version: str = ""
    status: str = "candidate"
    analysis_subtypes: list[str] = field(default_factory=list)
    input_roles: dict[str, str] = field(default_factory=dict)
    output_roles: dict[str, str] = field(default_factory=dict)
    parameters: dict[str, Any] = field(default_factory=dict)
    selection_keywords: list[str] = field(default_factory=list)
    description: str = ""
    source_id: str = ""
    provenance: dict[str, Any] = field(default_factory=dict)
    validation: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, registry_id: str, payload: dict[str, Any]) -> "GalaxyToolRegistryEntry":
        return cls(
            registry_id=_safe_identifier(registry_id),
            server_name=str(payload.get("server_name") or "base").strip() or "base",
            tool_id=str(payload.get("tool_id") or "").strip(),
            tool_version=str(payload.get("tool_version") or "").strip(),
            status=_normalize_choice(payload.get("status"), VALID_TOOL_STATUSES, default="candidate"),
            analysis_subtypes=_string_list(payload.get("analysis_subtypes")),
            input_roles=_string_dict(payload.get("input_roles")),
            output_roles=_string_dict(payload.get("output_roles")),
            parameters=_plain_dict(payload.get("parameters")),
            selection_keywords=_string_list(payload.get("selection_keywords")),
            description=str(payload.get("description") or "").strip(),
            source_id=str(payload.get("source_id") or "").strip(),
            provenance=_plain_dict(payload.get("provenance")),
            validation=_plain_dict(payload.get("validation")),
        )

    @property
    def trusted(self) -> bool:
        return self.status in TRUSTED_TOOL_STATUSES and self.has_valid_tool_id()

    @property
    def validated(self) -> bool:
        return self.status == "trusted_validated" and self.has_valid_tool_id()

    @property
    def enabled(self) -> bool:
        return self.status != "disabled" and self.has_valid_tool_id()

    @property
    def trust_tier(self) -> str:
        if self.status == "trusted_validated":
            return "validated"
        if self.status == "trusted_provenance":
            return "provenance"
        return ""

    def supports(self, analysis_subtype: str) -> bool:
        return str(analysis_subtype).strip() in set(self.analysis_subtypes)

    def has_valid_tool_id(self) -> bool:
        return bool(self.tool_id.strip()) and not is_placeholder_tool_id(self.tool_id)

    def to_dict(self) -> dict[str, Any]:
        return {
            "registry_id": self.registry_id,
            "server_name": self.server_name,
            "tool_id": self.tool_id,
            "tool_version": self.tool_version,
            "status": self.status,
            "analysis_subtypes": list(self.analysis_subtypes),
            "input_roles": dict(self.input_roles),
            "output_roles": dict(self.output_roles),
            "parameters": dict(self.parameters),
            "selection_keywords": list(self.selection_keywords),
            "description": self.description,
            "source_id": self.source_id,
            "provenance": dict(self.provenance),
            "validation": dict(self.validation),
        }

    def to_trusted_candidate(self) -> dict[str, Any]:
        return {
            "trust_tier": self.trust_tier,
            "registry_id": self.registry_id,
            "source_id": self.source_id,
            "tool_id": self.tool_id,
            "input_role_mapping": dict(self.input_roles),
            "output_role_mapping": dict(self.output_roles),
            "parameters": dict(self.parameters),
            "provenance": dict(self.provenance),
            "validation": dict(self.validation),
            "selection_mode": "tool_registry",
        }


class GalaxyToolRegistry:
    def __init__(self, path: str | Path, entries: list[GalaxyToolRegistryEntry] | None = None) -> None:
        self.path = Path(path)
        self.entries = list(entries or [])

    @classmethod
    def load(cls, path: str | Path) -> "GalaxyToolRegistry":
        registry_path = Path(path)
        if not registry_path.is_file():
            return cls(registry_path, [])
        with registry_path.open("rb") as handle:
            raw = tomllib.load(handle)
        tool_payloads = dict(raw.get("tools", {}) or {})
        entries = [
            GalaxyToolRegistryEntry.from_dict(str(registry_id), dict(payload or {}))
            for registry_id, payload in sorted(tool_payloads.items())
            if isinstance(payload, dict)
        ]
        return cls(registry_path, entries)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(self.to_toml(), encoding="utf-8")

    def to_toml(self) -> str:
        lines = ["[registry]", "version = 1", ""]
        for entry in sorted(self.entries, key=lambda item: item.registry_id):
            lines.append(f"[tools.{entry.registry_id}]")
            payload = entry.to_dict()
            payload.pop("registry_id", None)
            for key, value in payload.items():
                lines.append(f"{key} = {_toml_value(value)}")
            lines.append("")
        return "\n".join(lines).strip() + "\n"

    def entries_for(
        self,
        *,
        server_name: str,
        analysis_subtype: str,
        include_candidates: bool = False,
    ) -> list[GalaxyToolRegistryEntry]:
        desired_server = str(server_name or "base").strip() or "base"
        desired_subtype = str(analysis_subtype or "").strip()
        return [
            entry
            for entry in self.entries
            if entry.server_name == desired_server
            and entry.supports(desired_subtype)
            and entry.enabled
            and (include_candidates or entry.trusted)
        ]

    def match(self, *, server_name: str, analysis_subtype: str, tool_id: str) -> GalaxyToolRegistryEntry | None:
        entries = self.entries_for(server_name=server_name, analysis_subtype=analysis_subtype, include_candidates=False)
        desired_id = str(tool_id or "").strip()
        exact = next((entry for entry in entries if entry.tool_id == desired_id), None)
        if exact is not None:
            return exact
        desired_lineage = tool_id_lineage(desired_id)
        return next((entry for entry in entries if tool_id_lineage(entry.tool_id) == desired_lineage), None)

    def add_entry(self, entry: GalaxyToolRegistryEntry) -> GalaxyToolRegistryEntry:
        self.entries = [item for item in self.entries if item.registry_id != entry.registry_id]
        self.entries.append(entry)
        return entry

    def promote_from_source(
        self,
        source: "TrustedSourceEntry",
        *,
        server_name: str = "base",
        registry_id: str | None = None,
        status: str = "trusted_provenance",
        validation: dict[str, Any] | None = None,
        analysis_subtype: str | None = None,
    ) -> GalaxyToolRegistryEntry:
        if status not in TRUSTED_TOOL_STATUSES:
            raise ValueError("Galaxy tool promotion status must be trusted_provenance or trusted_validated.")
        if source.kind != "tool":
            raise ValueError("Trusted source is not a Galaxy tool entry.")
        candidate_id = registry_id or _safe_identifier(source.source_id)
        entry = GalaxyToolRegistryEntry(
            registry_id=_dedupe_registry_id(candidate_id, {item.registry_id for item in self.entries}),
            server_name=str(server_name or "base").strip() or "base",
            tool_id=source.tool_id,
            tool_version=source.tool_version,
            status=status,
            analysis_subtypes=[str(analysis_subtype).strip()] if analysis_subtype else list(source.analysis_subtypes),
            input_roles=dict(source.input_roles),
            output_roles=dict(source.output_roles),
            parameters=dict(source.parameters),
            selection_keywords=list(source.selection_keywords),
            description=source.description,
            source_id=source.source_id,
            provenance={
                "provider": source.provider,
                "source_repo": source.source_repo,
                "source_path": source.source_path,
                "source_ref": source.source_ref,
                "source_url": source.source_url,
                "content_sha256": source.content_sha256,
                "content_pinned": source.content_pinned,
                "tool_version": source.tool_version,
                "promoted_from_source": source.source_id,
            },
            validation=dict(validation or {}),
        )
        return self.add_entry(entry)

    def validate(
        self,
        *,
        client: Any | None = None,
        server_name: str | None = None,
        analysis_subtype: str | None = None,
    ) -> dict[str, Any]:
        entries = self.entries
        if server_name:
            entries = [entry for entry in entries if entry.server_name == server_name]
        if analysis_subtype:
            entries = [entry for entry in entries if entry.supports(analysis_subtype)]
        checks = [validate_tool_registry_entry(entry, client=client) for entry in entries]
        return {
            "ok": all(check["ok"] for check in checks),
            "path": str(self.path),
            "entry_count": len(entries),
            "checks": checks,
        }


def validate_tool_registry_entry(entry: GalaxyToolRegistryEntry, *, client: Any | None = None) -> dict[str, Any]:
    issues: list[str] = []
    details: dict[str, Any] = {
        "content_pinned": bool(entry.provenance.get("content_pinned", False)),
        "trust_tier": entry.trust_tier,
    }
    if not entry.has_valid_tool_id():
        issues.append("invalid_or_placeholder_tool_id")
    if entry.status == "disabled":
        issues.append("tool_entry_disabled")
    if not entry.analysis_subtypes:
        issues.append("missing_analysis_subtypes")
    if not entry.input_roles:
        issues.append("missing_input_role_mapping")
    if client is not None and not issues:
        try:
            details_payload = dict(client.show_tool(entry.tool_id) or {})
            details["tool_visible"] = bool(details_payload)
            details["tool_name"] = str(details_payload.get("name") or "")
            if not details_payload:
                issues.append("tool_not_visible")
        except Exception as exc:
            issues.append(f"tool_validation_failed:{exc}")
    return {
        "ok": not issues,
        "registry_id": entry.registry_id,
        "tool_id": entry.tool_id,
        "server_name": entry.server_name,
        "status": entry.status,
        "issues": issues,
        "details": details,
    }


def apply_tool_registry_trust(
    candidates: list["GalaxyCapabilityCandidate"],
    registry: GalaxyToolRegistry,
    *,
    server_name: str,
    analysis_subtype: str,
) -> list["GalaxyCapabilityCandidate"]:
    from bioagent.galaxy_capabilities.models import GalaxyCapabilityCandidate

    trusted: list[GalaxyCapabilityCandidate] = []
    for candidate in candidates:
        if candidate.capability_type != "tool":
            trusted.append(candidate)
            continue
        entry = registry.match(server_name=server_name, analysis_subtype=analysis_subtype, tool_id=candidate.capability_id)
        if entry is None:
            trusted.append(candidate)
            continue
        metadata = {
            **dict(candidate.metadata or {}),
            **entry.to_trusted_candidate(),
            "version_drift": entry.tool_id != candidate.capability_id,
            "pinned_tool_id": entry.tool_id,
            "pinned_tool_version": entry.tool_version,
            "discovered_tool_id": candidate.capability_id,
        }
        trusted.append(
            GalaxyCapabilityCandidate.from_tool(
                tool_id=candidate.capability_id,
                name=candidate.name,
                section=candidate.section,
                description=candidate.description,
                inputs=candidate.tool_inputs,
                source="tool_registry",
                metadata=metadata,
            )
        )
    return trusted


def tool_id_lineage(tool_id: str) -> str:
    text = str(tool_id or "").strip().rstrip("/")
    if "/" not in text:
        return text
    prefix, _, suffix = text.rpartition("/")
    if suffix and (suffix[0].isdigit() or "+galaxy" in suffix):
        return prefix
    return text


def is_placeholder_tool_id(tool_id: str) -> bool:
    normalized = str(tool_id or "").strip().lower()
    if not normalized:
        return True
    return any(token in normalized for token in ("todo", "example", "placeholder", "your-tool-id", "tool_id"))


def _safe_identifier(value: str) -> str:
    text = re.sub(r"[^A-Za-z0-9_]+", "_", str(value or "").strip().lower()).strip("_")
    return text or "tool"


def _dedupe_registry_id(base: str, existing: set[str]) -> str:
    candidate = _safe_identifier(base)
    if candidate not in existing:
        return candidate
    index = 2
    while f"{candidate}_{index}" in existing:
        index += 1
    return f"{candidate}_{index}"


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
