from __future__ import annotations

from pathlib import Path
import shutil

from bioagent.agent.hermes_inference import HermesInferenceClient
from bioagent.config import Settings
from bioagent.integrations.blast import inspect_blast_database
from bioagent.integrations.galaxy import GalaxyClient
from bioagent.models import EnvironmentCheck, to_jsonable
from bioagent.workflow import load_workflow


def validate_environment(settings: Settings, workflow_path: str | Path | None = None) -> dict[str, object]:
    checks: list[EnvironmentCheck] = []

    checks.append(_check_local_mirror(settings))
    checks.extend(_check_blast(settings))
    checks.extend(_check_domains(settings))
    checks.extend(_check_alignment(settings))
    checks.append(_check_hermes_inference(settings))
    checks.append(_check_pandoc())
    checks.extend(_check_galaxy(settings))
    if workflow_path is not None:
        checks.append(_check_workflow_file(workflow_path))

    summary = {
        "ok": sum(1 for check in checks if check.status == "ok"),
        "warning": sum(1 for check in checks if check.status == "warning"),
        "failed": sum(1 for check in checks if check.status == "failed"),
        "skipped": sum(1 for check in checks if check.status == "skipped"),
    }
    return {"checks": to_jsonable(checks), "summary": summary}


def validate_workflow(path: str | Path) -> dict[str, object]:
    workflow_path = Path(path)
    try:
        workflow = load_workflow(workflow_path)
    except Exception as exc:
        return {
            "ok": False,
            "path": str(workflow_path),
            "error": str(exc),
        }
    return {
        "ok": True,
        "path": str(workflow_path),
        "runtime": workflow.runtime,
        "steps": workflow.effective_steps(),
        "retrieval": to_jsonable(workflow.retrieval),
        "homology": to_jsonable(workflow.homology),
        "follow_up": to_jsonable(workflow.follow_up),
        "convergence": to_jsonable(workflow.convergence),
        "branching_rules": to_jsonable(workflow.branching_rules),
    }


def _check_local_mirror(settings: Settings) -> EnvironmentCheck:
    local_root = Path(settings.retrieval.local_mirror_root)
    if local_root.exists():
        return EnvironmentCheck(
            name="retrieval.local_mirror_root",
            status="ok",
            required=False,
            detail=f"Local mirror root exists at {local_root}.",
        )
    return EnvironmentCheck(
        name="retrieval.local_mirror_root",
        status="warning",
        required=False,
        detail=f"Local mirror root {local_root} does not exist yet; remote wrappers will be used when enabled.",
    )


def _check_blast(settings: Settings) -> list[EnvironmentCheck]:
    if not settings.blast.enabled:
        return [EnvironmentCheck(name="blast", status="skipped", required=False, detail="BLAST integration is disabled.")]

    checks = [
        _binary_check("blast.blastn_bin", settings.blast.blastn_bin, required=True),
        _binary_check("blast.blastp_bin", settings.blast.blastp_bin, required=True),
        _binary_check("blast.blastx_bin", settings.blast.blastx_bin, required=True),
        _binary_check("blast.tblastn_bin", settings.blast.tblastn_bin, required=True),
    ]

    blast_root = Path(settings.blast.database_root)
    if blast_root.exists():
        checks.append(
            EnvironmentCheck(
                name="blast.database_root",
                status="ok",
                required=True,
                detail=f"BLAST database root exists at {blast_root}.",
            )
        )
        for db_name in (settings.blast.nt_database, settings.blast.nr_database):
            present = _blast_db_present(blast_root, db_name)
            metadata = inspect_blast_database(str(blast_root), db_name) if present else None
            status = "ok"
            detail = f"Detected BLAST database files for '{db_name}' under {blast_root}; local BLAST is query-ready."
            if metadata and metadata.get("scientific_quality") == "seed":
                status = "warning"
                detail = (
                    f"Detected BLAST database files for '{db_name}' under {blast_root}; local BLAST is query-ready but only backed by a smoke-test seed database "
                    f"({metadata.get('sequence_count')} sequences; {metadata.get('total_bases_or_residues')} total letters). "
                    "Homology runs will execute, but biological evidence will remain incomplete until a real database is installed."
                )
            elif metadata and metadata.get("is_tiny"):
                status = "warning"
                detail = (
                    f"Detected BLAST database files for '{db_name}' under {blast_root}; local BLAST is query-ready but blastdbcmd reports a very small database "
                    f"({metadata.get('sequence_count')} sequences; {metadata.get('total_bases_or_residues')} total letters). "
                    "Expect many false negatives unless this tiny database is intentional."
                )
            checks.append(
                EnvironmentCheck(
                    name=f"blast.database.{db_name}",
                    status=status if present else "warning",
                    required=False,
                    detail=(
                        detail
                        if present
                        else f"No BLAST database files detected for '{db_name}' under {blast_root}. "
                        f"Run `bioagent datasets blast --database {db_name} --install` to bootstrap when update_blastdb.pl is available."
                    ),
                    metadata=dict(metadata or {}),
                )
            )
    else:
        checks.append(
            EnvironmentCheck(
                name="blast.database_root",
                status="warning",
                required=True,
                detail=(
                    f"BLAST database root {blast_root} does not exist. "
                    "This is okay only if the configured database names resolve via BLASTDB."
                ),
            )
        )
    return checks


def _check_domains(settings: Settings) -> list[EnvironmentCheck]:
    if not settings.domains.enabled:
        return [EnvironmentCheck(name="domains", status="skipped", required=False, detail="Domain annotation is disabled.")]

    checks = [_binary_check("domains.hmmscan_bin", settings.domains.hmmscan_bin, required=False)]
    pfam_path = Path(settings.domains.pfam_database)
    checks.append(
        EnvironmentCheck(
            name="domains.pfam_database",
            status="ok" if pfam_path.exists() else "warning",
            required=False,
            detail=(
                f"Pfam database found at {pfam_path}."
                if pfam_path.exists()
                else f"Pfam database {pfam_path} is missing; keyword heuristics will be used instead."
            ),
        )
    )
    if pfam_path.exists():
        pressed = all(path.exists() for path in _pfam_press_files(pfam_path))
        checks.append(
            EnvironmentCheck(
                name="domains.pfam_database_index",
                status="ok" if pressed else "warning",
                required=False,
                detail=(
                    f"Pfam hmmpress indices are present for {pfam_path}."
                    if pressed
                    else f"Pfam hmmpress indices are missing for {pfam_path}. "
                    "Run `bioagent datasets pfam --install` (with HMMER installed) to generate indices."
                ),
            )
        )
    return checks


def _check_alignment(settings: Settings) -> list[EnvironmentCheck]:
    if not settings.alignment.enabled:
        return [EnvironmentCheck(name="alignment", status="skipped", required=False, detail="Alignment follow-up is disabled.")]

    return [
        _binary_check("alignment.mafft_bin", settings.alignment.mafft_bin, required=False),
        _binary_check("alignment.clustalo_bin", settings.alignment.clustalo_bin, required=False),
    ]


def _check_hermes_inference(settings: Settings) -> EnvironmentCheck:
    probe = HermesInferenceClient(settings.hermes).readiness_probe()
    if probe["ok"]:
        return EnvironmentCheck(
            name="hermes_inference",
            status="ok",
            required=False,
            detail=str(probe["detail"]),
        )
    return EnvironmentCheck(
        name="hermes_inference",
        status="warning",
        required=False,
        detail=str(probe["detail"]),
    )


def _check_pandoc() -> EnvironmentCheck:
    resolved = shutil.which("pandoc")
    if resolved:
        return EnvironmentCheck(
            name="pandoc",
            status="ok",
            required=False,
            detail=f"Resolved pandoc to {resolved}; DOCX/PDF export is available when requested.",
        )
    return EnvironmentCheck(
        name="pandoc",
        status="warning",
        required=False,
        detail="pandoc is not available in PATH; Markdown/HTML will still work, but DOCX/PDF export will not.",
    )


def _check_galaxy(settings: Settings) -> list[EnvironmentCheck]:
    checks: list[EnvironmentCheck] = []
    if settings.galaxy_servers:
        for server_name, server_settings in settings.galaxy_servers.items():
            client = GalaxyClient(server_settings, server_name=server_name)
            probe = client.readiness_probe()
            catalog_probe = client.workflow_catalog_probe()
            checks.append(
                EnvironmentCheck(
                    name=f"galaxy.{server_name}",
                    status="ok" if probe["ok"] else ("skipped" if not server_settings.enabled else "warning"),
                    required=False,
                    detail=str(probe["detail"]) + (f" {catalog_probe['detail']}" if probe["ok"] else ""),
                    metadata={
                        "server_name": server_name,
                        "url": server_settings.url,
                        "domains": list(server_settings.domains),
                        "dynamic_workflow_discovery": bool(server_settings.dynamic_workflow_discovery),
                        "workflow_catalog_ok": bool(catalog_probe.get("ok")),
                        "workflow_count": int(catalog_probe.get("workflow_count", 0) or 0),
                    },
                )
            )
        return checks
    probe = GalaxyClient(settings.galaxy, server_name="legacy").readiness_probe()
    checks.append(
        EnvironmentCheck(
            name="galaxy",
            status="ok" if probe["ok"] else ("skipped" if not settings.galaxy.enabled else "warning"),
            required=False,
            detail=str(probe["detail"]),
        )
    )
    return checks


def _check_workflow_file(path: str | Path) -> EnvironmentCheck:
    workflow_path = Path(path)
    if not workflow_path.exists():
        return EnvironmentCheck(
            name="workflow",
            status="failed",
            required=True,
            detail=f"Workflow file {workflow_path} does not exist.",
        )
    try:
        workflow = load_workflow(workflow_path)
    except Exception as exc:
        return EnvironmentCheck(
            name="workflow",
            status="failed",
            required=True,
            detail=f"Workflow file {workflow_path} could not be loaded: {exc}",
        )
    return EnvironmentCheck(
        name="workflow",
        status="ok",
        required=True,
        detail=f"Loaded workflow '{workflow.name}' for runtime '{workflow.runtime}'.",
    )


def _binary_check(name: str, binary: str, required: bool) -> EnvironmentCheck:
    resolved = shutil.which(binary)
    if resolved:
        return EnvironmentCheck(name=name, status="ok", required=required, detail=f"Resolved to {resolved}.")
    return EnvironmentCheck(
        name=name,
        status="failed" if required else "warning",
        required=required,
        detail=f"Binary '{binary}' is not available in PATH.",
    )


def _blast_db_present(root: Path, db_name: str) -> bool:
    suffixes = [".nhr", ".nin", ".nsq", ".phr", ".pin", ".psq", ".nal", ".pal"]
    base = root / db_name
    return any(base.with_suffix(suffix).exists() for suffix in suffixes)


def _pfam_press_files(pfam_hmm_path: Path) -> list[Path]:
    suffixes = [".h3f", ".h3i", ".h3m", ".h3p"]
    return [pfam_hmm_path.with_suffix(pfam_hmm_path.suffix + suffix) for suffix in suffixes]
