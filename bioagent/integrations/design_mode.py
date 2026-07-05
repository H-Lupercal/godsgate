from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path

from bioagent.config import DesignModeSettings
from bioagent.integrations.local_models import LocalModelUnavailableError, gpu_available, paths_present
from bioagent.integrations.model_service import ModelServiceNotFoundError, ModelServiceRequestError
from bioagent.models import DesignCandidate, DockingPose


@dataclass
class DesignModeClient:
    settings: DesignModeSettings

    def available(self) -> bool:
        ready, _ = self.readiness()
        return ready

    def readiness(self) -> tuple[bool, str | None]:
        if not self.settings.enabled:
            return False, "design_mode_disabled"
        if not self.settings.biosecurity_ack:
            return False, "biosecurity_ack_required"
        if not paths_present(self.settings.weights_dir):
            return False, "weights_missing"
        repos = [self.settings.rfdiffusion_repo_path, self.settings.proteinmpnn_repo_path, self.settings.diffdock_repo_path]
        if not any(paths_present(path) for path in repos):
            return False, "weights_missing"
        if self.settings.needs_gpu and not gpu_available():
            return False, "gpu_unavailable"
        return True, None

    def design_backbone(self, target_spec: dict, query_id: str = "design") -> list[DesignCandidate]:
        self._ensure()
        return parse_design_candidates(self._run_design_backend("rfdiffusion", target_spec, query_id), method="RFdiffusion")

    def design_sequence(self, backbone_pdb: str, query_id: str = "design") -> list[DesignCandidate]:
        self._ensure()
        if not str(backbone_pdb or "").strip():
            raise ValueError("backbone_pdb is required.")
        return parse_design_candidates(self._run_design_backend("proteinmpnn", {"backbone_pdb": backbone_pdb}, query_id), method="ProteinMPNN")

    def dock_ligand(self, receptor_pdb: str, ligand: str, query_id: str = "dock") -> list[DockingPose]:
        self._ensure()
        if not str(receptor_pdb or "").strip() or not str(ligand or "").strip():
            raise ValueError("receptor_pdb and ligand are required.")
        return parse_docking_poses(self._run_design_backend("diffdock", {"receptor_pdb": receptor_pdb, "ligand": ligand}, query_id))

    def _ensure(self) -> None:
        ready, blocker = self.readiness()
        if ready:
            return
        raise LocalModelUnavailableError(f"Design mode is unavailable ({blocker}).", blocker=str(blocker or "design_mode_disabled"))

    def _run_design_backend(self, backend: str, payload: dict, query_id: str) -> str:
        raise ModelServiceRequestError(
            f"{backend} execution requires a verified local runner. Design mode stays blocked until backend commands are configured."
        )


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
