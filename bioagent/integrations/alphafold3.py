from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from bioagent.config import AlphaFold3Settings
from bioagent.integrations.local_models import LocalModelUnavailableError, gpu_available, paths_present
from bioagent.integrations.local_complex import parse_local_complex_output
from bioagent.integrations.model_service import ModelServiceRequestError
from bioagent.models import ComplexPrediction


@dataclass
class AlphaFold3Client:
    settings: AlphaFold3Settings

    def available(self) -> bool:
        ready, _ = self.readiness()
        return ready

    def readiness(self) -> tuple[bool, str | None]:
        if not self.settings.enabled:
            return False, "disabled"
        if not (self.settings.weights_terms_accepted and self.settings.non_commercial_ack):
            return False, "af3_terms_not_accepted"
        if not paths_present(self.settings.weights_dir, self.settings.databases_dir):
            return False, "weights_missing"
        if not shutil.which(self.settings.run_bin):
            return False, "backend_not_installed"
        if self.settings.needs_gpu and not gpu_available():
            return False, "gpu_unavailable"
        return True, None

    def predict_complex(self, components: list[dict], query_id: str = "complex") -> ComplexPrediction:
        self._ensure()
        with tempfile.TemporaryDirectory(prefix="bioagent-af3-") as tempdir:
            root = Path(tempdir)
            input_path = root / "input.json"
            out_dir = root / "out"
            input_path.write_text(json.dumps({"name": query_id, "components": components}), encoding="utf-8")
            command = [
                self.settings.run_bin,
                "--json_path",
                str(input_path),
                "--model_dir",
                self.settings.weights_dir,
                "--db_dir",
                self.settings.databases_dir,
                "--output_dir",
                str(out_dir),
            ]
            try:
                subprocess.run(command, check=True, capture_output=True, text=True, timeout=self.settings.timeout_seconds)
            except subprocess.SubprocessError as exc:
                raise ModelServiceRequestError(f"AlphaFold 3 prediction failed: {exc}") from exc
            return parse_local_complex_output(out_dir, query_id=query_id, components=components, model="AlphaFold 3")

    def _ensure(self) -> None:
        ready, blocker = self.readiness()
        if ready:
            return
        raise LocalModelUnavailableError(f"AlphaFold 3 is unavailable ({blocker}).", blocker=str(blocker or "disabled"))
