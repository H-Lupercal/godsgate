from __future__ import annotations

from pathlib import Path

import yaml

from bioagent.workflow.schema import WorkflowConfig


def load_workflow(path: str | Path) -> WorkflowConfig:
    workflow_path = Path(path)
    raw = yaml.safe_load(workflow_path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"Workflow file {workflow_path} must contain a mapping at the top level.")
    return WorkflowConfig.from_dict(raw)
