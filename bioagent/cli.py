from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from bioagent.app.main import main as serve_main
from bioagent.config import Settings
from bioagent.environment import EnvironmentFileError, load_environment_file
from bioagent.provider_setup import DEFAULT_CREDENTIAL_FILE
from bioagent.controller import AutonomousBioPipeline
from bioagent.debug_loop_report import load_loop_artifact, render_loop_report, summarize_loop_results
from bioagent.export.repo_packager import package_repo_export
from bioagent.export.run_index import build_run_index, write_run_index
from bioagent.galaxy_capabilities.matrix import build_capability_matrix
from bioagent.models import to_jsonable
from bioagent.onboarding import doctor_report, initialize_workspace, quickstart_guide, run_onboarding
from bioagent.pipeline.input_parser import needs_organism_disambiguation
from bioagent.pipeline.retrieval import InvalidIdentifierError, OrganismHintRequiredError
from bioagent.provenance import build_cli_launch_context
from bioagent.research.run_preview import build_run_preview
from bioagent.research.post_run_verification import (
    build_post_run_verification_plan,
    collect_inputs_from_run_dir,
    write_post_run_verification_outputs,
)
from bioagent.tools.registry import build_tool_registry, configure_default_pipeline
from bioagent.datasets.blast import blast_dataset_status, bootstrap_blast_database, build_curated_blast_database, list_blast_databases
from bioagent.datasets.diamond import build_diamond_database, diamond_dataset_status, list_diamond_databases
from bioagent.datasets.pfam import bootstrap_pfam, pfam_status


KNOWN_COMMANDS = {
    "run",
    "research-paper",
    "paper-from-run",
    "package-run",
    "inspect-run",
    "validate-run",
    "verify-run",
    "audit",
    "serve",
    "serve-hermes",
    "setup-modal",
    "onboard",
    "init",
    "doctor",
    "quickstart",
    "capability-matrix",
    "summarize-debug-loop",
    "show-agent-manifest",
    "show-tools",
    "datasets",
    "galaxy-workflows",
    "galaxy-tools",
    "galaxy-sources",
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run and manage the hosted-API bioinformatics orchestration pipeline.")
    subparsers = parser.add_subparsers(dest="command")

    run_parser = subparsers.add_parser("run", help="Run a hosted bioinformatics analysis.")
    run_parser.add_argument("query", help="Gene symbol, accession, FASTA, or raw sequence.")
    run_parser.add_argument("--organism", default=None, help="Organism hint to apply to a bare gene symbol, equivalent to '[organism]'.")
    _add_runtime_arguments(run_parser)
    run_parser.add_argument("--json", action="store_true", help="Print the final result as JSON.")
    run_parser.add_argument("--yes", action="store_true", help="Skip the pre-run confirmation prompt.")
    run_parser.add_argument("--non-interactive", action="store_true", help="Skip all prompts and proceed with inferred defaults.")
    run_parser.add_argument("--resume", default=None, help="Resume execution from an existing state.json path.")
    run_parser.add_argument(
        "--resume-allow-input-mismatch",
        action="store_true",
        help="Allow resuming from a state.json whose input_value differs from the provided query.",
    )
    run_parser.add_argument(
        "--report-format",
        default="md,json",
        help="Comma-separated report formats to write (md,json,html,ipynb). Default: md,json",
    )

    paper_parser = subparsers.add_parser("research-paper", help="Run the Hermes research-paper workflow.")
    paper_parser.add_argument("topic", help="Research topic, direction, or hypothesis.")
    paper_parser.add_argument("--organism", default=None, help="Organism hint to apply to a bare gene symbol, equivalent to '[organism]'.")
    _add_runtime_arguments(paper_parser)
    _add_paper_arguments(paper_parser)
    paper_parser.add_argument("--json", action="store_true", help="Print the final paper result as JSON.")
    paper_parser.add_argument("--yes", action="store_true", help="Skip the pre-run confirmation prompt.")
    paper_parser.add_argument("--non-interactive", action="store_true", help="Skip all prompts and proceed with inferred defaults.")

    from_run_parser = subparsers.add_parser("paper-from-run", help="Rehydrate/export paper artifacts from an existing run directory.")
    from_run_parser.add_argument("run_path", help="Path to an existing run directory or state.json.")
    _add_paper_arguments(from_run_parser)
    from_run_parser.add_argument("--json", action="store_true", help="Print the result as JSON.")

    package_parser = subparsers.add_parser("package-run", help="Package an existing run directory for export.")
    package_parser.add_argument("run_dir", help="Path to an existing run directory.")
    package_parser.add_argument("--include-repo-export", action="store_true", help="Include the repo_export/ scaffold.")
    package_parser.add_argument("--json", action="store_true", help="Print the result as JSON.")

    inspect_parser = subparsers.add_parser("inspect-run", help="Inspect key evidence and manuscript artifacts from a run.")
    inspect_parser.add_argument("run_path", help="Path to an existing run directory or state.json.")
    inspect_parser.add_argument("--json", action="store_true", help="Print the result as JSON.")

    validate_parser = subparsers.add_parser("validate-run", help="Show validation artifacts from an existing run.")
    validate_parser.add_argument("run_path", help="Path to an existing run directory or state.json.")
    validate_parser.add_argument("--json", action="store_true", help="Print the result as JSON.")

    verify_parser = subparsers.add_parser("verify-run", help="Generate a post-run verification plan for an existing run directory.")
    verify_parser.add_argument("run_path", help="Path to an existing run directory or state.json.")
    verify_parser.add_argument("--json", action="store_true", help="Print the plan as JSON.")

    audit_parser = subparsers.add_parser("audit", help="Audit run directories and summarize blockers.")
    audit_parser.add_argument("--root", action="append", dest="roots", default=[], help="Result root or run directory to audit. Can be repeated.")
    audit_parser.add_argument("--output-md", default="docs/run-audit.md", help="Markdown audit report path.")
    audit_parser.add_argument("--output-json", default="docs/run-audit.json", help="JSON audit report path.")
    audit_parser.add_argument("--max-examples", type=int, default=8, help="Maximum issue examples to retain per bucket.")

    serve_parser = subparsers.add_parser("serve", help="Start the Godsgate research-paper API and frontend.")
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--port", type=int, default=8080)
    serve_parser.add_argument("--config", default="configs/system.toml")
    serve_parser.add_argument("--workflow", default="configs/hermes_research_paper_workflow.yaml")
    _add_environment_arguments(serve_parser)

    serve_hermes_parser = subparsers.add_parser("serve-hermes", help="Start the Godsgate Hermes inference bridge.")
    serve_hermes_parser.add_argument("--host", default=None, help="Override host from [hermes].base_url.")
    serve_hermes_parser.add_argument("--port", type=int, default=None, help="Override port from [hermes].base_url.")
    serve_hermes_parser.add_argument("--config", default="configs/system.toml")
    _add_environment_arguments(serve_hermes_parser)

    setup_modal_parser = subparsers.add_parser(
        "setup-modal",
        help="Install/configure the opt-in hosted Modal model gateway.",
    )
    setup_modal_parser.add_argument(
        "--credential-file",
        default=str(Path.home() / ".config" / "godsgate" / "hosted-services.env"),
    )
    setup_modal_parser.add_argument("--environment", default="prod")
    setup_modal_parser.add_argument("--modal-bin", default="modal")
    setup_modal_parser.add_argument(
        "--rotate-proxy-token",
        action="store_true",
        help="Create and select a new Modal runtime proxy token.",
    )

    init_parser = subparsers.add_parser("init", help="Create a starter config and local directories.")
    _add_runtime_arguments(init_parser, include_workflow=False)
    init_parser.add_argument("--force", action="store_true", help="Overwrite an existing config file.")

    doctor_parser = subparsers.add_parser("doctor", help="Validate configuration, workflow, and hosted-provider readiness.")
    _add_runtime_arguments(doctor_parser)
    doctor_parser.add_argument("--onboarding", action="store_true", help="Print the scriptable first-run onboarding report.")
    doctor_parser.add_argument(
        "--deep-blast",
        action="store_true",
        help="Run live NCBI remote BLAST probes for configured nt/nr databases.",
    )
    doctor_parser.add_argument(
        "--live-models",
        action="store_true",
        help="Report safe hosted-model probe support without submitting biological workloads.",
    )
    doctor_parser.add_argument(
        "--hosted",
        action="store_true",
        help="Run only safe hosted health/metadata probes and include credential onboarding guidance.",
    )
    doctor_parser.add_argument("--json", action="store_true", help="Print JSON (the doctor output format).")

    onboard_parser = subparsers.add_parser("onboard", help="Run the first-clone onboarding wizard.")
    _add_runtime_arguments(onboard_parser, include_agent=False)
    onboard_parser.add_argument("--non-interactive", dest="interactive", action="store_false", default=True, help="Do not prompt; use defaults and --answers.")
    onboard_parser.add_argument("--answers", default=None, help="JSON file with scriptable onboarding answers.")

    quickstart_parser = subparsers.add_parser("quickstart", help="Show the shortest path to a first successful run.")
    _add_runtime_arguments(quickstart_parser)

    matrix_parser = subparsers.add_parser("capability-matrix", help="Show hosted-provider and Galaxy capability readiness.")
    _add_runtime_arguments(matrix_parser, include_agent=False, include_workflow=False)
    matrix_parser.add_argument("--json", action="store_true", help="Print the matrix as JSON.")

    loop_report_parser = subparsers.add_parser("summarize-debug-loop", help="Summarize a debug-loop artifact directory or results file.")
    loop_report_parser.add_argument("path", help="Path to a debug-loop directory or a loop_results/baseline_summary JSON file.")
    loop_report_parser.add_argument("--title", default="Debug Loop Summary", help="Markdown report title.")
    loop_report_parser.add_argument("--json", action="store_true", help="Print the summary as JSON instead of Markdown.")

    manifest_parser = subparsers.add_parser("show-agent-manifest", help="Print the selected agent backend manifest.")
    _add_runtime_arguments(manifest_parser)

    tools_parser = subparsers.add_parser("show-tools", help="Print the registered tool manifest.")
    _add_runtime_arguments(tools_parser, include_agent=False, include_workflow=False)

    galaxy_workflows_parser = subparsers.add_parser("galaxy-workflows", help="Inspect and curate trusted Galaxy workflow registry entries.")
    _add_runtime_arguments(galaxy_workflows_parser, include_agent=False, include_workflow=False)
    galaxy_workflows_sub = galaxy_workflows_parser.add_subparsers(dest="galaxy_workflows_command")
    galaxy_workflows_list = galaxy_workflows_sub.add_parser("list", help="List trusted and legacy Galaxy workflow entries.")
    galaxy_workflows_list.add_argument("--analysis-subtype", default=None)
    galaxy_workflows_validate = galaxy_workflows_sub.add_parser("validate", help="Validate registry entries against Galaxy workflow metadata.")
    galaxy_workflows_validate.add_argument("--analysis-subtype", default=None)
    galaxy_workflows_discover = galaxy_workflows_sub.add_parser("discover", help="Discover candidate Galaxy workflows for an analysis subtype.")
    galaxy_workflows_discover.add_argument("--analysis-subtype", required=True)
    galaxy_workflows_discover.add_argument("--topic", default=None)
    galaxy_workflows_promote = galaxy_workflows_sub.add_parser("promote", help="Promote a discovered workflow candidate into the trusted registry.")
    galaxy_workflows_promote.add_argument("--candidate-id", default=None)
    galaxy_workflows_promote.add_argument("--source-id", default=None)
    galaxy_workflows_promote.add_argument("--workflow-id", default=None)
    galaxy_workflows_promote.add_argument("--analysis-subtype", required=True)
    galaxy_workflows_promote.add_argument("--registry-id", default=None)
    galaxy_workflows_promote.add_argument("--validated", action="store_true")
    galaxy_workflows_promote.add_argument("--evidence", default=None)

    galaxy_tools_parser = subparsers.add_parser("galaxy-tools", help="Inspect and curate the trusted Galaxy tool registry.")
    _add_runtime_arguments(galaxy_tools_parser, include_agent=False, include_workflow=False)
    galaxy_tools_sub = galaxy_tools_parser.add_subparsers(dest="galaxy_tools_command")
    galaxy_tools_list = galaxy_tools_sub.add_parser("list", help="List trusted Galaxy tool registry entries.")
    galaxy_tools_list.add_argument("--analysis-subtype", default=None)
    galaxy_tools_validate = galaxy_tools_sub.add_parser("validate", help="Validate tool registry entries against Galaxy tool metadata.")
    galaxy_tools_validate.add_argument("--analysis-subtype", default=None)
    galaxy_tools_sources = galaxy_tools_sub.add_parser("sources", help="List the committed trusted-source catalog.")
    galaxy_tools_sources.add_argument("--kind", choices=["tool", "workflow"], default=None)
    galaxy_tools_sources.add_argument("--analysis-subtype", default=None)
    galaxy_tools_promote = galaxy_tools_sub.add_parser("promote", help="Promote a trusted-source tool entry into the tool registry.")
    galaxy_tools_promote.add_argument("--source-id", required=True)
    galaxy_tools_promote.add_argument("--analysis-subtype", default=None)
    galaxy_tools_promote.add_argument("--registry-id", default=None)
    galaxy_tools_promote.add_argument("--validated", action="store_true")
    galaxy_tools_promote.add_argument("--evidence", default=None)
    galaxy_tools_disable = galaxy_tools_sub.add_parser("disable", help="Disable a trusted tool registry entry by registry id.")
    galaxy_tools_disable.add_argument("--registry-id", required=True)

    galaxy_sources_parser = subparsers.add_parser("galaxy-sources", help="Refresh and apply proposed Galaxy trusted-source catalogs.")
    _add_runtime_arguments(galaxy_sources_parser, include_agent=False, include_workflow=False)
    galaxy_sources_sub = galaxy_sources_parser.add_subparsers(dest="galaxy_sources_command")
    galaxy_sources_list = galaxy_sources_sub.add_parser("list", help="List the committed trusted-source catalog.")
    galaxy_sources_list.add_argument("--kind", choices=["tool", "workflow"], default=None)
    galaxy_sources_list.add_argument("--analysis-subtype", default=None)
    galaxy_sources_refresh = galaxy_sources_sub.add_parser("refresh", help="Online refresh of source refs and content hashes into a proposal file.")
    galaxy_sources_refresh.add_argument("--source-id", action="append", default=[])
    galaxy_sources_refresh.add_argument("--ref", default=None)
    galaxy_sources_refresh.add_argument("--branch", default="main")
    galaxy_sources_sub.add_parser("diff", help="Diff the committed trusted-source catalog against the proposal.")
    galaxy_sources_sub.add_parser("apply", help="Apply the proposed trusted-source catalog offline.")

    datasets_parser = subparsers.add_parser("datasets", help="Bootstrap and inspect local datasets (BLAST, Pfam).")
    datasets_sub = datasets_parser.add_subparsers(dest="dataset_command")

    blast_parser = datasets_sub.add_parser("blast", help="Manage local BLAST databases.")
    blast_parser.add_argument("--database", default=None, help="Database name (e.g., nt, nr).")
    blast_parser.add_argument("--curated", default=None, help="Build a curated BLAST database with this name.")
    blast_parser.add_argument("--dbtype", choices=["prot", "nucl"], default=None, help="Curated BLAST database type.")
    blast_parser.add_argument("--from-fasta", default=None, help="Build a curated BLAST database from this FASTA file.")
    blast_parser.add_argument("--from-accessions", default=None, help="Comma-separated accessions to fetch once and cache into a curated BLAST database.")
    blast_parser.add_argument("--organism", default=None, help="Optional organism label for curated BLAST database provenance.")
    blast_parser.add_argument("--install", action="store_true", help="Install/refresh the database using update_blastdb.pl when available.")
    blast_parser.add_argument("--force", action="store_true", help="Replace existing non-publication-ready database files before installing.")
    blast_parser.add_argument("--update-blastdb", default=None, help="Path to update_blastdb.pl (optional).")
    blast_parser.add_argument("--no-decompress", action="store_true", help="Do not decompress archives (if supported).")
    _add_runtime_arguments(blast_parser, include_agent=False, include_workflow=False)

    diamond_parser = datasets_sub.add_parser("diamond", help="Manage local DIAMOND databases.")
    diamond_parser.add_argument("--database", default=None, help="Database name (e.g., swissprot).")
    diamond_parser.add_argument("--from-fasta", default=None, help="Build a DIAMOND database from this FASTA file.")
    diamond_parser.add_argument("--install", action="store_true", help="Build/install the DIAMOND database from --from-fasta.")
    diamond_parser.add_argument("--status", action="store_true", help="Report DIAMOND database status.")
    _add_runtime_arguments(diamond_parser, include_agent=False, include_workflow=False)

    pfam_parser = datasets_sub.add_parser("pfam", help="Manage Pfam-A HMM database for hmmscan.")
    pfam_parser.add_argument("--install", action="store_true", help="Download Pfam-A.hmm.gz and install to the configured path.")
    pfam_parser.add_argument("--url", default=None, help="Override Pfam-A.hmm.gz download URL.")
    pfam_parser.add_argument("--no-hmmpress", action="store_true", help="Skip hmmpress indexing step.")
    pfam_parser.add_argument("--hmmpress-bin", default="hmmpress", help="hmmpress binary name or path.")
    _add_runtime_arguments(pfam_parser, include_agent=False, include_workflow=False)

    return parser


def _resolve_environment_file(explicit_path: str | None) -> str | None:
    if explicit_path:
        return explicit_path
    default_path = Path(DEFAULT_CREDENTIAL_FILE).expanduser()
    return str(default_path) if default_path.is_file() else None


def main() -> None:
    parser = build_parser()
    args = parser.parse_args(_normalize_argv(sys.argv[1:]))
    env_file = _resolve_environment_file(getattr(args, "env_file", None))
    if env_file:
        try:
            load_environment_file(env_file, allow_insecure=bool(getattr(args, "allow_insecure_env_file", False)))
        except EnvironmentFileError as exc:
            parser.error(str(exc))

    if args.command == "init":
        print(json.dumps(initialize_workspace(args.config, agent_name=args.agent, force=args.force), indent=2))
        return

    if args.command == "doctor":
        if bool(getattr(args, "onboarding", False)):
            print(
                json.dumps(
                    to_jsonable(
                        run_onboarding(
                            args.config,
                            interactive=False,
                            answers={},
                            workflow_path=args.workflow,
                        )
                    ),
                    indent=2,
                )
            )
            return
        print(
            json.dumps(
                doctor_report(
                    args.config,
                    workflow_path=args.workflow,
                    deep_blast=bool(args.deep_blast),
                    live_models=bool(args.live_models),
                    hosted=bool(args.hosted),
                ),
                indent=2,
            )
        )
        return

    if args.command == "onboard":
        print(
            json.dumps(
                to_jsonable(
                    run_onboarding(
                        args.config,
                        interactive=bool(args.interactive),
                        answers=_load_answers_payload(args.answers),
                        workflow_path=args.workflow,
                    )
                ),
                indent=2,
            )
        )
        return

    if args.command == "serve":
        raise SystemExit(serve_main(["--host", args.host, "--port", str(args.port), "--config", args.config, "--workflow", args.workflow]))

    if args.command == "serve-hermes":
        from bioagent.agent.hermes_bridge import serve_hermes_main

        forwarded = ["--config", args.config]
        if args.host is not None:
            forwarded.extend(["--host", args.host])
        if args.port is not None:
            forwarded.extend(["--port", str(args.port)])
        raise SystemExit(serve_hermes_main(forwarded))

    if args.command == "setup-modal":
        from bioagent.modal_setup import ModalSetupError, setup_modal

        try:
            result = setup_modal(
                credential_file=args.credential_file,
                environment=args.environment,
                modal_bin=args.modal_bin,
                rotate_proxy_token=bool(args.rotate_proxy_token),
            )
        except ModalSetupError as exc:
            parser.error(str(exc))
        print(json.dumps(result, indent=2))
        return

    if args.command == "quickstart":
        print(json.dumps(quickstart_guide(args.config, agent_name=args.agent), indent=2))
        return

    if args.command == "capability-matrix":
        settings = Settings.load(args.config)
        matrix = build_capability_matrix(settings)
        if args.json:
            print(json.dumps(to_jsonable(matrix), indent=2))
        else:
            print(_format_capability_matrix(matrix))
        return

    if args.command == "summarize-debug-loop":
        results = load_loop_artifact(args.path)
        summary = summarize_loop_results(results)
        if args.json:
            print(json.dumps(summary, indent=2))
            return
        print(render_loop_report(summary, title=args.title, source_path=args.path), end="")
        return

    if args.command == "datasets":
        _ensure_config_exists(args.config, getattr(args, "agent", "hermes"))
        pipeline = AutonomousBioPipeline.from_config(args.config)
        settings = pipeline.settings
        if args.dataset_command == "blast":
            if args.curated:
                if not args.dbtype:
                    parser.error("datasets blast --curated requires --dbtype {prot,nucl}")
                accessions = [item.strip() for item in str(args.from_accessions or "").split(",") if item.strip()]
                result = build_curated_blast_database(
                    database_root=settings.blast.database_root,
                    name=str(args.curated),
                    dbtype=str(args.dbtype),
                    from_fasta=args.from_fasta,
                    from_accessions=accessions or None,
                    organism=args.organism,
                    email=settings.retrieval.email,
                )
                print(json.dumps(result, indent=2))
                return
            if not args.database:
                print(json.dumps({"databases": list_blast_databases(settings.blast.database_root)}, indent=2))
                return
            if args.install:
                result = bootstrap_blast_database(
                    settings.blast.database_root,
                    args.database,
                    update_blastdb_path=args.update_blastdb,
                    decompress=not bool(args.no_decompress),
                    force=bool(args.force),
                )
            else:
                result = blast_dataset_status(settings.blast.database_root, args.database)
            print(json.dumps(result.__dict__, indent=2))
            return
        if args.dataset_command == "diamond":
            if not args.database:
                print(json.dumps({"databases": list_diamond_databases(settings.diamond.database_root)}, indent=2))
                return
            if args.install:
                result = build_diamond_database(
                    database_root=settings.diamond.database_root,
                    database=args.database,
                    from_fasta=args.from_fasta,
                    diamond_bin=settings.diamond.diamond_bin,
                )
                print(json.dumps(result, indent=2))
                return
            result = diamond_dataset_status(settings.diamond.database_root, args.database)
            print(json.dumps(result.__dict__, indent=2))
            return
        if args.dataset_command == "pfam":
            pfam_path = settings.domains.pfam_database
            if args.install:
                result = bootstrap_pfam(
                    pfam_path,
                    url=args.url or "https://ftp.ebi.ac.uk/pub/databases/Pfam/current_release/Pfam-A.hmm.gz",
                    hmmpress=not bool(args.no_hmmpress),
                    hmmpress_bin=str(args.hmmpress_bin),
                )
            else:
                result = pfam_status(pfam_path)
            print(json.dumps(result.__dict__, indent=2))
            return
        parser.error("datasets requires a subcommand (blast|diamond|pfam)")

    pipeline = None
    if hasattr(args, "config"):
        _ensure_config_exists(args.config, getattr(args, "agent", "hermes"))
        pipeline = AutonomousBioPipeline.from_config(args.config)
        configure_default_pipeline(pipeline)

    if args.command == "show-tools":
        assert pipeline is not None
        print(json.dumps(build_tool_registry(pipeline).manifest(), indent=2))
        return

    if args.command == "show-agent-manifest":
        assert pipeline is not None
        print(json.dumps(pipeline.agent_manifest(args.agent, workflow_path=args.workflow), indent=2))
        return

    if args.command == "galaxy-workflows":
        assert pipeline is not None
        if args.galaxy_workflows_command == "list":
            print(json.dumps(pipeline.list_galaxy_workflows(analysis_subtype=args.analysis_subtype, galaxy_server=args.galaxy_server), indent=2))
            return
        if args.galaxy_workflows_command == "validate":
            print(json.dumps(pipeline.validate_galaxy_workflow_registry(analysis_subtype=args.analysis_subtype, galaxy_server=args.galaxy_server), indent=2))
            return
        if args.galaxy_workflows_command == "discover":
            print(json.dumps(pipeline.discover_galaxy_workflows(args.analysis_subtype, topic=args.topic, galaxy_server=args.galaxy_server), indent=2))
            return
        if args.galaxy_workflows_command == "promote":
            if bool(args.candidate_id) == bool(args.source_id):
                parser.error("galaxy-workflows promote requires exactly one of --candidate-id or --source-id")
            print(
                json.dumps(
                    pipeline.promote_galaxy_workflow_candidate(
                        candidate_id=args.candidate_id,
                        analysis_subtype=args.analysis_subtype,
                        galaxy_server=args.galaxy_server,
                        registry_id=args.registry_id,
                        source_id=args.source_id,
                        workflow_id=args.workflow_id,
                        validated=bool(args.validated),
                        evidence=args.evidence,
                    ),
                    indent=2,
                )
            )
            return
        parser.error("galaxy-workflows requires a subcommand (list|validate|discover|promote)")

    if args.command == "galaxy-tools":
        assert pipeline is not None
        if args.galaxy_tools_command == "list":
            print(json.dumps(pipeline.list_galaxy_tools(analysis_subtype=args.analysis_subtype, galaxy_server=args.galaxy_server), indent=2))
            return
        if args.galaxy_tools_command == "validate":
            print(json.dumps(pipeline.validate_galaxy_tool_registry(analysis_subtype=args.analysis_subtype, galaxy_server=args.galaxy_server), indent=2))
            return
        if args.galaxy_tools_command == "sources":
            print(json.dumps(pipeline.list_galaxy_trusted_sources(kind=args.kind, analysis_subtype=args.analysis_subtype), indent=2))
            return
        if args.galaxy_tools_command == "promote":
            print(
                json.dumps(
                    pipeline.promote_galaxy_tool_candidate(
                        args.source_id,
                        analysis_subtype=args.analysis_subtype,
                        galaxy_server=args.galaxy_server,
                        registry_id=args.registry_id,
                        validated=bool(args.validated),
                        evidence=args.evidence,
                    ),
                    indent=2,
                )
            )
            return
        if args.galaxy_tools_command == "disable":
            print(json.dumps(pipeline.disable_galaxy_tool(args.registry_id, galaxy_server=args.galaxy_server), indent=2))
            return
        parser.error("galaxy-tools requires a subcommand (list|validate|sources|promote|disable)")

    if args.command == "galaxy-sources":
        assert pipeline is not None
        if args.galaxy_sources_command == "list":
            print(json.dumps(pipeline.list_galaxy_trusted_sources(kind=args.kind, analysis_subtype=args.analysis_subtype), indent=2))
            return
        if args.galaxy_sources_command == "refresh":
            print(
                json.dumps(
                    pipeline.refresh_galaxy_trusted_sources(
                        source_ids=args.source_id or None,
                        ref=args.ref,
                        branch=args.branch,
                    ),
                    indent=2,
                )
            )
            return
        if args.galaxy_sources_command == "diff":
            print(json.dumps(pipeline.diff_galaxy_trusted_sources(), indent=2))
            return
        if args.galaxy_sources_command == "apply":
            print(json.dumps(pipeline.apply_galaxy_trusted_sources_proposal(), indent=2))
            return
        parser.error("galaxy-sources requires a subcommand (list|refresh|diff|apply)")

    if args.command == "package-run":
        result = package_repo_export(args.run_dir, include_repo_export=bool(args.include_repo_export), commands_used=["bioagent package-run"])
        if args.json:
            print(json.dumps(to_jsonable(result), indent=2))
            return
        print(f"Run packaged. Manifest: {result['run_manifest']}")
        if result.get("repo_export"):
            print(f"Repo export: {result['repo_export']}")
        return

    if args.command == "paper-from-run":
        result = _paper_from_run(args.run_path, include_repo_export=bool(args.include_repo_export))
        if args.json:
            print(json.dumps(to_jsonable(result), indent=2))
            return
        print(f"Paper run: {result['run_dir']}")
        if result.get("markdown"):
            print(f"Markdown paper: {result['markdown']}")
        if result.get("validation_report"):
            print(f"Validation report: {result['validation_report']}")
        return

    if args.command == "inspect-run":
        result = _inspect_run(args.run_path)
        if args.json:
            print(json.dumps(to_jsonable(result), indent=2))
            return
        print(_format_inspect_run_summary(result), end="")
        return

    if args.command == "validate-run":
        result = _validate_run(args.run_path)
        if args.json:
            print(json.dumps(to_jsonable(result), indent=2))
            return
        print(json.dumps(result, indent=2))
        return

    if args.command == "verify-run":
        result = _verify_run(args.run_path)
        print(json.dumps(to_jsonable(result), indent=2) if args.json else result["summary"])
        return

    if args.command == "audit":
        from bioagent.audit import audit_roots, write_markdown_report

        roots = list(args.roots or ["outputs"])
        report = audit_roots([Path(root) for root in roots], max_examples=int(args.max_examples))
        write_markdown_report(report, args.output_md)
        Path(args.output_json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output_json).write_text(json.dumps(to_jsonable(report), indent=2, sort_keys=True), encoding="utf-8")
        print(_format_audit_summary(report, output_md=args.output_md, output_json=args.output_json), end="")
        return

    if args.command != "run":
        if args.command != "research-paper":
            parser.error("a command is required")

    if args.command == "research-paper":
        assert pipeline is not None
        workflow_path = args.workflow or str(Path("configs") / "hermes_research_paper_workflow.yaml")
        topic, organism_provenance = _prepare_input_with_organism_hint(
            args.topic,
            explicit_organism=getattr(args, "organism", None),
            settings=pipeline.settings,
            command_name=args.command,
        )
        runtime_options = _interactive_research_intent(
            topic,
            _paper_runtime_options(args),
            non_interactive=bool(args.non_interactive),
        )
        preview = build_run_preview(topic, runtime_options, pipeline.settings)
        _maybe_show_and_confirm_preview(preview, yes=bool(args.yes), non_interactive=bool(args.non_interactive), json_mode=bool(args.json))
        launch_context = build_cli_launch_context(
            argv=list(sys.argv),
            command_name=args.command,
            config_path=args.config,
            workflow_path=workflow_path,
            agent=args.agent,
        )
        result = pipeline.agent_adapter(args.agent, workflow_path=workflow_path).run(
            topic,
            report_formats=[item.strip() for item in str(args.paper_format).split(",") if item.strip()],
            runtime_options=runtime_options,
            launch_context=launch_context,
        )
        _write_input_provenance_from_result(result, organism_provenance)
        if args.json:
            print(json.dumps(to_jsonable(result), indent=2))
            return
        print(f"Paper run complete. Run directory: {result['state'].output_dir}")
        paper_outputs = result.get("paper_outputs", {})
        if paper_outputs.get("markdown"):
            print(f"Markdown paper: {paper_outputs['markdown']}")
        if paper_outputs.get("html"):
            print(f"HTML paper: {paper_outputs['html']}")
        if paper_outputs.get("docx"):
            print(f"DOCX paper: {paper_outputs['docx']}")
        if paper_outputs.get("pdf"):
            print(f"PDF paper: {paper_outputs['pdf']}")
        if paper_outputs.get("run_manifest"):
            print(f"Run manifest: {paper_outputs['run_manifest']}")
        return

    assert pipeline is not None
    query, organism_provenance = _prepare_input_with_organism_hint(
        args.query,
        explicit_organism=getattr(args, "organism", None),
        settings=pipeline.settings,
        command_name=args.command,
    )
    runtime_options = _runtime_options(args)
    if bool(args.non_interactive):
        runtime_options["clarification_source"] = "inferred_default"
    preview = build_run_preview(query, runtime_options, pipeline.settings)
    _maybe_show_and_confirm_preview(preview, yes=bool(args.yes), non_interactive=bool(args.non_interactive), json_mode=bool(args.json))
    launch_context = build_cli_launch_context(
        argv=list(sys.argv),
        command_name=args.command,
        config_path=args.config,
        workflow_path=args.workflow,
        agent=args.agent,
    )
    try:
        while True:
            try:
                result = pipeline.agent_adapter(args.agent, workflow_path=args.workflow).run(
                    query,
                    resume_state_path=args.resume,
                    resume_allow_input_mismatch=bool(args.resume_allow_input_mismatch),
                    report_formats=[item.strip() for item in str(args.report_format).split(",") if item.strip()],
                    runtime_options=runtime_options,
                    launch_context=launch_context,
                )
                break
            except OrganismHintRequiredError as exc:
                if args.json or not sys.stdin.isatty():
                    raise
                organism_hint = input(f"{exc}\nOrganism hint: ").strip()
                if not organism_hint:
                    raise SystemExit(2) from exc
                query = _apply_organism_hint(query, organism_hint)
                organism_provenance = None
    except LookupError as exc:
        payload = {
            "ok": False,
            "error": str(exc),
            "error_type": "lookup_error",
            "hint": _lookup_error_hint(exc),
        }
        if args.json:
            print(json.dumps(payload, indent=2))
        else:
            print(payload["error"], file=sys.stderr)
            print(payload["hint"], file=sys.stderr)
        raise SystemExit(2) from exc
    if args.json:
        _write_input_provenance_from_result(result, organism_provenance)
        print(json.dumps(to_jsonable(result), indent=2))
        return

    _write_input_provenance_from_result(result, organism_provenance)

    report_paths = result["report_paths"]
    inference = result["inference"]
    alignment = result.get("alignment")
    print(f"Run complete. Markdown report: {report_paths['markdown']}")
    print(f"JSON report: {report_paths['json']}")
    print(f"Confidence: {inference.confidence}")
    print(f"Hypothesis: {inference.summary}")
    if alignment:
        print(
            "Alignment follow-up: "
            f"{alignment.program} across {alignment.sequence_count} sequences "
            f"({alignment.mean_identity_to_query:.2f}% mean identity to query)"
        )


def _apply_organism_hint(query: str, organism_hint: str) -> str:
    base = query.strip()
    organism = organism_hint.strip()
    if not organism:
        return base
    return f"{base} [{organism}]"


def _prepare_input_with_organism_hint(
    value: str,
    *,
    explicit_organism: str | None,
    settings,
    command_name: str,
) -> tuple[str, dict[str, object] | None]:
    raw = str(value or "").strip()
    if explicit_organism and needs_organism_disambiguation(raw):
        return _apply_organism_hint(raw, explicit_organism), None
    if not needs_organism_disambiguation(raw):
        return raw, None
    default_organism = str(getattr(getattr(settings, "pipeline", None), "default_organism", "Homo_sapiens") or "Homo_sapiens")
    display_default = _display_organism(default_organism)
    effective = _apply_organism_hint(raw, display_default)
    suggestions = _organism_suggestions(raw, display_default)
    print(_organism_disambiguation_message(raw, suggestions, command_name=command_name), file=sys.stderr)
    return effective, {
        "original_input": raw,
        "effective_input": effective,
        "organism_basis": "config_default",
        "organism_defaulted": True,
        "selected_organism": display_default,
        "warning": "organism inferred, not user-specified",
    }


def _organism_suggestions(symbol: str, default_organism: str) -> list[str]:
    organisms = []
    for organism in (default_organism, "Homo sapiens", "Mus musculus"):
        if organism and organism not in organisms:
            organisms.append(organism)
    return [_apply_organism_hint(symbol, organism) for organism in organisms[:3]]


def _organism_disambiguation_message(symbol: str, suggestions: list[str], *, command_name: str) -> str:
    if suggestions:
        rerun = f"python3 -m bioagent.cli {command_name} {json.dumps(suggestions[0])}"
    else:
        rerun = f"python3 -m bioagent.cli {command_name} {json.dumps(symbol)}"
    lines = [
        f"'{symbol}' can refer to multiple organisms.",
        "Using the configured default organism for this run; record will note that the organism was inferred.",
        "Suggested explicit forms:",
    ]
    lines.extend(f"- {suggestion}" for suggestion in suggestions)
    lines.append(f"Re-run explicitly with: {rerun}")
    return "\n".join(lines)


def _display_organism(value: str) -> str:
    return " ".join(part for part in str(value or "").replace("_", " ").split())


def _write_input_provenance_from_result(result: dict[str, object], provenance: dict[str, object] | None) -> str | None:
    if not provenance:
        return None
    state = result.get("state") if isinstance(result, dict) else None
    output_dir = getattr(state, "output_dir", None)
    if not output_dir and isinstance(state, dict):
        output_dir = state.get("output_dir")
    if not output_dir:
        return None
    try:
        analysis_dir = Path(str(output_dir)) / "analysis"
        analysis_dir.mkdir(parents=True, exist_ok=True)
        path = analysis_dir / "input_provenance.json"
        path.write_text(json.dumps(to_jsonable(provenance), indent=2), encoding="utf-8")
        return str(path)
    except OSError:
        return None


def _lookup_error_hint(exc: LookupError) -> str:
    if isinstance(exc, (OrganismHintRequiredError, InvalidIdentifierError)):
        return str(exc)
    return (
        "Try a supported sequence-oriented input such as a gene symbol (TP53 [Homo sapiens]), accession (P04637, NM_000546.6), "
        "or a FASTA/raw DNA or protein sequence. Use `research-paper` for natural-language literature questions."
    )


def _format_audit_summary(report: dict[str, object], *, output_md: str, output_json: str) -> str:
    lines = [f"Wrote {output_md} and {output_json}", "Top blocking checks:"]
    checks = list(report.get("top_blocking_checks", []) or [])
    if checks:
        for name, count in checks[:10]:
            lines.append(f"- {name}: {count}")
    else:
        lines.append("- none")
    lines.append("Top blocking reasons:")
    reasons = list(report.get("top_blocking_reasons", []) or [])
    if reasons:
        for name, count in reasons[:10]:
            lines.append(f"- {name}: {count}")
    else:
        lines.append("- none")
    return "\n".join(lines).rstrip() + "\n"


def _load_answers_payload(path: str | None) -> dict[str, object]:
    if not path:
        return {}
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise SystemExit(f"Could not read onboarding answers file {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise SystemExit(f"Onboarding answers file is not valid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise SystemExit("Onboarding answers file must contain a JSON object.")
    return payload


def _format_capability_matrix(matrix: dict[str, object]) -> str:
    auth = dict(matrix.get("galaxy_auth", {}) or {})
    lines = [
        "Capability matrix",
        f"Galaxy auth: reachable={bool(auth.get('service_reachable'))} authenticated={bool(auth.get('authenticated'))} blocker={auth.get('blocker') or 'none'}",
        "",
        "task\tkind\tlocal\tstate\trunnable\tblocker",
    ]
    for row in list(matrix.get("rows", []) or []):
        payload = dict(row or {})
        lines.append(
            "\t".join(
                [
                    str(payload.get("task", "")),
                    str(payload.get("kind", "")),
                    str(payload.get("local", "")),
                    str(payload.get("state", "")),
                    str(payload.get("runnable", "")),
                    str(payload.get("blocker") or ""),
                ]
            )
        )
    return "\n".join(lines).rstrip() + "\n"


def _add_runtime_arguments(
    parser: argparse.ArgumentParser,
    include_agent: bool = True,
    include_workflow: bool = True,
) -> None:
    parser.add_argument("--config", default="configs/system.toml", help="Path to TOML configuration file.")
    if include_agent:
        parser.add_argument(
            "--agent",
            choices=("openclaw", "hermes"),
            default="hermes",
            help="Select which agent backend to use.",
        )
    if include_workflow:
        parser.add_argument("--workflow", default=None, help="Override the workflow YAML path for the selected agent.")
    parser.add_argument("--galaxy-server", default=None, help="Override the Galaxy server profile to use for Galaxy-backed routing.")
    _add_environment_arguments(parser)


def _add_environment_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--env-file",
        default=None,
        help="Explicitly load allowlisted credentials/settings from a dotenv file before configuration.",
    )
    parser.add_argument(
        "--allow-insecure-env-file",
        action="store_true",
        help="Allow an explicit environment file with group/world permissions.",
    )


def _add_paper_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--style", default="final_research_paper", help="Named style profile to use.")
    parser.add_argument("--online-first", dest="online_first", action="store_true", default=True, help="Prefer online literature/database tools.")
    parser.add_argument("--offline-first", dest="online_first", action="store_false", help="Disable online-first behavior.")
    parser.add_argument(
        "--pipeline-mode",
        default="auto",
        choices=("always", "auto", "never"),
        help="Control whether Godsgate should force computational routing, infer it automatically, or skip it.",
    )
    parser.add_argument(
        "--research-mode",
        default="auto",
        choices=("always", "auto", "never"),
        help="Control whether literature/evidence gathering should be forced, inferred automatically, or skipped.",
    )
    parser.add_argument(
        "--work-mode",
        default=None,
        choices=("research_only", "pipeline_only", "research_and_pipeline"),
        help="Explicitly choose whether the run should focus on research, pipeline execution, or both.",
    )
    parser.add_argument(
        "--primary-output",
        default=None,
        choices=("paper", "evidence_pack", "analysis_run", "undecided"),
        help="Optional primary output target used by the intent clarification layer.",
    )
    parser.add_argument("--context", default=None, help="Optional organism, dataset, or domain context for intent clarification.")
    parser.add_argument("--no-auto-data", action="store_true", help="Do not search for and stage public datasets when pipeline inputs are missing.")
    parser.add_argument("--data-accession", action="append", default=[], help="Optional public dataset accession hint such as GSE, SRR, PRJNA, or E-MTAB. Repeat for multiple hints.")
    parser.add_argument("--data-url", action="append", default=[], help="Optional direct public data URL hint. Repeat for multiple hints.")
    parser.add_argument("--allow-code-generation", action="store_true", help="Allow policy-gated code generation/export.")
    parser.add_argument("--paper-format", default="md,html", help="Comma-separated paper formats (md,html,docx,pdf).")
    parser.add_argument("--citation-style", default="apa", choices=("apa", "nature", "cell", "mla"))
    parser.add_argument("--target-length", default="standard", choices=("short", "standard", "full"))
    parser.add_argument(
        "--novelty-mode",
        default=None,
        choices=("synthesis", "sequence", "off"),
        help="Novelty gate to apply: synthesis is laptop-friendly; sequence requires completed similarity evidence.",
    )
    parser.add_argument("--include-supplement", action="store_true", default=True, help="Generate supplementary files.")
    parser.add_argument("--include-repo-export", action="store_true", help="Generate repo_export/ scaffolding.")
    parser.add_argument("--human-review-gates", action="store_true", help="Enable explicit review checkpoints.")
    parser.add_argument("--auto", action="store_true", help="Run without stopping for review gates.")
    parser.add_argument("--count-matrix", default=None, help="Path to a bulk RNA-seq count matrix (CSV/TSV).")
    parser.add_argument("--sample-sheet", default=None, help="Path to a sample metadata sheet with sample and condition columns.")
    parser.add_argument("--contrasts", default=None, help="Optional contrast specification such as 'treated:control'.")
    parser.add_argument("--taxonomy-table", default=None, help="Path to a taxonomy or metagenomics table for microbiology workflows.")
    parser.add_argument("--assembly-fasta", default=None, help="Path to an assembly FASTA for biodiversity-genomics workflows.")
    parser.add_argument("--image-input", default=None, help="Path to an image or microscopy file for imaging workflows.")
    parser.add_argument(
        "--galaxy-input",
        action="append",
        default=[],
        help="Generic Galaxy workflow input mapping in the form role=/path/to/file. Repeat for multiple roles.",
    )


def _normalize_argv(argv: list[str]) -> list[str]:
    if not argv:
        return ["quickstart"]
    if argv[0] == "galaxy-workflows":
        return _normalize_galaxy_subcommand_argv(argv, "galaxy-workflows", {"list", "validate", "discover", "promote"})
    if argv[0] == "galaxy-tools":
        return _normalize_galaxy_subcommand_argv(argv, "galaxy-tools", {"list", "validate", "sources", "promote", "disable"})
    if argv[0] == "galaxy-sources":
        return _normalize_galaxy_subcommand_argv(argv, "galaxy-sources", {"list", "refresh", "diff", "apply"})
    if argv[0] in KNOWN_COMMANDS:
        return argv
    if "--show-tools" in argv:
        return ["show-tools", *[item for item in argv if item != "--show-tools"]]
    if "--show-agent-manifest" in argv:
        return ["show-agent-manifest", *[item for item in argv if item != "--show-agent-manifest"]]
    if "--validate-setup" in argv:
        return ["doctor", *[item for item in argv if item != "--validate-setup"]]
    if argv[0].startswith("-"):
        return ["run", *argv]
    return ["run", *argv]


def _normalize_galaxy_subcommand_argv(argv: list[str], command: str, subcommands: set[str]) -> list[str]:
    subcommand_index = next((index for index, item in enumerate(argv[1:], start=1) if item in subcommands), None)
    if subcommand_index is None:
        return argv
    before_subcommand = list(argv[1:subcommand_index])
    after_subcommand = list(argv[subcommand_index + 1 :])
    moved_runtime_args: list[str] = []
    remaining_subcommand_args: list[str] = []
    index = 0
    while index < len(after_subcommand):
        item = after_subcommand[index]
        if item in {"--config", "--galaxy-server"} and index + 1 < len(after_subcommand):
            moved_runtime_args.extend([item, after_subcommand[index + 1]])
            index += 2
            continue
        if item.startswith("--config=") or item.startswith("--galaxy-server="):
            moved_runtime_args.append(item)
            index += 1
            continue
        remaining_subcommand_args.append(item)
        index += 1
    return [
        command,
        *before_subcommand,
        *moved_runtime_args,
        argv[subcommand_index],
        *remaining_subcommand_args,
    ]


def _normalize_galaxy_workflows_argv(argv: list[str]) -> list[str]:
    return _normalize_galaxy_subcommand_argv(argv, "galaxy-workflows", {"list", "validate", "discover", "promote"})


def _ensure_config_exists(config_path: str, agent_name: str) -> None:
    if config_path and not os.path.exists(config_path):
        initialize_workspace(config_path, agent_name=agent_name, force=False)


def _paper_runtime_options(args: argparse.Namespace) -> dict[str, object]:
    return {
        **_runtime_options(args),
        "style_name": args.style,
        "style_reference": "configs/style_reference.md",
        "online_first": bool(args.online_first),
        "pipeline_mode": args.pipeline_mode,
        "research_mode": args.research_mode,
        "work_mode": args.work_mode,
        "primary_output": args.primary_output,
        "context": args.context,
        "allow_code_generation": bool(args.allow_code_generation),
        "citation_style": args.citation_style,
        "target_length": args.target_length,
        "novelty_mode": args.novelty_mode,
        "paper_format": args.paper_format,
        "include_supplement": bool(args.include_supplement),
        "include_repo_export": bool(args.include_repo_export),
        "human_review_gates": bool(args.human_review_gates),
        "auto": bool(args.auto),
    }


def _runtime_options(args: argparse.Namespace) -> dict[str, object]:
    options: dict[str, object] = {}
    if getattr(args, "galaxy_server", None):
        options["galaxy_server"] = args.galaxy_server
    if getattr(args, "count_matrix", None):
        options["count_matrix_path"] = args.count_matrix
    if getattr(args, "sample_sheet", None):
        options["sample_sheet_path"] = args.sample_sheet
    if getattr(args, "contrasts", None):
        options["contrasts"] = args.contrasts
    if getattr(args, "taxonomy_table", None):
        options["taxonomy_table_path"] = args.taxonomy_table
    if getattr(args, "assembly_fasta", None):
        options["assembly_fasta_path"] = args.assembly_fasta
    if getattr(args, "image_input", None):
        options["image_input_path"] = args.image_input
    if getattr(args, "galaxy_input", None):
        options["galaxy_inputs"] = list(args.galaxy_input)
    if getattr(args, "no_auto_data", False):
        options["no_auto_data"] = True
    if getattr(args, "data_accession", None):
        options["data_accessions"] = list(args.data_accession)
    if getattr(args, "data_url", None):
        options["data_urls"] = list(args.data_url)
    return options


def _maybe_show_and_confirm_preview(
    preview: dict[str, object],
    *,
    yes: bool,
    non_interactive: bool,
    json_mode: bool,
) -> None:
    if not json_mode:
        print(_format_run_preview(preview), end="")
    if yes or non_interactive or json_mode or not sys.stdin.isatty() or not bool(preview.get("confirm_required")):
        return
    response = input("Proceed? [Y/n] ").strip().lower()
    if response in {"n", "no"}:
        raise SystemExit(0)


def _format_run_preview(preview: dict[str, object]) -> str:
    plan = dict(preview.get("plan", {}) or {})
    will_run = ", ".join(str(item) for item in list(plan.get("will_run", []) or [])) or "none"
    galaxy_gated = ", ".join(
        f"{item.get('step')}: {item.get('blocker')}"
        for item in [dict(raw or {}) for raw in list(plan.get("galaxy_gated", []) or [])]
    ) or "none"
    blocked = ", ".join(
        f"{item.get('step')}: {item.get('reason')}"
        for item in [dict(raw or {}) for raw in list(plan.get("blocked", []) or [])]
    ) or "none"
    lines = [
        "Pre-run preview",
        f"Plan: will run [{will_run}] | Galaxy-gated [{galaxy_gated}] | Blocked [{blocked}]",
    ]
    clarifications = [str(item) for item in list(preview.get("clarifications", []) or []) if str(item).strip()]
    if clarifications:
        lines.append("Clarifications:")
        lines.extend(f"- {question}" for question in clarifications)
    return "\n".join(lines).rstrip() + "\n"


def _interactive_research_intent(topic: str, runtime_options: dict[str, object], *, non_interactive: bool = False) -> dict[str, object]:
    from bioagent.research.execution import build_intent_profile

    if non_interactive or not sys.stdin.isatty():
        if non_interactive:
            return {**dict(runtime_options), "clarification_source": "inferred_default"}
        return runtime_options
    profile = build_intent_profile(topic, runtime_options)
    if not profile.get("needs_followup"):
        return runtime_options

    updated = dict(runtime_options)
    raw_answers = updated.get("clarification_answers", {})
    answers: dict[str, str] = dict(raw_answers if isinstance(raw_answers, dict) else {})
    for raw_question in list(profile.get("questions", []) or []):
        question = str(raw_question).strip()
        if not question:
            continue
        lowered = question.lower()
        if not updated.get("work_mode") and any(term in lowered for term in ("kind of work", "research", "pipeline")):
            updated["work_mode"] = _prompt_choice(
                "What kind of work do you want? [research/pipeline/both] ",
                {"research": "research_only", "pipeline": "pipeline_only", "both": "research_and_pipeline"},
                default="both",
            )
            continue
        if str(updated.get("pipeline_mode", "auto")).strip().lower() == "auto" and "pipeline" in lowered:
            updated["pipeline_mode"] = _prompt_choice(
                "Should pipeline execution be forced, automatic, or skipped? [force/auto/skip] ",
                {"force": "always", "auto": "auto", "skip": "never"},
                default="auto",
            )
            continue
        response = input(f"{question} ").strip()
        if response:
            answers[question] = response
            if not updated.get("context") and any(term in lowered for term in ("main subject", "organism", "context")):
                updated["context"] = response
    if answers:
        updated["clarification_answers"] = answers
    return updated


def _prompt_choice(prompt: str, choices: dict[str, str], *, default: str) -> str:
    response = input(prompt).strip().lower()
    if not response:
        response = default
    return choices.get(response, choices[default])


def _paper_from_run(run_path: str, *, include_repo_export: bool) -> dict[str, object]:
    path = Path(run_path)
    run_dir = path.parent if path.name == "state.json" else path
    markdown = run_dir / "final_research_paper.md"
    validation_report = run_dir / "quality_checks" / "final_validation_report.md"
    packaged = package_repo_export(run_dir, include_repo_export=include_repo_export, commands_used=["bioagent paper-from-run"])
    return {
        "run_dir": str(run_dir),
        "markdown": str(markdown) if markdown.exists() else None,
        "validation_report": str(validation_report) if validation_report.exists() else None,
        **packaged,
    }


def _inspect_run(run_path: str) -> dict[str, object]:
    path = Path(run_path)
    run_dir = path.parent if path.name == "state.json" else path
    index_path = run_dir / "index.json"
    if index_path.exists():
        try:
            payload = json.loads(index_path.read_text(encoding="utf-8"))
            if isinstance(payload, dict):
                return _with_inspect_run_aliases(payload)
        except Exception:
            pass
    try:
        write_run_index(run_dir)
        payload = json.loads(index_path.read_text(encoding="utf-8"))
        if isinstance(payload, dict):
            return _with_inspect_run_aliases(payload)
    except Exception:
        return _with_inspect_run_aliases(build_run_index(run_dir))
    return _with_inspect_run_aliases(build_run_index(run_dir))


def _with_inspect_run_aliases(index: dict[str, object]) -> dict[str, object]:
    payload = dict(index)
    payload.setdefault("unblock_plan", list(payload.get("next_actions", []) or []))
    return payload


def _format_inspect_run_summary(index: dict[str, object]) -> str:
    status = dict(index.get("status", {}) or {})
    evidence = dict(index.get("evidence", {}) or {})
    artifacts = list(index.get("artifacts", []) or [])
    existing = sum(1 for item in artifacts if isinstance(item, dict) and item.get("exists"))
    blockers = [str(item) for item in list(index.get("blockers", []) or [])]
    next_actions = list(index.get("next_actions", []) or [])
    warnings = [str(item) for item in list(index.get("warnings", []) or [])]
    lines = [
        f"Run artifact index: {index.get('run_dir', '')}",
        f"Status: {status.get('current_status', 'unknown')}",
        f"Submission ready: {str(bool(status.get('submission_ready', False))).lower()}",
        f"Artifacts: {existing}/{len(artifacts)} existing",
        (
            "Evidence: "
            f"{int(evidence.get('sources') or 0)} sources, "
            f"{int(evidence.get('claims') or 0)} claims, "
            f"{int(evidence.get('citations') or 0)} citations"
        ),
    ]
    if blockers:
        lines.extend(["", "Blockers:"])
        lines.extend(f"- {item}" for item in blockers[:10])
    else:
        lines.extend(["", "Blockers: none"])
    if next_actions:
        lines.extend(["", "Next actions:"])
        for item in next_actions[:10]:
            payload = dict(item) if isinstance(item, dict) else {"value": item}
            order = payload.get("order")
            prefix = f"{order}. " if order is not None else "- "
            blocker = payload.get("blocker") or payload.get("check") or payload.get("value") or "next action"
            action = payload.get("fix_action") or payload.get("action") or payload.get("rerun_command") or ""
            lines.append(f"{prefix}{blocker}: {action}".rstrip())
    else:
        lines.extend(["", "Next actions: none"])
    if warnings:
        lines.extend(["", "Warnings:"])
        lines.extend(f"- {item}" for item in warnings[:10])
    index_html = Path(str(index.get("run_dir", ""))) / "index.html"
    if index_html.exists():
        lines.extend(["", f"HTML index: {index_html}"])
    return "\n".join(lines).rstrip() + "\n"


def _validate_run(run_path: str) -> dict[str, object]:
    path = Path(run_path)
    run_dir = path.parent if path.name == "state.json" else path
    return {
        "run_dir": str(run_dir),
        "validation_report": str(run_dir / "quality_checks" / "final_validation_report.md") if (run_dir / "quality_checks" / "final_validation_report.md").exists() else None,
        "paper_score": str(run_dir / "quality_checks" / "paper_score.json") if (run_dir / "quality_checks" / "paper_score.json").exists() else None,
        "unsupported_claims": str(run_dir / "quality_checks" / "unsupported_claims.json") if (run_dir / "quality_checks" / "unsupported_claims.json").exists() else None,
        "citation_errors": str(run_dir / "quality_checks" / "citation_errors.json") if (run_dir / "quality_checks" / "citation_errors.json").exists() else None,
        "reproducibility_check": str(run_dir / "quality_checks" / "reproducibility_check.json") if (run_dir / "quality_checks" / "reproducibility_check.json").exists() else None,
        "submission_readiness": str(run_dir / "quality_checks" / "submission_readiness.json") if (run_dir / "quality_checks" / "submission_readiness.json").exists() else None,
    }


def _verify_run(run_path: str) -> dict[str, object]:
    path = Path(run_path)
    run_dir = path.parent if path.name == "state.json" else path
    inputs = collect_inputs_from_run_dir(run_dir)
    plan = build_post_run_verification_plan(inputs)
    paths = write_post_run_verification_outputs(run_dir, plan)
    summary = _format_verify_run_summary(paths, plan)
    return {"run_dir": str(run_dir), "plan": plan, "artifacts": paths, "summary": summary}


def _format_verify_run_summary(paths: dict[str, str], plan: dict[str, object]) -> str:
    lines = [
        (
            f"Wrote {paths['plan_md']} ({plan['current_status']}; "
            f"{len(list(plan['feasible_next_checks']))} feasible, "
            f"{len(list(plan['blocked_checks']))} blocked checks)."
        )
    ]
    steps = list(plan.get("unblock_plan", []) or [])
    if steps:
        lines.extend(["", "Shortest path to unblock:"])
        for item in steps:
            payload = dict(item)
            lines.append(
                f"{int(payload.get('order') or 0)}. {payload.get('blocker', 'unknown')}: "
                f"{payload.get('fix_action', '')} Re-run: {payload.get('rerun_command', '')}"
            )
    return "\n".join(lines)


if __name__ == "__main__":
    main()
