from __future__ import annotations

from pathlib import Path
import json
import zipfile


def package_repo_export(
    output_dir: str | Path,
    *,
    include_repo_export: bool,
    generated_code_paths: list[str] | None = None,
    commands_used: list[str] | None = None,
    launch_context: dict[str, object] | None = None,
) -> dict[str, object]:
    root = Path(output_dir)
    provenance_dir = root / "provenance"
    environment_dir = root / "environment"
    provenance_dir.mkdir(parents=True, exist_ok=True)
    environment_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "include_repo_export": include_repo_export,
        "generated_code_paths": generated_code_paths or [],
        "commands_used": commands_used or [],
        "launch_context": launch_context or {},
        "submission_ready": False,
    }
    readiness_path = root / "quality_checks" / "submission_readiness.json"
    if readiness_path.exists():
        try:
            manifest["submission_ready"] = bool(json.loads(readiness_path.read_text(encoding="utf-8")).get("submission_ready"))
        except Exception:
            manifest["submission_ready"] = False
    manifest_path = provenance_dir / "run_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    tool_log_path = provenance_dir / "tool_log.jsonl"
    events_path = root / "events.jsonl"
    if events_path.exists():
        tool_log_path.write_text(events_path.read_text(encoding="utf-8"), encoding="utf-8")
    env_path = environment_dir / "requirements.txt"
    env_path.write_text("python>=3.11\npandoc\nblast+\nhmmer\n", encoding="utf-8")
    if not include_repo_export:
        bundle_path = _write_submission_bundle(root)
        return {"run_manifest": str(manifest_path), "repo_export": None, "submission_bundle": str(bundle_path)}

    repo_dir = root / "repo_export"
    repo_dir.mkdir(parents=True, exist_ok=True)
    (repo_dir / "README.md").write_text(
        "# Repo Export\n\n"
        "This export contains reproducibility artifacts for the Godsgate paper-generation run, including provenance and environment manifests.\n",
        encoding="utf-8",
    )
    for directory_name in ("outputs", "data", "configs", "tests", "manuscript", "supplement", "figures", "tables", "provenance", "environment"):
        (repo_dir / directory_name).mkdir(exist_ok=True)
    (repo_dir / "pyproject.toml").write_text(
        "[project]\nname = \"godsgate-paper-export\"\nversion = \"0.1.0\"\nrequires-python = \">=3.11\"\n",
        encoding="utf-8",
    )
    bundle_path = _write_submission_bundle(root)
    return {"run_manifest": str(manifest_path), "repo_export": str(repo_dir), "submission_bundle": str(bundle_path)}


def _write_submission_bundle(root: Path) -> Path:
    bundle_path = root / "submission_bundle.zip"
    with zipfile.ZipFile(bundle_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in root.rglob("*"):
            if path == bundle_path or path.is_dir():
                continue
            archive.write(path, arcname=path.relative_to(root))
    return bundle_path
