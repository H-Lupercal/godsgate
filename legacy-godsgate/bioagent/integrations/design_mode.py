from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path

from bioagent.config import DesignModeSettings
from bioagent.execution_policy import require_hosted_gateway
from bioagent.integrations.model_service import (
    CapabilityReadiness,
    ModelServiceNotFoundError,
    ModelServiceRequestError,
    readiness_ready,
)
from bioagent.integrations.model_service import ModelBlocker
from bioagent.integrations.modal_gateway import ModalGatewayClient
from bioagent.models import DesignCandidate, DockingPose


@dataclass
class DesignModeClient:
    settings: DesignModeSettings
    gateway: ModalGatewayClient | None = None

    def available(self) -> bool:
        return readiness_ready(self.readiness())

    def readiness(self) -> CapabilityReadiness | tuple[bool, str | None]:
        if not self.settings.enabled:
            return False, ModelBlocker.UNSAFE_DESIGN_MODE_DISABLED.value
        if not self.settings.biosecurity_ack:
            return False, ModelBlocker.UNSAFE_DESIGN_MODE_DISABLED.value
        if self.gateway is None:
            return False, ModelBlocker.MANAGED_ENDPOINT_MISSING.value
        return self.gateway.operation_readiness("rfdiffusion")

    def design_backbone(self, target_spec: dict, query_id: str = "design") -> list[DesignCandidate]:
        self._ensure_hosted_safety()
        gateway = require_hosted_gateway("rfdiffusion", self.gateway)
        output = gateway.execute(
            "rfdiffusion",
            {
                "target_spec": dict(target_spec or {}),
                "query_id": query_id,
                "max_candidates": self.settings.max_candidates,
            },
        )
        candidates = parse_design_candidates(json.dumps(output), method="RFdiffusion")
        return self._bounded(candidates)

    def design_sequence(self, backbone_pdb: str, query_id: str = "design") -> list[DesignCandidate]:
        if not str(backbone_pdb or "").strip():
            raise ValueError("backbone_pdb is required.")
        self._ensure_hosted_safety()
        gateway = require_hosted_gateway("proteinmpnn", self.gateway)
        output = gateway.execute(
            "proteinmpnn",
            {
                "backbone_pdb": backbone_pdb,
                "query_id": query_id,
                "max_candidates": self.settings.max_candidates,
            },
        )
        return self._bounded(
            parse_design_candidates(json.dumps(output), method="ProteinMPNN")
        )

    def dock_ligand(self, receptor_pdb: str, ligand: str, query_id: str = "dock") -> list[DockingPose]:
        if not str(receptor_pdb or "").strip() or not str(ligand or "").strip():
            raise ValueError("receptor_pdb and ligand are required.")
        self._ensure_hosted_safety()
        gateway = require_hosted_gateway("diffdock", self.gateway)
        output = gateway.execute(
            "diffdock",
            {
                "receptor_pdb": receptor_pdb,
                "ligand": ligand,
                "query_id": query_id,
                "max_candidates": self.settings.max_candidates,
            },
        )
        poses = parse_docking_poses(json.dumps(output))
        if len(poses) > self.settings.max_candidates:
            raise ModelServiceRequestError(
                "Hosted DiffDock returned more poses than the configured safety cap.",
                blocker=ModelBlocker.OUTPUT_INVALID.value,
            )
        return poses

    def _ensure_hosted_safety(self) -> None:
        if not self.settings.enabled or not self.settings.biosecurity_ack:
            raise ModelServiceRequestError(
                "Hosted design requires design_mode.enabled and explicit biosecurity_ack.",
                blocker=ModelBlocker.UNSAFE_DESIGN_MODE_DISABLED.value,
            )
        if self.settings.max_candidates < 1 or self.settings.max_candidates > 32:
            raise ModelServiceRequestError(
                "design_mode.max_candidates must be between 1 and 32.",
                blocker=ModelBlocker.UNSAFE_DESIGN_MODE_DISABLED.value,
            )

    def _bounded(self, candidates: list[DesignCandidate]) -> list[DesignCandidate]:
        if len(candidates) > self.settings.max_candidates:
            raise ModelServiceRequestError(
                "Hosted design returned more candidates than the configured safety cap.",
                blocker=ModelBlocker.OUTPUT_INVALID.value,
            )
        return candidates


def parse_design_candidates(text: str, *, method: str) -> list[DesignCandidate]:
    payload = _json_payload(text)
    candidates = payload.get("candidates") if isinstance(payload, dict) else None
    rows = candidates if isinstance(candidates, list) else ([payload] if payload else [])
    parsed: list[DesignCandidate] = []
    for index, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            continue
        sequence = str(row.get("sequence") or "")
        backbone = str(row.get("backbone_pdb") or row.get("pdb") or "")
        if not sequence and not backbone:
            continue
        parsed.append(
            DesignCandidate(
                candidate_id=str(row.get("candidate_id") or f"{method.lower()}_{index}"),
                sequence=sequence,
                backbone_pdb=backbone,
                method=str(row.get("method") or method),
                parameters=dict(row.get("parameters") or {}),
                model=str(row.get("model") or method),
                source_url=str(row.get("source_url") or ""),
            )
        )
    if not parsed:
        raise ModelServiceNotFoundError(f"{method} produced no design candidates.")
    return parsed


def parse_docking_poses(text: str) -> list[DockingPose]:
    payload = _json_payload(text)
    poses = payload.get("poses") if isinstance(payload, dict) else None
    rows = poses if isinstance(poses, list) else ([payload] if payload else [])
    parsed: list[DockingPose] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        pose = str(row.get("pose_pdb") or row.get("pdb") or "")
        ligand = str(row.get("ligand") or "")
        receptor = str(row.get("receptor") or row.get("receptor_pdb") or "")
        if not pose:
            continue
        parsed.append(
            DockingPose(
                ligand=ligand,
                receptor=receptor,
                pose_pdb=pose,
                confidence=_to_float(row.get("confidence") or row.get("score")),
                model=str(row.get("model") or "DiffDock"),
                source_url=str(row.get("source_url") or ""),
            )
        )
    if not parsed:
        raise ModelServiceNotFoundError("DiffDock produced no docking poses.")
    return parsed


def _json_payload(text: str) -> dict:
    try:
        payload = json.loads(str(text or "").strip())
    except Exception:
        path = Path(str(text or ""))
        if path.exists():
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                return {}
        else:
            return {}
    return dict(payload) if isinstance(payload, dict) else {}


def _to_float(value: object) -> float | None:
    try:
        if value in (None, ""):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None
