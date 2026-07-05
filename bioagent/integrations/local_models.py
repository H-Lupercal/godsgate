from __future__ import annotations

from pathlib import Path
import shutil
import subprocess


class LocalModelUnavailableError(RuntimeError):
    """Raised when a local model cannot run honestly."""

    def __init__(self, message: str, *, blocker: str) -> None:
        super().__init__(message)
        self.blocker = blocker


def gpu_available() -> bool:
    try:
        import torch  # type: ignore

        if bool(torch.cuda.is_available()):
            return True
    except Exception:
        pass

    nvidia_smi = shutil.which("nvidia-smi")
    if not nvidia_smi:
        return False
    try:
        result = subprocess.run(
            [nvidia_smi, "-L"],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except Exception:
        return False
    return bool(result.returncode == 0 and "GPU" in str(result.stdout or ""))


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
