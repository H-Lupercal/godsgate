from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bioagent.integrations.local_models import gpu_available, local_model_readiness, paths_present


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


if __name__ == "__main__":
    unittest.main()
