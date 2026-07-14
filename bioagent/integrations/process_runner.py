from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
import subprocess
import time

from bioagent.integrations.model_service import (
    ModelBlocker,
    ModelServiceNotFoundError,
    ModelServiceRequestError,
    redact_text,
)


@dataclass(frozen=True)
class ProcessResult:
    argv: tuple[str, ...]
    returncode: int
    stdout: str
    stderr: str
    elapsed_seconds: float


def run_model_process(
    argv: Sequence[str],
    *,
    cwd: str | Path,
    timeout_seconds: float,
    env: Mapping[str, str] | None = None,
    secrets: Sequence[str] = (),
    required_outputs: Sequence[str | Path] = (),
    output_limit: int = 100_000,
) -> ProcessResult:
    command = tuple(str(item) for item in argv)
    if not command:
        raise ValueError("argv cannot be empty")
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive")
    if output_limit < 0:
        raise ValueError("output_limit cannot be negative")

    working_directory = Path(cwd)
    started = time.monotonic()
    try:
        completed = subprocess.run(
            list(command),
            shell=False,
            start_new_session=True,
            check=False,
            capture_output=True,
            text=True,
            cwd=str(working_directory),
            env=dict(env) if env is not None else None,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired as exc:
        stdout = _sanitize_output(exc.stdout, secrets=secrets, limit=output_limit)
        stderr = _sanitize_output(exc.stderr, secrets=secrets, limit=output_limit)
        diagnostic = _diagnostic(stdout, stderr)
        raise ModelServiceRequestError(
            f"Local model process timed out after {timeout_seconds} seconds{diagnostic}",
            blocker=ModelBlocker.OUTPUT_MISSING.value,
        ) from exc
    except OSError as exc:
        message = redact_text(str(exc), secrets)
        raise ModelServiceRequestError(
            f"Local model process could not start: {message}",
            blocker=ModelBlocker.BINARY_MISSING.value,
        ) from exc

    elapsed = max(0.0, time.monotonic() - started)
    stdout = _sanitize_output(completed.stdout, secrets=secrets, limit=output_limit)
    stderr = _sanitize_output(completed.stderr, secrets=secrets, limit=output_limit)
    if completed.returncode != 0:
        diagnostic = _diagnostic(stdout, stderr)
        raise ModelServiceRequestError(
            f"Local model process exited with code {completed.returncode}{diagnostic}",
            blocker=ModelBlocker.OUTPUT_MISSING.value,
        )

    missing = [
        path
        for raw_path in required_outputs
        if not (path := _resolve_output_path(raw_path, working_directory)).is_file()
    ]
    if missing:
        names = ", ".join(str(path) for path in missing)
        raise ModelServiceNotFoundError(f"Local model process did not create required output: {names}")

    return ProcessResult(
        argv=tuple(redact_text(item, secrets) for item in command),
        returncode=int(completed.returncode),
        stdout=stdout,
        stderr=stderr,
        elapsed_seconds=elapsed,
    )


def _resolve_output_path(path: str | Path, cwd: Path) -> Path:
    candidate = Path(path)
    return candidate if candidate.is_absolute() else cwd / candidate


def _sanitize_output(
    value: str | bytes | None,
    *,
    secrets: Sequence[str],
    limit: int,
) -> str:
    if isinstance(value, bytes):
        text = value.decode("utf-8", errors="replace")
    else:
        text = str(value or "")
    return _truncate(redact_text(text, secrets), limit)


def _truncate(value: str, limit: int) -> str:
    if len(value) <= limit:
        return value
    marker = "[truncated]"
    if limit <= len(marker):
        return marker[:limit]
    return value[: limit - len(marker)] + marker


def _diagnostic(stdout: str, stderr: str) -> str:
    details = []
    if stdout.strip():
        details.append(f"stdout={stdout.strip()}")
    if stderr.strip():
        details.append(f"stderr={stderr.strip()}")
    return f": {'; '.join(details)}" if details else ""
