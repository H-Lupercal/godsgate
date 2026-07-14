from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess

from bioagent.integrations.model_service import ModelBlocker


@dataclass(frozen=True)
class AcceleratorStatus:
    available: bool
    kind: str
    devices: tuple[str, ...]
    free_memory_mb: int | None
    total_memory_mb: int | None


class LocalModelUnavailableError(RuntimeError):
    """Raised when a local model cannot run honestly."""

    def __init__(self, message: str, *, blocker: str) -> None:
        super().__init__(message)
        self.blocker = blocker


def gpu_available() -> bool:
    return accelerator_status().available


def accelerator_status() -> AcceleratorStatus:
    torch_status = _torch_accelerator_status()
    if torch_status is not None and torch_status.available:
        return torch_status

    nvidia_status = _nvidia_smi_accelerator_status()
    if nvidia_status is not None:
        return nvidia_status
    return AcceleratorStatus(False, "none", (), None, None)


def _torch_accelerator_status() -> AcceleratorStatus | None:
    try:
        import torch  # type: ignore

        if not bool(torch.cuda.is_available()):
            return None
        count = max(1, int(torch.cuda.device_count()))
        devices = tuple(str(torch.cuda.get_device_name(index)) for index in range(count))
        memory: list[tuple[int, int]] = []
        mem_get_info = getattr(torch.cuda, "mem_get_info", None)
        if callable(mem_get_info):
            try:
                for index in range(count):
                    free_bytes, total_bytes = mem_get_info(index)
                    memory.append((int(free_bytes) // 1024**2, int(total_bytes) // 1024**2))
            except Exception:
                memory = []
        if memory:
            free_mb, total_mb = max(memory, key=lambda item: item[0])
        else:
            free_mb, total_mb = None, None
        return AcceleratorStatus(True, "cuda", devices, free_mb, total_mb)
    except Exception:
        return None


def _nvidia_smi_accelerator_status() -> AcceleratorStatus | None:
    nvidia_smi = shutil.which("nvidia-smi")
    if not nvidia_smi:
        return None
    try:
        result = subprocess.run(
            [
                nvidia_smi,
                "--query-gpu=name,memory.free,memory.total",
                "--format=csv,noheader,nounits",
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode != 0:
            return None
        rows: list[tuple[str, int, int]] = []
        for line in str(result.stdout or "").splitlines():
            parts = [part.strip() for part in line.rsplit(",", 2)]
            if len(parts) != 3 or not parts[0]:
                return None
            rows.append((parts[0], int(parts[1]), int(parts[2])))
        if not rows:
            return None
        _, free_mb, total_mb = max(rows, key=lambda item: item[1])
        return AcceleratorStatus(
            True,
            "cuda",
            tuple(row[0] for row in rows),
            free_mb,
            total_mb,
        )
    except Exception:
        return None


def require_gpu_memory(
    status: AcceleratorStatus,
    minimum_mb: int,
) -> tuple[bool, ModelBlocker | None]:
    if minimum_mb < 0:
        raise ValueError("minimum_mb cannot be negative")
    if not status.available:
        return False, ModelBlocker.GPU_UNAVAILABLE
    if status.free_memory_mb is None or status.free_memory_mb < minimum_mb:
        return False, ModelBlocker.INSUFFICIENT_GPU_MEMORY
    return True, None


def paths_present(*paths: str) -> bool:
    values = [str(path or "").strip() for path in paths]
    if not values or any(not value for value in values):
        return False
    return all(Path(value).exists() for value in values)


def local_model_readiness(
    *,
    enabled: bool,
    weights_present: bool,
    license_accepted: bool,
    needs_gpu: bool,
    gpu_ok: bool | None = None,
) -> tuple[bool, str | None]:
    if not enabled:
        return False, "disabled"
    if not weights_present:
        return False, "weights_missing"
    if not license_accepted:
        return False, "license_not_accepted"
    resolved_gpu_ok = gpu_available() if gpu_ok is None else bool(gpu_ok)
    if needs_gpu and not resolved_gpu_ok:
        return False, "gpu_unavailable"
    return True, None
