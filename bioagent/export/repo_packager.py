from __future__ import annotations

from pathlib import Path
import json
import shutil


def package_repo_export(
    output_dir: str | Path,
    *,
    include_repo_export: bool,
    generated_code_paths: list[str] | None = None,
    commands_used: list[str] | None = None,
) -> dict[str, object]:
    root = Path(output_dir)
    manifest = {
        "include_repo_export": include_repo_export,
        "generated_code_paths": generated_code_paths or [],
        "commands_used": commands_used or [],
    }
    manifest_path = root / "run_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    if not include_repo_export:
        return {"run_manifest": str(manifest_path), "repo_export": None}

    repo_dir = root / "repo_export"
    repo_dir.mkdir(parents=True, exist_ok=True)
    (repo_dir / "README.md").write_text(
        "# Repo Export\n\n"
        "This export contains reproducibility artifacts for the Godsgate paper-generation run.\n",
        encoding="utf-8",
    )
    (repo_dir / "outputs").mkdir(exist_ok=True)
    (repo_dir / "data").mkdir(exist_ok=True)
    (repo_dir / "configs").mkdir(exist_ok=True)
    (repo_dir / "tests").mkdir(exist_ok=True)
    (repo_dir / "pyproject.toml").write_text(
        "[project]\nname = \"godsgate-paper-export\"\nversion = \"0.1.0\"\nrequires-python = \">=3.11\"\n",
        encoding="utf-8",
    )
    return {"run_manifest": str(manifest_path), "repo_export": str(repo_dir)}
