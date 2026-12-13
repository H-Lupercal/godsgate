from __future__ import annotations

from pathlib import Path
import shutil

from bioagent.agent.hermes_inference import HermesInferenceClient
from bioagent.config import Settings
from bioagent.galaxy_capabilities.planner import SUPPORTED_TOOL_TEMPLATES
from bioagent.galaxy_tools import GalaxyToolRegistry
from bioagent.galaxy_workflows import GalaxyWorkflowRegistry, is_placeholder_workflow_id
from bioagent.integrations.http_client import (
    NCBI_MIN_INTERVAL_SECONDS,
    NCBI_MIN_INTERVAL_SECONDS_WITH_KEY,
    is_placeholder_email,
)
from bioagent.integrations.blast import inspect_blast_database, probe_remote_blast_database, remote_blast_available
from bioagent.integrations.diamond import inspect_diamond_database
from bioagent.integrations.galaxy import GalaxyClient
from bioagent.models import EnvironmentCheck, to_jsonable
from bioagent.workflow import load_workflow


DEFAULT_TRUSTED_EXECUTION_SUBTYPES = {"bulk_rnaseq_count_matrix"}


def validate_environment(settings: Settings, workflow_path: str | Path | None = None, *, deep_blast: bool = False) -> dict[str, object]:
    checks: list[EnvironmentCheck] = []

    checks.append(_check_local_mirror(settings))
    checks.append(_check_ncbi_identity(settings))
    remote_scientific = (
        str(settings.execution_policy.scientific_tool_execution or "").lower()
        == "remote_only"
    )
    if remote_scientific:
        checks.extend(_check_remote_scientific_policy(settings))
    else:
        checks.extend(_check_blast(settings, deep_blast=deep_blast))
        checks.extend(_check_diamond(settings))
        checks.extend(_check_domains(settings))
        checks.extend(_check_alignment(settings))
    checks.append(_check_hermes_inference(settings))
    checks.append(_check_pandoc())
    checks.extend(_check_galaxy(settings))
    checks.extend(_check_galaxy_trusted_execution(settings))
    if workflow_path is not None:
        checks.append(_check_workflow_file(workflow_path))

    summary = {
        "ok": sum(1 for check in checks if check.status == "ok"),
        "warning": sum(1 for check in checks if check.status == "warning"),
        "failed": sum(1 for check in checks if check.status == "failed"),
        "skipped": sum(1 for check in checks if check.status == "skipped"),
    }
    return {"checks": to_jsonable(checks), "summary": summary}


def _check_remote_scientific_policy(settings: Settings) -> list[EnvironmentCheck]:
    server = settings.galaxy_servers.get(settings.default_galaxy_server)
    galaxy_configured = bool(
        server and server.enabled and str(server.api_key or "").strip()
    )
    return [
        EnvironmentCheck(
            name="scientific_tools.remote_only",
            status="ok",
            required=True,
            detail=(
                "Local scientific binaries and databases are excluded by policy; "
                "exact hosted provider and Galaxy contracts are required."
            ),
            metadata={
                "model_execution": settings.execution_policy.model_execution,
                "scientific_tool_execution": settings.execution_policy.scientific_tool_execution,
            },
        ),
        EnvironmentCheck(
            name="blast.remote",
            status="ok" if galaxy_configured else "warning",
            required=True,
            detail=(
                "Galaxy BLAST contracts are configured; use doctor --hosted for authenticated live visibility."
                if galaxy_configured
                else "Galaxy BLAST requires an enabled server and API key."
            ),
            metadata={
                "provider": "galaxy",
                "configured": galaxy_configured,
                "local_cli_allowed": False,
                "live_probe": False,
            },
        ),
        EnvironmentCheck(
            name="domains.hosted",
            status="ok" if galaxy_configured else "warning",
            required=False,
            detail="Pfam domain annotation is routed through the exact Galaxy InterProScan contract.",
            metadata={"provider": "galaxy", "local_cli_allowed": False},
        ),
        EnvironmentCheck(
            name="alignment.hosted",
            status="ok" if galaxy_configured else "warning",
            required=False,
            detail="MAFFT is routed through Galaxy; Clustal Omega is blocked until an exact hosted contract is promoted.",
            metadata={"provider": "galaxy", "local_cli_allowed": False},
        ),
    ]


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


def _check_ncbi_identity(settings: Settings) -> EnvironmentCheck:
    email_configured = not is_placeholder_email(settings.retrieval.email)
    api_key_configured = bool(str(settings.retrieval.ncbi_api_key or "").strip())
    effective_rate = 10 if api_key_configured else 3
    min_interval = NCBI_MIN_INTERVAL_SECONDS_WITH_KEY if api_key_configured else NCBI_MIN_INTERVAL_SECONDS
    metadata = {
        "email_configured": email_configured,
        "api_key_configured": api_key_configured,
        "effective_rate_per_second": effective_rate,
        "limiter_min_interval_seconds": min_interval,
    }
    if email_configured:
        return EnvironmentCheck(
            name="retrieval.ncbi_identity",
            status="ok",
            required=False,
            detail=(
                f"NCBI contact email is configured for polite E-utilities usage; "
                f"effective request budget is {effective_rate} requests/second."
            ),
            metadata=metadata,
        )
    return EnvironmentCheck(
        name="retrieval.ncbi_identity",
        status="warning",
        required=False,
        detail=(
            "No real NCBI contact email is configured in [retrieval].email; "
            "PubMed/NCBI requests may be throttled and degrade to placeholder evidence."
        ),
        metadata=metadata,
    )


def _check_blast(settings: Settings, *, deep_blast: bool = False) -> list[EnvironmentCheck]:
    if not settings.blast.enabled:
        return [EnvironmentCheck(name="blast", status="skipped", required=False, detail="BLAST integration is disabled.")]

    checks = [
        _binary_check("blast.blastn_bin", settings.blast.blastn_bin, required=True),
        _binary_check("blast.blastp_bin", settings.blast.blastp_bin, required=True),
        _binary_check("blast.blastx_bin", settings.blast.blastx_bin, required=True),
        _binary_check("blast.tblastn_bin", settings.blast.tblastn_bin, required=True),
    ]

    blast_root = Path(settings.blast.database_root)
    remote_ready = remote_blast_available(settings.blast)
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
            metadata_payload = _blast_metadata_payload(metadata, db_name, blast_root)
            metadata_payload["remote_fallback_ready"] = remote_ready
            metadata_payload["remote_blast_configured"] = _remote_blast_configured(settings)
            metadata_payload["remote_live_probe_verified"] = None
            status = "ok"
            detail = f"Detected BLAST database files for '{db_name}' under {blast_root}; local BLAST is query-ready."
            if metadata_payload.get("scientific_quality") == "seed":
                if remote_ready:
                    detail = (
                        f"Detected smoke-test seed BLAST files for '{db_name}' under {blast_root} "
                        f"({metadata_payload.get('sequence_count')} sequences; {metadata_payload.get('total_bases_or_residues')} total letters). "
                        "NCBI remote BLAST fallback is available; completed remote hits are still required before sequence-novelty claims are allowed."
                    )
                else:
                    status = "warning"
                    detail = (
                        f"Detected BLAST database files for '{db_name}' under {blast_root}; local BLAST is query-ready but only backed by a smoke-test seed database "
                        f"({metadata_payload.get('sequence_count')} sequences; {metadata_payload.get('total_bases_or_residues')} total letters). "
                        "Homology runs will execute, but biological evidence remains incomplete without completed remote, institutional, or user-provided database evidence."
                    )
            elif metadata_payload.get("is_tiny"):
                if remote_ready:
                    detail = (
                        f"Detected tiny local BLAST files for '{db_name}' under {blast_root} "
                        f"({metadata_payload.get('sequence_count')} sequences; {metadata_payload.get('total_bases_or_residues')} total letters). "
                        "NCBI remote BLAST fallback is available; completed remote hits are still required before sequence-novelty claims are allowed."
                    )
                else:
                    status = "warning"
                    detail = (
                        f"Detected BLAST database files for '{db_name}' under {blast_root}; local BLAST is query-ready but blastdbcmd reports a very small database "
                        f"({metadata_payload.get('sequence_count')} sequences; {metadata_payload.get('total_bases_or_residues')} total letters). "
                        "Expect many false negatives unless this tiny database is intentional."
                    )
            elif metadata_payload.get("publication_ready"):
                detail = (
                    f"Detected publication-grade BLAST database files for '{db_name}' under {blast_root}; "
                    f"blastdbcmd reports {metadata_payload.get('sequence_count')} sequences and "
                    f"{metadata_payload.get('total_bases_or_residues')} total letters."
                )
            checks.append(
                EnvironmentCheck(
                    name=f"blast.database.{db_name}",
                    status=status if present else ("ok" if remote_ready else "warning"),
                    required=False,
                    detail=(
                        detail
                        if present
                        else (
                            f"No local BLAST database files detected for '{db_name}' under {blast_root}; "
                            "NCBI remote BLAST fallback is available for sequence searches."
                            if remote_ready
                            else f"No BLAST database files detected for '{db_name}' under {blast_root}. "
                            f"Run `bioagent datasets blast --database {db_name} --install` to bootstrap when update_blastdb.pl is available."
                        )
                    ),
                    metadata=metadata_payload,
                )
            )
    else:
        checks.append(
            EnvironmentCheck(
                name="blast.database_root",
                status="ok" if remote_ready else "warning",
                required=True,
                detail=(
                    f"BLAST database root {blast_root} does not exist, but NCBI remote BLAST fallback is available."
                    if remote_ready
                    else f"BLAST database root {blast_root} does not exist. "
                    "This is okay only if the configured database names resolve via BLASTDB."
                ),
            )
        )
    checks.append(_check_remote_blast(settings))
    if deep_blast:
        checks.extend(_check_remote_blast_probes(settings))
    return checks


def _check_remote_blast(settings: Settings) -> EnvironmentCheck:
    mode = str(getattr(settings.blast, "remote_mode", "fallback") or "fallback").strip().lower()
    configured = _remote_blast_configured(settings)
    if not configured:
        return EnvironmentCheck(
            name="blast.remote",
            status="skipped",
            required=False,
            detail="NCBI remote BLAST fallback is disabled.",
            metadata={"mode": mode, "configured": False, "provider": "NCBI BLAST", "live_probe": False},
        )
    if remote_blast_available(settings.blast):
        return EnvironmentCheck(
            name="blast.remote",
            status="ok",
            required=False,
            detail=(
                "NCBI remote BLAST fallback is configured and BLAST+ -remote binaries are available. "
                "Live nt/nr reachability is not verified in the default doctor run; use --deep-blast for live probes."
            ),
            metadata={"mode": mode, "configured": True, "provider": "NCBI BLAST", "live_probe": False, "verified": None},
        )
    return EnvironmentCheck(
        name="blast.remote",
        status="warning",
        required=False,
        detail="NCBI remote BLAST fallback is configured, but one or more BLAST+ binaries are unavailable.",
        metadata={"mode": mode, "configured": True, "provider": "NCBI BLAST", "live_probe": False, "verified": None},
    )


def _check_remote_blast_probes(settings: Settings) -> list[EnvironmentCheck]:
    checks: list[EnvironmentCheck] = []
    for program, db_name in (("blastp", settings.blast.nr_database), ("blastn", settings.blast.nt_database)):
        result = probe_remote_blast_database(settings.blast, program, db_name)
        if result.get("verified"):
            status = "ok"
        elif not result.get("configured"):
            status = "skipped"
        else:
            status = "warning"
        checks.append(
            EnvironmentCheck(
                name=f"blast.remote.{db_name}",
                status=status,
                required=False,
                detail=str(result.get("detail") or f"Remote BLAST probe for {db_name} with {program} did not complete."),
                metadata=result,
            )
        )
    return checks


def _remote_blast_configured(settings: Settings) -> bool:
    mode = str(getattr(settings.blast, "remote_mode", "fallback") or "fallback").strip().lower()
    if mode not in {"never", "fallback", "always"}:
        mode = "fallback"
    if not bool(getattr(settings.blast, "remote_fallback", True)) and mode == "fallback":
        mode = "never"
    return bool(settings.blast.enabled and mode != "never")


def _check_diamond(settings: Settings) -> list[EnvironmentCheck]:
    if not settings.diamond.enabled:
        return [EnvironmentCheck(name="diamond", status="skipped", required=False, detail="DIAMOND integration is disabled.")]

    checks = [_binary_check("diamond.diamond_bin", settings.diamond.diamond_bin, required=False)]
    root = Path(settings.diamond.database_root)
    database = settings.diamond.protein_database
    if not root.exists():
        checks.append(
            EnvironmentCheck(
                name="diamond.database_root",
                status="warning",
                required=False,
                detail=f"DIAMOND database root {root} does not exist.",
            )
        )
        checks.append(
            EnvironmentCheck(
                name=f"diamond.database.{database}",
                status="warning",
                required=False,
                detail=f"No DIAMOND database files detected for '{database}' under {root}.",
                metadata={"database": database, "publication_ready": False, "scientific_quality": "unknown"},
            )
        )
        return checks

    checks.append(
        EnvironmentCheck(
            name="diamond.database_root",
            status="ok",
            required=False,
            detail=f"DIAMOND database root exists at {root}.",
        )
    )
    metadata = inspect_diamond_database(str(root), database)
    db_path = root / f"{database}.dmnd"
    if metadata and db_path.is_file():
        publication_ready = bool(metadata.get("publication_ready"))
        checks.append(
            EnvironmentCheck(
                name=f"diamond.database.{database}",
                status="ok",
                required=False,
                detail=(
                    f"Detected DIAMOND database '{database}' under {root}; "
                    f"scope={metadata.get('database_scope')}, publication_ready={publication_ready}."
                ),
                metadata=metadata,
            )
        )
    else:
        checks.append(
            EnvironmentCheck(
                name=f"diamond.database.{database}",
                status="warning",
                required=False,
                detail=f"No DIAMOND database files detected for '{database}' under {root}.",
                metadata={"database": database, "publication_ready": False, "scientific_quality": "unknown"},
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
            required=True,
            detail=str(probe["detail"]),
        )
    return EnvironmentCheck(
        name="hermes_inference",
        status="failed",
        required=True,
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
            discovery = _classify_galaxy_probe(probe, catalog_probe)
            status = _galaxy_check_status(server_settings.enabled, discovery)
            checks.append(
                EnvironmentCheck(
                    name=f"galaxy.{server_name}",
                    status=status,
                    required=False,
                    detail=_galaxy_check_detail(probe, catalog_probe, discovery),
                    metadata={
                        "server_name": server_name,
                        "url": server_settings.url,
                        "domains": list(server_settings.domains),
                        "dynamic_workflow_discovery": bool(server_settings.dynamic_workflow_discovery),
                        "service_reachable": bool(discovery.get("reachable")),
                        "authenticated": bool(discovery.get("auth_ok")),
                        "workflow_catalog_ok": bool(catalog_probe.get("ok")),
                        "workflow_count": int(catalog_probe.get("workflow_count", 0) or 0),
                        "account_workflow_count": int(catalog_probe.get("account_workflow_count", 0) or 0),
                        "published_workflow_count": int(catalog_probe.get("published_workflow_count", 0) or 0),
                        "workflow_mappings": sorted(list(server_settings.workflow_mappings)),
                        "workflow_availability": _workflow_availability_payload(server_settings.workflow_mappings),
                        "workflow_candidate_availability": {},
                        "discovery": discovery,
                    },
                )
            )
        return checks
    probe = GalaxyClient(settings.galaxy, server_name="legacy").readiness_probe()
    catalog_probe = GalaxyClient(settings.galaxy, server_name="legacy").workflow_catalog_probe() if probe.get("ok") else {}
    discovery = _classify_galaxy_probe(probe, catalog_probe)
    checks.append(
        EnvironmentCheck(
            name="galaxy",
            status=_galaxy_check_status(settings.galaxy.enabled, discovery),
            required=False,
            detail=_galaxy_check_detail(probe, catalog_probe, discovery),
            metadata={
                "service_reachable": bool(discovery.get("reachable")),
                "authenticated": bool(discovery.get("auth_ok")),
                "discovery": discovery,
            },
        )
    )
    return checks


def _galaxy_check_status(enabled: bool, discovery: dict[str, object]) -> str:
    if not enabled:
        return "skipped"
    if discovery.get("reachable") and discovery.get("auth_ok") and discovery.get("catalog_ok"):
        return "ok"
    return "warning"


def _galaxy_check_detail(probe: dict[str, object], catalog_probe: dict[str, object], discovery: dict[str, object]) -> str:
    category = str(discovery.get("failure_category") or "")
    if category == "auth":
        return "Galaxy endpoint responded but authentication failed (HTTP 401/403); no Galaxy work is possible until a valid API key is configured."
    if not discovery.get("reachable"):
        return str(probe.get("detail") or discovery.get("failure_detail") or "Galaxy API probe failed.")
    if discovery.get("empty_catalog"):
        return str(catalog_probe.get("detail") or "Workflow catalog contains 0 workflows.")
    if category in {"catalog", "http"}:
        return str(catalog_probe.get("detail") or discovery.get("failure_detail") or "Workflow catalog probe failed.")
    return " ".join(str(item) for item in (probe.get("detail"), catalog_probe.get("detail")) if item).strip()


def _check_galaxy_trusted_execution(settings: Settings) -> list[EnvironmentCheck]:
    """Warn when enabled Galaxy servers lack trusted workflow or tool coverage."""

    if not any(server.enabled for server in settings.galaxy_servers.values()) and not settings.galaxy.enabled:
        return [
            EnvironmentCheck(
                name="galaxy.trusted_execution",
                status="skipped",
                required=False,
                detail="Galaxy integration is disabled.",
            )
        ]

    workflow_registry_path = Path(settings.galaxy_workflow_registry.workflow_registry_path)
    if not workflow_registry_path.is_file():
        return [
            EnvironmentCheck(
                name="galaxy.trusted_execution",
                status="warning",
                required=False,
                detail=(
                    f"Galaxy workflow registry file is missing at {workflow_registry_path}; "
                    "pipeline execution trust cannot be evaluated."
                ),
            )
        ]

    tool_registry_path = Path(settings.galaxy_tool_registry.tool_registry_path)
    if not tool_registry_path.is_file():
        return [
            EnvironmentCheck(
                name="galaxy.trusted_execution",
                status="warning",
                required=False,
                detail=(
                    f"Galaxy tool registry file is missing at {tool_registry_path}; "
                    "pipeline execution trust cannot be evaluated."
                ),
            )
        ]

    try:
        workflow_registry = GalaxyWorkflowRegistry.load(workflow_registry_path)
    except Exception as exc:
        return [
            EnvironmentCheck(
                name="galaxy.trusted_execution",
                status="warning",
                required=False,
                detail=f"Galaxy workflow registry could not be loaded from {workflow_registry_path}: {exc}",
            )
        ]

    try:
        tool_registry = GalaxyToolRegistry.load(tool_registry_path)
    except Exception as exc:
        return [
            EnvironmentCheck(
                name="galaxy.trusted_execution",
                status="warning",
                required=False,
                detail=f"Galaxy tool registry could not be loaded from {tool_registry_path}: {exc}",
            )
        ]

    if settings.galaxy_servers:
        server_items = [
            (server_name, bool(server_settings.enabled), dict(server_settings.workflow_mappings or {}))
            for server_name, server_settings in settings.galaxy_servers.items()
        ]
    else:
        server_items = [("legacy", bool(settings.galaxy.enabled), dict(settings.galaxy.workflow_mappings or {}))]

    checks: list[EnvironmentCheck] = []
    for server_name, enabled, workflow_mappings in server_items:
        registry_subtypes = {
            subtype
            for entry in [*workflow_registry.entries, *tool_registry.entries]
            if getattr(entry, "server_name", server_name) == server_name
            for subtype in list(getattr(entry, "analysis_subtypes", []) or [])
        }
        subtypes = sorted({str(item) for item in workflow_mappings.keys()} | DEFAULT_TRUSTED_EXECUTION_SUBTYPES | registry_subtypes)
        legacy_entries = GalaxyWorkflowRegistry.legacy_entries(server_name, workflow_mappings)
        subtype_tiers: dict[str, str] = {}

        def coverage_for(analysis_subtype: str) -> str:
            trusted_workflow_entries = workflow_registry.entries_for(
                server_name=server_name,
                analysis_subtype=analysis_subtype,
                include_candidates=False,
            )
            legacy = [entry for entry in legacy_entries if entry.supports(analysis_subtype) and entry.trusted]
            trusted_tool_entries = tool_registry.entries_for(
                server_name=server_name,
                analysis_subtype=analysis_subtype,
                include_candidates=False,
            )
            has_workflow = bool(trusted_workflow_entries or legacy)
            has_tool = bool(trusted_tool_entries)
            workflow_entry = next(iter(trusted_workflow_entries or legacy), None)
            if workflow_entry is not None and workflow_entry.trust_tier:
                subtype_tiers[analysis_subtype] = workflow_entry.trust_tier
            if has_workflow and has_tool:
                return "workflow+tool"
            if has_workflow:
                return "workflow"
            if has_tool:
                return "tool"
            return ""

        coverage_sources = {subtype: coverage_for(subtype) for subtype in subtypes}
        covered_subtypes = [subtype for subtype, source in coverage_sources.items() if source]
        uncovered_subtypes = [subtype for subtype, source in coverage_sources.items() if not source]
        if not enabled:
            status = "skipped"
            detail = f"Galaxy server '{server_name}' is disabled; trusted-execution check skipped."
        elif not subtypes:
            status = "warning"
            detail = f"Galaxy server '{server_name}' has no trusted execution subtypes configured."
        elif covered_subtypes and uncovered_subtypes:
            status = "warning"
            detail = (
                f"Galaxy server '{server_name}' has trusted execution coverage for: {', '.join(covered_subtypes)}. "
                f"No trusted workflow or tool for: {', '.join(uncovered_subtypes)}. "
                "Promote a trusted workflow with `python3 -m bioagent.cli galaxy-workflows promote --candidate-id <workflow-id> "
                "--analysis-subtype <subtype>` or a trusted tool with `python3 -m bioagent.cli galaxy-tools promote "
                "--source-id <source-id> --analysis-subtype <subtype>`."
            )
        elif covered_subtypes:
            status = "ok"
            detail = f"Galaxy server '{server_name}' has trusted execution coverage for: {', '.join(covered_subtypes)}."
        else:
            status = "warning"
            detail = (
                f"No trusted Galaxy workflow or tool is configured for server '{server_name}'; "
                f"pipeline execution for [{', '.join(subtypes)}] will block. Promote one with: "
                "python3 -m bioagent.cli galaxy-workflows promote --candidate-id <workflow-id> "
                "--analysis-subtype <subtype> or python3 -m bioagent.cli galaxy-tools promote "
                "--source-id <source-id> --analysis-subtype <subtype>."
            )
        checks.append(
            EnvironmentCheck(
                name=f"galaxy.{server_name}.trusted_execution",
                status=status,
                required=False,
                detail=detail,
                metadata={
                    "server_name": server_name,
                    "workflow_registry_path": str(settings.galaxy_workflow_registry.workflow_registry_path),
                    "tool_registry_path": str(settings.galaxy_tool_registry.tool_registry_path),
                    "covered_subtypes": covered_subtypes,
                    "uncovered_subtypes": uncovered_subtypes,
                    "supported_tool_subtypes": sorted(SUPPORTED_TOOL_TEMPLATES.keys()),
                    "coverage_sources": coverage_sources,
                    "subtype_tiers": subtype_tiers,
                    "mapped_subtype_count": len(subtypes),
                },
            )
        )
    return checks


def _classify_galaxy_probe(readiness_probe: dict, catalog_probe: dict) -> dict[str, object]:
    rp = dict(readiness_probe or {})
    cp = dict(catalog_probe or {})
    reachable = bool(rp.get("ok"))
    readiness_detail = str(rp.get("detail") or "")
    catalog_detail = str(cp.get("detail") or "")
    combined_detail = " ".join(item for item in (readiness_detail, catalog_detail) if item).strip()
    lowered = combined_detail.lower()
    network_signatures = (
        "name or service not known",
        "temporary failure in name resolution",
        "connection refused",
        "failed to establish",
        "timed out",
        "max retries",
        "[errno",
        "no route to host",
        "connection reset",
    )
    auth_signatures = (
        "401",
        "403",
        "unauthorized",
        "forbidden",
        "invalid api key",
        "api key is not configured",
        "api key",
    )
    catalog_ok = bool(cp.get("ok"))
    workflow_count = int(cp.get("workflow_count", 0) or 0)
    empty_catalog = bool(reachable and catalog_ok and workflow_count == 0)
    auth_ok = not any(sig in lowered for sig in auth_signatures)
    dns_error = any(sig in lowered for sig in network_signatures)
    if reachable:
        if "disabled" in lowered:
            failure_category = "disabled"
        elif dns_error:
            failure_category = "network_dns"
        elif not auth_ok:
            failure_category = "auth"
        elif not catalog_ok:
            failure_category = "http" if ("http" in lowered or "status" in lowered) else "catalog"
        elif empty_catalog:
            failure_category = "empty_catalog"
        else:
            failure_category = "ok"
    else:
        if "disabled" in lowered:
            failure_category = "disabled"
        elif dns_error:
            failure_category = "network_dns"
        elif not auth_ok:
            failure_category = "auth"
        elif "http" in lowered or "status" in lowered:
            failure_category = "http"
        else:
            failure_category = "unknown"
    return {
        "reachable": reachable,
        "auth_ok": auth_ok,
        "dns_or_network_error": dns_error,
        "catalog_ok": catalog_ok,
        "workflow_count": workflow_count,
        "empty_catalog": empty_catalog,
        "failure_category": failure_category,
        "failure_detail": combined_detail,
        "readiness_detail": readiness_detail,
        "catalog_detail": catalog_detail,
    }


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


def _blast_metadata_payload(metadata: dict[str, object] | None, db_name: str, root: Path) -> dict[str, object]:
    payload = dict(metadata or {})
    payload.setdefault("database", db_name)
    payload.setdefault("query_ready", bool(metadata))
    payload.setdefault("scientific_quality", "unknown")
    payload.setdefault("sequence_count", None)
    payload.setdefault("total_bases_or_residues", payload.get("residue_count"))
    payload.setdefault("looks_like_smoke_test", False)
    payload.setdefault("is_tiny", False)
    payload["publication_ready"] = _blast_publication_ready(payload)
    payload["publication_ready_mirror"] = bool(payload["publication_ready"])
    payload["seed_or_tiny"] = bool(payload.get("looks_like_smoke_test") or payload.get("is_tiny"))
    payload["local_database_kind"] = _blast_database_kind(payload)
    payload["install_command"] = f"bioagent datasets blast --database {db_name} --install --force"
    payload["configured_path"] = str(root / db_name)
    return payload


def _blast_database_kind(metadata: dict[str, object]) -> str:
    if metadata.get("publication_ready"):
        return "publication_ready_mirror"
    if metadata.get("looks_like_smoke_test"):
        return "seed_smoke_test"
    if metadata.get("is_tiny"):
        return "tiny_local_database"
    if metadata.get("query_ready"):
        return "local_database_unknown_quality"
    return "missing"


def _blast_publication_ready(metadata: dict[str, object]) -> bool:
    return bool(
        metadata.get("query_ready")
        and str(metadata.get("scientific_quality", "")).lower() == "full"
        and not metadata.get("looks_like_smoke_test")
        and not metadata.get("is_tiny")
    )


def _workflow_availability_payload(workflow_mappings: dict[str, dict[str, object]]) -> dict[str, dict[str, object]]:
    availability: dict[str, dict[str, object]] = {}
    for analysis_type, raw_mapping in sorted((workflow_mappings or {}).items()):
        mapping = dict(raw_mapping or {})
        workflow_id = str(mapping.get("workflow_id") or "").strip()
        preferred_names = [str(item) for item in list(mapping.get("preferred_workflow_names", []) or []) if str(item).strip()]
        if workflow_id and not is_placeholder_workflow_id(workflow_id, [str(analysis_type)]):
            selection_mode = "configured_workflow_id"
        elif preferred_names:
            selection_mode = "dynamic_preferred_name"
        else:
            selection_mode = "unconfigured"
        availability[str(analysis_type)] = {
            "configured": selection_mode != "unconfigured",
            "workflow_id": workflow_id,
            "selection_mode": selection_mode,
            "description": str(mapping.get("description") or ""),
            "input_roles": dict(mapping.get("input_roles", {}) or {}),
            "output_roles": dict(mapping.get("output_roles", {}) or {}),
        }
    return availability


def _pfam_press_files(pfam_hmm_path: Path) -> list[Path]:
    suffixes = [".h3f", ".h3i", ".h3m", ".h3p"]
    return [pfam_hmm_path.with_suffix(pfam_hmm_path.suffix + suffix) for suffix in suffixes]
