from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from subprocess import CompletedProcess
import sys
from types import SimpleNamespace
from unittest.mock import patch

from bioagent.integrations.local_models import (
    AcceleratorStatus,
    accelerator_status,
    gpu_available,
    local_model_readiness,
    paths_present,
    require_gpu_memory,
)
from bioagent.integrations.model_service import ModelBlocker


class LocalModelHelperTests(unittest.TestCase):
    def test_paths_present_requires_all_non_empty_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            path = Path(tempdir) / "weights"
            path.write_text("x", encoding="utf-8")

            self.assertTrue(paths_present(str(path)))
            self.assertFalse(paths_present(str(path), ""))
            self.assertFalse(paths_present(str(path), str(Path(tempdir) / "missing")))

    def test_local_model_readiness_precedence(self) -> None:
        self.assertEqual(local_model_readiness(enabled=False, weights_present=True, license_accepted=True, needs_gpu=False), (False, "disabled"))
        self.assertEqual(local_model_readiness(enabled=True, weights_present=False, license_accepted=True, needs_gpu=False), (False, "weights_missing"))
        self.assertEqual(local_model_readiness(enabled=True, weights_present=True, license_accepted=False, needs_gpu=False), (False, "license_not_accepted"))
        self.assertEqual(local_model_readiness(enabled=True, weights_present=True, license_accepted=True, needs_gpu=True, gpu_ok=False), (False, "gpu_unavailable"))
        self.assertEqual(local_model_readiness(enabled=True, weights_present=True, license_accepted=True, needs_gpu=True, gpu_ok=True), (True, None))

    def test_gpu_available_never_raises_when_nvidia_smi_is_absent(self) -> None:
        with patch("bioagent.integrations.local_models.shutil.which", return_value=None):
            self.assertFalse(gpu_available())


class AcceleratorStatusTests(unittest.TestCase):
    def test_no_gpu_returns_unavailable_status(self) -> None:
        torch = SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: False))
        with (
            patch.dict(sys.modules, {"torch": torch}),
            patch("bioagent.integrations.local_models.shutil.which", return_value=None),
        ):
            status = accelerator_status()

        self.assertEqual(status, AcceleratorStatus(False, "none", (), None, None))

    def test_torch_cuda_reports_devices_and_largest_free_memory(self) -> None:
        cuda = SimpleNamespace(
            is_available=lambda: True,
            device_count=lambda: 2,
            get_device_name=lambda index: ("GPU A", "GPU B")[index],
            mem_get_info=lambda index: ((2, 6)[index] * 1024**2, (8, 12)[index] * 1024**2),
        )
        with patch.dict(sys.modules, {"torch": SimpleNamespace(cuda=cuda)}):
            status = accelerator_status()

        self.assertTrue(status.available)
        self.assertEqual(status.kind, "cuda")
        self.assertEqual(status.devices, ("GPU A", "GPU B"))
        self.assertEqual(status.free_memory_mb, 6)
        self.assertEqual(status.total_memory_mb, 12)

    def test_torch_cuda_remains_available_when_memory_probe_fails(self) -> None:
        def unavailable_memory(index: int) -> tuple[int, int]:
            raise RuntimeError(f"memory unavailable for device {index}")

        cuda = SimpleNamespace(
            is_available=lambda: True,
            device_count=lambda: 1,
            get_device_name=lambda index: "GPU A",
            mem_get_info=unavailable_memory,
        )
        with (
            patch.dict(sys.modules, {"torch": SimpleNamespace(cuda=cuda)}),
            patch("bioagent.integrations.local_models.shutil.which", return_value=None),
        ):
            status = accelerator_status()

        self.assertTrue(status.available)
        self.assertEqual(status.devices, ("GPU A",))
        self.assertIsNone(status.free_memory_mb)
        self.assertIsNone(status.total_memory_mb)

    def test_nvidia_smi_reports_device_names_and_memory(self) -> None:
        torch = SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: False))
        completed = CompletedProcess(
            args=["nvidia-smi"],
            returncode=0,
            stdout="A100, 40536, 81920\nL4, 18000, 23034\n",
            stderr="",
        )
        with (
            patch.dict(sys.modules, {"torch": torch}),
            patch("bioagent.integrations.local_models.shutil.which", return_value="/usr/bin/nvidia-smi"),
            patch("bioagent.integrations.local_models.subprocess.run", return_value=completed) as run,
        ):
            status = accelerator_status()

        self.assertEqual(status.devices, ("A100", "L4"))
        self.assertEqual(status.free_memory_mb, 40536)
        self.assertEqual(status.total_memory_mb, 81920)
        run.assert_called_once_with(
            [
                "/usr/bin/nvidia-smi",
                "--query-gpu=name,memory.free,memory.total",
                "--format=csv,noheader,nounits",
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )

    def test_minimum_memory_distinguishes_absent_and_insufficient_gpu(self) -> None:
        self.assertEqual(
            require_gpu_memory(AcceleratorStatus(False, "none", (), None, None), 8000),
            (False, ModelBlocker.GPU_UNAVAILABLE),
        )
        self.assertEqual(
            require_gpu_memory(AcceleratorStatus(True, "cuda", ("L4",), 4000, 23034), 8000),
            (False, ModelBlocker.INSUFFICIENT_GPU_MEMORY),
        )
        self.assertEqual(
            require_gpu_memory(AcceleratorStatus(True, "cuda", ("A100",), 40000, 81920), 8000),
            (True, None),
        )


if __name__ == "__main__":
    unittest.main()
