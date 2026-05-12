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
    # Supports JSON as a strict subset and otherwise a narrow indentation-based mapping/list format.
    stripped = text.strip()
    if not stripped:
        return {}
    if stripped.startswith("{"):
        return json.loads(stripped)
    result: dict[str, object] = {}
    stack: list[tuple[int, object]] = [(-1, result)]
    key_stack: list[str | None] = [None]
    for raw_line in text.splitlines():
        if not raw_line.strip() or raw_line.lstrip().startswith("#"):
            continue
        indent = len(raw_line) - len(raw_line.lstrip(" "))
        line = raw_line.strip()
        while len(stack) > 1 and indent <= stack[-1][0]:
            stack.pop()
            key_stack.pop()
        parent = stack[-1][1]
        if line.startswith("- "):
            value = _parse_scalar(line[2:].strip())
            if not isinstance(parent, list):
                new_list: list[object] = []
                owner = stack[-2][1]
                owner_key = key_stack[-1]
                if isinstance(owner, dict) and owner_key is not None:
                    owner[owner_key] = new_list
                    stack[-1] = (stack[-1][0], new_list)
                    parent = new_list
                else:
                    raise ValueError("Unsupported YAML fallback structure.")
            parent.append(value)
            continue
        if ":" not in line:
            raise ValueError("Fallback YAML parser could not parse line: " + line)
        key, raw_value = line.split(":", 1)
        key = key.strip()
        raw_value = raw_value.strip()
        if raw_value == "":
            next_container: object = {}
            if isinstance(parent, dict):
                parent[key] = next_container
            else:
                raise ValueError("Unsupported YAML fallback mapping parent.")
            stack.append((indent, next_container))
            key_stack.append(key)
            continue
        if raw_value == "[]":
            value = []
        elif raw_value == "{}":
            value = {}
        else:
            value = _parse_scalar(raw_value)
        if isinstance(parent, dict):
            parent[key] = value
            if isinstance(value, (dict, list)):
                stack.append((indent, value))
                key_stack.append(key)
    return result


def _parse_scalar(value: str):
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
