from __future__ import annotations

from pathlib import Path
import json

from bioagent.models import PipelineState, StepRecord, to_jsonable
from bioagent.utils import slugify


class StateStore:
    def __init__(self, input_value: str, output_root: str) -> None:
        run_id = slugify(input_value) + "-" + PipelineState.now_iso().replace(":", "").replace("-", "")
        output_dir = str(Path(output_root) / run_id)
        self.state = PipelineState(
            run_id=run_id,
            input_value=input_value,
            started_at=PipelineState.now_iso(),
            output_dir=output_dir,
        )

    @classmethod
    def load(cls, state_path: str | Path) -> "StateStore":
        path = Path(state_path)
        payload = json.loads(path.read_text(encoding="utf-8"))
        loaded = PipelineState.from_dict(payload)
        instance = cls.__new__(cls)
        instance.state = loaded
        return instance

    def start_step(self, name: str, details: dict | None = None) -> None:
        self.state.steps.append(
            StepRecord(
                name=name,
                status="running",
                started_at=PipelineState.now_iso(),
                details=details or {},
            )
        )

    def finish_step(self, name: str, details: dict | None = None) -> None:
        for step in reversed(self.state.steps):
            if step.name == name and step.status == "running":
                step.status = "completed"
                step.finished_at = PipelineState.now_iso()
                if details:
                    step.details.update(details)
                break

    def fail_step(self, name: str, error: str) -> None:
        self.state.errors.append(error)
        for step in reversed(self.state.steps):
            if step.name == name and step.status == "running":
                step.status = "failed"
                step.finished_at = PipelineState.now_iso()
                step.details["error"] = error
                break

    def skip_step(self, name: str, reason: str, *, record_error: bool = False) -> None:
        if record_error:
            self.state.errors.append(reason)
        for step in reversed(self.state.steps):
            if step.name == name and step.status == "running":
                step.status = "skipped"
                step.finished_at = PipelineState.now_iso()
                step.details["reason"] = reason
                break

    def set_context(self, key: str, value) -> None:
        self.state.context[key] = value

    def append_event(self, event_type: str, payload: dict | None = None) -> str:
        output_path = Path(self.state.output_dir)
        output_path.mkdir(parents=True, exist_ok=True)
        event_path = output_path / "events.jsonl"
        record = {
            "timestamp": PipelineState.now_iso(),
            "event": event_type,
            "payload": payload or {},
        }
        with event_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(to_jsonable(record)) + "\n")
        self.state.context["events_path"] = str(event_path)
        return str(event_path)

    def ensure_subdir(self, name: str) -> str:
        path = Path(self.state.output_dir) / name
        path.mkdir(parents=True, exist_ok=True)
        return str(path)

    def persist(self) -> str:
        output_path = Path(self.state.output_dir)
        output_path.mkdir(parents=True, exist_ok=True)
        state_path = output_path / "state.json"
        state_path.write_text(json.dumps(to_jsonable(self.state), indent=2), encoding="utf-8")
        return str(state_path)
