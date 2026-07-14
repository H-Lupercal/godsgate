from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import shlex
from typing import Callable


@dataclass(frozen=True)
class BioLibOperation:
    app_id: str
    output_names: tuple[str, ...]

    def args(self, input_fasta: Path) -> str:
        fasta = shlex.quote(str(input_fasta))
        if self.app_id == "DTU/DeepTMHMM":
            return f"--fasta {fasta}"
        if self.app_id == "DTU/SignalP-6":
            return (
                f"--fastafile {fasta} --output_dir output --format all "
                "--organism eukarya --mode slow"
            )
        raise ValueError("Unsupported fixed BioLib application contract.")


OPERATIONS = {
    "deeptmhmm": BioLibOperation(
        app_id="DTU/DeepTMHMM",
        output_names=("predicted_topologies.3line",),
    ),
    "signalp": BioLibOperation(
        app_id="DTU/SignalP-6",
        output_names=("prediction_results.txt",),
    ),
}


def execute_operation(
    operation: str,
    input_fasta: str | Path,
    output_json: str | Path,
    *,
    loader: Callable[[str], object] | None = None,
) -> None:
    spec = OPERATIONS.get(str(operation or "").strip().lower())
    if spec is None:
        raise ValueError("Unsupported BioLib operation. Allowed: deeptmhmm, signalp.")
    fasta = Path(input_fasta).resolve()
    destination = Path(output_json).resolve()
    if not fasta.is_file():
        raise ValueError("Input FASTA does not exist.")
    if loader is None:
        import biolib  # type: ignore

        loader = biolib.load

    app = loader(spec.app_id)
    job = app.cli(args=spec.args(fasta))
    wait = getattr(job, "wait", None)
    if callable(wait):
        wait()
    exit_code = _call(job, "get_exit_code")
    if exit_code not in (None, 0, "0"):
        stderr = str(_call(job, "get_stderr") or "").strip()
        raise RuntimeError(
            f"BioLib job exited with code {exit_code}"
            + (f": {stderr}" if stderr else ".")
        )

    result_dir = destination.parent / f"{operation}-files"
    result_dir.mkdir(parents=True, exist_ok=True)
    save_files = getattr(job, "save_files", None)
    if not callable(save_files):
        raise RuntimeError("BioLib job result does not support save_files().")
    save_files(str(result_dir))
    result_path = _find_controlled_output(result_dir, spec.output_names)
    if result_path is None:
        raise RuntimeError(
            f"BioLib {operation} job did not produce a recognized output file."
        )
    output_text = result_path.read_text(encoding="utf-8", errors="replace")
    if not output_text.strip():
        raise RuntimeError(f"BioLib {operation} output file was empty.")

    payload = {
        "operation": operation,
        "app_id": spec.app_id,
        "app_version": str(getattr(app, "version", "") or ""),
        "exit_code": int(exit_code or 0),
        "output_file": result_path.name,
        "output_text": output_text,
    }
    destination.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")


def _call(value: object, name: str) -> object | None:
    method = getattr(value, name, None)
    return method() if callable(method) else None


def _find_controlled_output(root: Path, names: tuple[str, ...]) -> Path | None:
    for name in names:
        candidates = sorted(path for path in root.rglob(name) if path.is_file())
        if candidates:
            return candidates[0]
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a fixed BioLib protein feature operation.")
    parser.add_argument("--operation", required=True, choices=sorted(OPERATIONS))
    parser.add_argument("--input-fasta", required=True)
    parser.add_argument("--output-json", required=True)
    args = parser.parse_args(argv)
    execute_operation(args.operation, args.input_fasta, args.output_json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
