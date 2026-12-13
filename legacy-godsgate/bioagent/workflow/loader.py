from __future__ import annotations

from pathlib import Path
import json

try:
    import yaml
except Exception:  # pragma: no cover - exercised only when PyYAML is absent.
    yaml = None

from bioagent.workflow.schema import WorkflowConfig


def load_workflow(path: str | Path) -> WorkflowConfig:
    workflow_path = Path(path)
    text = workflow_path.read_text(encoding="utf-8")
    if yaml is not None:
        raw = yaml.safe_load(text) or {}
    else:
        raw = _fallback_yaml_mapping(text)
    if not isinstance(raw, dict):
        raise ValueError(f"Workflow file {workflow_path} must contain a mapping at the top level.")
    return WorkflowConfig.from_dict(raw)


def _fallback_yaml_mapping(text: str) -> dict:
    # Minimal fallback for the repo's hand-authored workflow files when PyYAML is unavailable.
    # Supports JSON as a strict subset and otherwise an indentation-based mapping/list format.
    stripped = text.strip()
    if not stripped:
        return {}
    if stripped.startswith("{"):
        return json.loads(stripped)
    lines: list[tuple[int, str]] = []
    for raw_line in text.splitlines():
        if not raw_line.strip() or raw_line.lstrip().startswith("#"):
            continue
        indent = len(raw_line) - len(raw_line.lstrip(" "))
        lines.append((indent, raw_line.strip()))
    parsed, index = _parse_block(lines, 0)
    if index != len(lines):
        raise ValueError("Fallback YAML parser did not consume the entire document.")
    if not isinstance(parsed, dict):
        raise ValueError("Fallback YAML parser requires a top-level mapping.")
    return parsed


def _parse_block(lines: list[tuple[int, str]], index: int) -> tuple[object, int]:
    if index >= len(lines):
        return {}, index
    indent, content = lines[index]
    if content.startswith("- "):
        return _parse_list(lines, index, indent)
    return _parse_mapping(lines, index, indent)


def _parse_mapping(lines: list[tuple[int, str]], index: int, indent: int) -> tuple[dict[str, object], int]:
    result: dict[str, object] = {}
    while index < len(lines):
        line_indent, content = lines[index]
        if line_indent < indent:
            break
        if line_indent > indent:
            raise ValueError("Unsupported YAML fallback mapping parent.")
        if content.startswith("- "):
            break
        key, has_value, raw_value = _split_mapping_entry(content)
        index += 1
        if has_value:
            result[key] = _parse_scalar(raw_value)
            continue
        if index < len(lines) and lines[index][0] > indent:
            value, index = _parse_block(lines, index)
        else:
            value = {}
        result[key] = value
    return result, index


def _parse_list(lines: list[tuple[int, str]], index: int, indent: int) -> tuple[list[object], int]:
    result: list[object] = []
    while index < len(lines):
        line_indent, content = lines[index]
        if line_indent < indent:
            break
        if line_indent > indent:
            raise ValueError("Unsupported YAML fallback list parent.")
        if not content.startswith("- "):
            break
        item_text = content[2:].strip()
        index += 1
        if not item_text:
            if index < len(lines) and lines[index][0] > indent:
                value, index = _parse_block(lines, index)
            else:
                value = None
            result.append(value)
            continue
        if _looks_like_mapping_entry(item_text):
            key, has_value, raw_value = _split_mapping_entry(item_text)
            item: dict[str, object] = {}
            if has_value:
                item[key] = _parse_scalar(raw_value)
            else:
                if index < len(lines) and lines[index][0] > indent:
                    value, index = _parse_block(lines, index)
                else:
                    value = {}
                item[key] = value
            if index < len(lines) and lines[index][0] > indent:
                extra, index = _parse_mapping(lines, index, lines[index][0])
                item.update(extra)
            result.append(item)
            continue
        result.append(_parse_scalar(item_text))
    return result, index


def _looks_like_mapping_entry(value: str) -> bool:
    return value.endswith(":") or ": " in value


def _split_mapping_entry(value: str) -> tuple[str, bool, str]:
    if ":" not in value:
        raise ValueError("Fallback YAML parser could not parse line: " + value)
    key, raw_value = value.split(":", 1)
    key = key.strip()
    raw_value = raw_value.strip()
    return key, raw_value != "", raw_value


def _parse_scalar(value: str):
    if value == "{}":
        return {}
    if value.startswith("[") and value.endswith("]"):
        inner = value[1:-1].strip()
        if not inner:
            return []
        return [_parse_scalar(item.strip()) for item in inner.split(",")]
    lowered = value.lower()
    if lowered == "true":
        return True
    if lowered == "false":
        return False
    if lowered == "null":
        return None
    if value.startswith('"') and value.endswith('"'):
        return value[1:-1]
    if value.startswith("'") and value.endswith("'"):
        return value[1:-1]
    try:
        if "." in value:
            return float(value)
        return int(value)
    except ValueError:
        return value
