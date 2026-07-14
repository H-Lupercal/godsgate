from __future__ import annotations

import json
from pathlib import Path
import subprocess

import pytest

from bioagent.integrations.model_service import (
    ModelServiceNotFoundError,
    ModelServiceRequestError,
)
from bioagent.integrations.process_runner import run_model_process


@pytest.fixture
def executable(tmp_path: Path) -> Path:
    path = tmp_path / "fixture-model"
    path.write_text(
        """#!/usr/bin/env python3
import json
from pathlib import Path
import sys
import time

mode = sys.argv[1]
if mode == "echo":
    print(json.dumps(sys.argv[2:]))
elif mode == "write":
    Path(sys.argv[2]).write_text("artifact", encoding="utf-8")
elif mode == "fail":
    print("visible stdout")
    print("Bearer process-secret", file=sys.stderr)
    raise SystemExit(7)
elif mode == "long":
    print("x" * 100)
    print("y" * 100, file=sys.stderr)
elif mode == "sleep":
    time.sleep(2)
""",
        encoding="utf-8",
    )
    path.chmod(0o755)
    return path


def test_executes_argument_array_without_shell_interpretation(
    executable: Path,
    tmp_path: Path,
) -> None:
    result = run_model_process(
        (str(executable), "echo", "a;b", "$(not-a-command)"),
        cwd=tmp_path,
        timeout_seconds=2,
    )

    assert json.loads(result.stdout) == ["a;b", "$(not-a-command)"]
    assert result.argv == (str(executable), "echo", "a;b", "$(not-a-command)")
    assert result.returncode == 0
    assert result.elapsed_seconds >= 0


def test_subprocess_is_started_with_isolation_and_explicit_environment(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[list[str], dict[str, object]]] = []

    def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append((argv, kwargs))
        return subprocess.CompletedProcess(argv, 0, "ok", "")

    monkeypatch.setattr("bioagent.integrations.process_runner.subprocess.run", fake_run)
    environment = {"PATH": "/usr/bin", "BIOLIB_TOKEN": "process-secret"}

    result = run_model_process(
        ("model", "predict"),
        cwd=tmp_path,
        timeout_seconds=12,
        env=environment,
        secrets=("process-secret",),
    )

    assert calls == [
        (
            ["model", "predict"],
            {
                "shell": False,
                "start_new_session": True,
                "check": False,
                "capture_output": True,
                "text": True,
                "cwd": str(tmp_path),
                "env": environment,
                "timeout": 12,
            },
        )
    ]
    assert not hasattr(result, "env")


def test_timeout_is_translated_and_secret_is_redacted(
    executable: Path,
    tmp_path: Path,
) -> None:
    with pytest.raises(ModelServiceRequestError) as caught:
        run_model_process(
            (str(executable), "sleep"),
            cwd=tmp_path,
            timeout_seconds=0.05,
            secrets=("process-secret",),
        )

    assert "timed out" in str(caught.value).lower()
    assert "process-secret" not in str(caught.value)


def test_nonzero_exit_is_translated_with_redacted_diagnostics(
    executable: Path,
    tmp_path: Path,
) -> None:
    with pytest.raises(ModelServiceRequestError) as caught:
        run_model_process(
            (str(executable), "fail"),
            cwd=tmp_path,
            timeout_seconds=2,
            secrets=("process-secret",),
        )

    assert "code 7" in str(caught.value)
    assert "process-secret" not in str(caught.value)
    assert "[REDACTED]" in str(caught.value)


def test_stdout_and_stderr_are_truncated_to_the_configured_limit(
    executable: Path,
    tmp_path: Path,
) -> None:
    result = run_model_process(
        (str(executable), "long"),
        cwd=tmp_path,
        timeout_seconds=2,
        output_limit=20,
    )

    assert len(result.stdout) == 20
    assert len(result.stderr) == 20
    assert result.stdout.endswith("[truncated]")
    assert result.stderr.endswith("[truncated]")


def test_required_output_must_exist(executable: Path, tmp_path: Path) -> None:
    output = tmp_path / "result.pdb"
    result = run_model_process(
        (str(executable), "write", str(output)),
        cwd=tmp_path,
        timeout_seconds=2,
        required_outputs=(output,),
    )
    assert result.returncode == 0

    with pytest.raises(ModelServiceNotFoundError, match="missing.pdb"):
        run_model_process(
            (str(executable), "echo"),
            cwd=tmp_path,
            timeout_seconds=2,
            required_outputs=("missing.pdb",),
        )


@pytest.mark.parametrize(
    ("argv", "timeout_seconds", "output_limit"),
    [
        ((), 1, 100),
        (("model",), 0, 100),
        (("model",), 1, -1),
    ],
)
def test_invalid_execution_bounds_are_rejected(
    argv: tuple[str, ...],
    timeout_seconds: int,
    output_limit: int,
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError):
        run_model_process(
            argv,
            cwd=tmp_path,
            timeout_seconds=timeout_seconds,
            output_limit=output_limit,
        )

