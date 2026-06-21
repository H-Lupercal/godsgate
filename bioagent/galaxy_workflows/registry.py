from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
import re
import tomllib


VALID_SOURCES = {"account", "published", "imported"}
VALID_STATUSES = {"trusted_validated", "trusted_provenance", "trusted", "candidate", "disabled"}
TRUSTED_WORKFLOW_STATUSES = {"trusted", "trusted_provenance", "trusted_validated"}
VALID_INPUTS_BY = {"step_id", "step_index", "name"}


@dataclass
class GalaxyWorkflowRegistryEntry:
    registry_id: str
    server_name: str = "base"
    workflow_id: str = ""
    source_type: str = "account"
    status: str = "candidate"
    analysis_subtypes: list[str] = field(default_factory=list)
    inputs_by: str = "step_id"
    input_roles: dict[str, str] = field(default_factory=dict)
    output_roles: dict[str, str] = field(default_factory=dict)
    selection_keywords: list[str] = field(default_factory=list)
    description: str = ""
    last_verified_ok: bool = False
    last_verification: str = ""
    provenance: dict[str, Any] = field(default_factory=dict)
    source_id: str = ""
    validation: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, registry_id: str, payload: dict[str, Any]) -> "GalaxyWorkflowRegistryEntry":
        return cls(
            registry_id=_safe_identifier(registry_id),
            server_name=str(payload.get("server_name") or "base").strip() or "base",
            workflow_id=str(payload.get("workflow_id") or "").strip(),
            source_type=_normalize_choice(payload.get("source_type"), VALID_SOURCES, default="account"),
            status=_normalize_choice(payload.get("status"), VALID_STATUSES, default="candidate"),
            analysis_subtypes=_string_list(payload.get("analysis_subtypes")),
            inputs_by=_normalize_choice(payload.get("inputs_by"), VALID_INPUTS_BY, default="step_id"),
            input_roles=_string_dict(payload.get("input_roles")),
            output_roles=_string_dict(payload.get("output_roles")),
            selection_keywords=_string_list(payload.get("selection_keywords")),
            description=str(payload.get("description") or "").strip(),
            last_verified_ok=bool(payload.get("last_verified_ok", False)),
            last_verification=str(payload.get("last_verification") or "").strip(),
            provenance=_plain_dict(payload.get("provenance")),
            source_id=str(payload.get("source_id") or "").strip(),
            validation=_plain_dict(payload.get("validation")),
        )

    @property
    def trusted(self) -> bool:
        return self.status in TRUSTED_WORKFLOW_STATUSES and self.has_valid_workflow_id()

    @property
    def validated(self) -> bool:
        return self.status == "trusted_validated" and self.has_valid_workflow_id()

    @property
    def trust_tier(self) -> str:
        if self.status == "trusted_validated":
            return "validated"
        if self.status in {"trusted", "trusted_provenance"}:
            return "provenance"
        return ""

    @property
    def enabled(self) -> bool:
        return self.status != "disabled" and self.has_valid_workflow_id()

    def supports(self, analysis_subtype: str) -> bool:
        return str(analysis_subtype).strip() in set(self.analysis_subtypes)

    def has_valid_workflow_id(self) -> bool:
        return bool(self.workflow_id.strip()) and not is_placeholder_workflow_id(self.workflow_id, self.analysis_subtypes)

    def to_dict(self) -> dict[str, Any]:
        return {
            "registry_id": self.registry_id,
            "server_name": self.server_name,
            "workflow_id": self.workflow_id,
            "source_type": self.source_type,
            "status": self.status,
            "analysis_subtypes": list(self.analysis_subtypes),
            "inputs_by": self.inputs_by,
            "input_roles": dict(self.input_roles),
            "output_roles": dict(self.output_roles),
            "selection_keywords": list(self.selection_keywords),
            "description": self.description,
            "last_verified_ok": bool(self.last_verified_ok),
            "last_verification": self.last_verification,
            "provenance": dict(self.provenance),
            "source_id": self.source_id,
            "validation": dict(self.validation),
        }

    def to_selector_candidate(self) -> dict[str, Any]:
        return {
            "registry_id": self.registry_id,
            "server_name": self.server_name,
            "workflow_id": self.workflow_id,
            "candidate_id": self.workflow_id,
            "id": self.workflow_id,
            "name": self.description or self.registry_id,
            "annotation": self.description,
            "source": self.source_type,
            "source_type": self.source_type,
            "status": self.status,
            "trust_tier": self.trust_tier,
            "source_id": self.source_id,
            "analysis_subtypes": list(self.analysis_subtypes),
            "input_role_mapping": dict(self.input_roles),
            "output_role_mapping": dict(self.output_roles),
            "input_roles": dict(self.input_roles),
            "output_roles": dict(self.output_roles),
            "inputs_by": self.inputs_by,
            "selection_keywords": list(self.selection_keywords),
            "published": self.source_type in {"published", "imported"},
            "importable": self.source_type == "published",
            "requires_import": self.source_type == "published",
        }


class GalaxyWorkflowRegistry:
    def __init__(self, path: str | Path, entries: list[GalaxyWorkflowRegistryEntry] | None = None) -> None:
        self.path = Path(path)
        self.entries = list(entries or [])

    @classmethod
    def load(cls, path: str | Path) -> "GalaxyWorkflowRegistry":
        registry_path = Path(path)
        if not registry_path.is_file():
            return cls(registry_path, [])
        with registry_path.open("rb") as handle:
            raw = tomllib.load(handle)
        workflow_payloads = dict(raw.get("workflows", {}) or {})
        entries = [
            GalaxyWorkflowRegistryEntry.from_dict(str(registry_id), dict(payload or {}))
            for registry_id, payload in sorted(workflow_payloads.items())
            if isinstance(payload, dict)
        ]
        return cls(registry_path, entries)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(self.to_toml(), encoding="utf-8")

    def to_toml(self) -> str:
        lines = ["[registry]", "version = 1", ""]
        for entry in sorted(self.entries, key=lambda item: item.registry_id):
            lines.append(f"[workflows.{entry.registry_id}]")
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
    ) -> list[GalaxyWorkflowRegistryEntry]:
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

    def add_entry(self, entry: GalaxyWorkflowRegistryEntry) -> GalaxyWorkflowRegistryEntry:
        self.entries = [item for item in self.entries if item.registry_id != entry.registry_id]
        self.entries.append(entry)
        return entry

    def promote_candidate(
        self,
        candidate: dict[str, Any],
        *,
        analysis_subtype: str,
        server_name: str = "base",
        registry_id: str | None = None,
    ) -> GalaxyWorkflowRegistryEntry:
        workflow_id = str(candidate.get("id") or candidate.get("candidate_id") or candidate.get("workflow_id") or "").strip()
        candidate_id = registry_id or _safe_identifier(str(candidate.get("name") or workflow_id or analysis_subtype))
        input_roles = _string_dict(candidate.get("input_role_mapping") or candidate.get("input_roles"))
        output_roles = _string_dict(candidate.get("output_role_mapping") or candidate.get("output_roles"))
        source_type = str(candidate.get("source") or candidate.get("source_type") or "account").strip().lower()
        if source_type not in VALID_SOURCES:
            source_type = "published" if bool(candidate.get("published") or candidate.get("importable")) else "account"
        entry = GalaxyWorkflowRegistryEntry(
            registry_id=_dedupe_registry_id(candidate_id, {item.registry_id for item in self.entries}),
            server_name=str(server_name or "base").strip() or "base",
            workflow_id=workflow_id,
            source_type=source_type,
            status="trusted_provenance",
            analysis_subtypes=[str(analysis_subtype).strip()],
            inputs_by=_normalize_choice(candidate.get("inputs_by"), VALID_INPUTS_BY, default="step_id"),
            input_roles=input_roles,
            output_roles=output_roles,
            selection_keywords=_string_list(candidate.get("selection_keywords")),
            description=str(candidate.get("name") or candidate.get("annotation") or workflow_id).strip(),
            provenance={
                "promoted_from_candidate": workflow_id,
                "candidate_source": source_type,
                "published": bool(candidate.get("published")),
                "importable": bool(candidate.get("importable")),
            },
        )
        return self.add_entry(entry)

    def promote_from_source(
        self,
        source: Any,
        *,
        workflow_id: str,
        server_name: str = "base",
        registry_id: str | None = None,
        status: str = "trusted_provenance",
        validation: dict[str, Any] | None = None,
        analysis_subtype: str | None = None,
    ) -> GalaxyWorkflowRegistryEntry:
        if status not in {"trusted_provenance", "trusted_validated"}:
            raise ValueError("Galaxy workflow promotion status must be trusted_provenance or trusted_validated.")
        if getattr(source, "kind", "") != "workflow":
            raise ValueError("Trusted source is not a Galaxy workflow entry.")
        bound_workflow_id = str(workflow_id or "").strip()
        if not bound_workflow_id:
            raise ValueError("A server-bound workflow_id is required to promote a trusted workflow source.")
        candidate_id = registry_id or _safe_identifier(str(getattr(source, "source_id", "")))
        source_subtypes = list(getattr(source, "analysis_subtypes", []) or [])
        entry = GalaxyWorkflowRegistryEntry(
            registry_id=_dedupe_registry_id(candidate_id, {item.registry_id for item in self.entries}),
            server_name=str(server_name or "base").strip() or "base",
            workflow_id=bound_workflow_id,
            source_type="account",
            status=status,
            analysis_subtypes=[str(analysis_subtype).strip()] if analysis_subtype else source_subtypes,
            inputs_by=_normalize_choice(getattr(source, "inputs_by", None), VALID_INPUTS_BY, default="step_id"),
            input_roles=dict(getattr(source, "input_roles", {}) or {}),
            output_roles=dict(getattr(source, "output_roles", {}) or {}),
            selection_keywords=list(getattr(source, "selection_keywords", []) or []),
            description=str(getattr(source, "description", "") or getattr(source, "source_id", "") or bound_workflow_id).strip(),
            source_id=str(getattr(source, "source_id", "") or "").strip(),
            provenance={
                "provider": str(getattr(source, "provider", "") or ""),
                "source_repo": str(getattr(source, "source_repo", "") or ""),
                "source_path": str(getattr(source, "source_path", "") or ""),
                "source_ref": str(getattr(source, "source_ref", "") or ""),
                "source_url": str(getattr(source, "source_url", "") or ""),
                "content_sha256": str(getattr(source, "content_sha256", "") or ""),
                "content_pinned": bool(getattr(source, "content_pinned", False)),
                "workflow_trs_id": str(getattr(source, "workflow_trs_id", "") or ""),
                "promoted_from_source": str(getattr(source, "source_id", "") or ""),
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
        checks = [validate_registry_entry(entry, client=client) for entry in entries]
        return {
            "ok": all(check["ok"] for check in checks),
            "path": str(self.path),
            "entry_count": len(entries),
            "checks": checks,
        }

    @staticmethod
    def legacy_entries(server_name: str, workflow_mappings: dict[str, dict[str, Any]]) -> list[GalaxyWorkflowRegistryEntry]:
        entries: list[GalaxyWorkflowRegistryEntry] = []
        for analysis_subtype, raw_mapping in sorted((workflow_mappings or {}).items()):
            mapping = dict(raw_mapping or {})
            workflow_id = str(mapping.get("workflow_id") or "").strip()
            if is_placeholder_workflow_id(workflow_id, [str(analysis_subtype)]):
                continue
            entries.append(
                GalaxyWorkflowRegistryEntry(
                    registry_id=f"legacy_{_safe_identifier(str(analysis_subtype))}",
                    server_name=server_name,
                    workflow_id=workflow_id,
                    source_type="account",
                    status="trusted_provenance",
                    analysis_subtypes=[str(analysis_subtype)],
                    inputs_by=str(mapping.get("inputs_by") or "step_id"),
                    input_roles=_string_dict(mapping.get("input_roles")),
                    output_roles=_string_dict(mapping.get("output_roles")),
                    selection_keywords=_string_list(mapping.get("selection_keywords")),
                    description=str(mapping.get("description") or f"Legacy mapping for {analysis_subtype}").strip(),
                    provenance={"source": "legacy_workflow_mappings"},
                )
            )
        return entries


def validate_registry_entry(entry: GalaxyWorkflowRegistryEntry, *, client: Any | None = None) -> dict[str, Any]:
    issues: list[str] = []
    details: dict[str, Any] = {"trust_tier": entry.trust_tier}
    if not entry.has_valid_workflow_id():
        issues.append("invalid_or_placeholder_workflow_id")
    if entry.status == "disabled":
        issues.append("workflow_entry_disabled")
    if not entry.analysis_subtypes:
        issues.append("missing_analysis_subtypes")
    if not entry.input_roles:
        issues.append("missing_input_role_mapping")
    if client is not None and not issues:
        try:
            exists = bool(client.workflow_exists(entry.workflow_id))
            details["account_visible"] = exists
            workflow_details = dict(client.show_workflow(entry.workflow_id) or {}) if exists or entry.source_type == "published" else {}
            details["workflow_name"] = str(workflow_details.get("name") or "")
            missing_tools = list(workflow_details.get("missing_tools", []) or [])
            if missing_tools:
                issues.append("workflow_missing_tools")
                details["missing_tools"] = missing_tools
            if not exists and entry.source_type != "published":
                issues.append("workflow_not_visible")
            if not exists and entry.source_type == "published" and not bool(workflow_details.get("importable", True)):
                issues.append("workflow_not_importable")
            input_steps = _workflow_input_steps(workflow_details)
            if input_steps and not _input_roles_match(entry, input_steps):
                issues.append("input_roles_do_not_match_workflow_inputs")
                details["input_steps"] = input_steps
        except Exception as exc:
            issues.append(f"workflow_validation_failed:{exc}")
    return {
        "ok": not issues,
        "registry_id": entry.registry_id,
        "workflow_id": entry.workflow_id,
        "server_name": entry.server_name,
        "status": entry.status,
        "issues": issues,
        "details": details,
    }


def is_placeholder_workflow_id(workflow_id: str, analysis_subtypes: list[str] | tuple[str, ...] | set[str] | str | None = None) -> bool:
    normalized = str(workflow_id or "").strip().lower()
    if not normalized:
        return True
    raw_subtypes = [analysis_subtypes] if isinstance(analysis_subtypes, str) else list(analysis_subtypes or [])
    if normalized in {str(item).strip().lower() for item in raw_subtypes if str(item).strip()}:
        return True
    placeholder_tokens = ("todo", "example", "placeholder", "your-workflow-id", "workflow_id")
    return any(token in normalized for token in placeholder_tokens)


def _input_roles_match(entry: GalaxyWorkflowRegistryEntry, input_steps: list[dict[str, str]]) -> bool:
    ids = {str(item.get("id", "")).strip() for item in input_steps}
    labels = {str(item.get("label", "")).strip() for item in input_steps}
    labels_lower = {label.lower() for label in labels}
    for remote_role in entry.input_roles.values():
        value = str(remote_role).strip()
        if entry.inputs_by in {"step_id", "step_index"} and value not in ids:
            return False
        if entry.inputs_by == "name" and value not in labels and value.lower() not in labels_lower:
            return False
    return True


def _workflow_input_steps(details: dict[str, Any]) -> list[dict[str, str]]:
    if not details:
        return []
    inputs = details.get("inputs", {}) if isinstance(details, dict) else {}
    steps = details.get("steps", {}) if isinstance(details, dict) else {}
    input_steps: list[dict[str, str]] = []
    if isinstance(inputs, dict):
        for step_id, payload in inputs.items():
            item = dict(payload or {}) if isinstance(payload, dict) else {}
            input_steps.append({"id": str(step_id), "label": str(item.get("label") or item.get("name") or step_id)})
    step_values = steps.values() if isinstance(steps, dict) else list(steps or [])
    for step in step_values:
        if not isinstance(step, dict) or str(step.get("type", "")).lower() != "data_input":
            continue
        step_id = str(step.get("id") or step.get("_step_key") or step.get("order_index") or "").strip()
        label = str(step.get("label") or step.get("name") or step_id).strip()
        if step_id and not any(item["id"] == step_id for item in input_steps):
            input_steps.append({"id": step_id, "label": label})
    return input_steps


def _safe_identifier(value: str) -> str:
    text = re.sub(r"[^A-Za-z0-9_]+", "_", str(value or "").strip().lower()).strip("_")
    return text or "workflow"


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
