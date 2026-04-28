from __future__ import annotations

import argparse
import json
import os
import sys

from bioagent.controller import AutonomousBioPipeline
from bioagent.models import to_jsonable
from bioagent.onboarding import doctor_report, initialize_workspace, quickstart_guide
from bioagent.tools.registry import build_tool_registry, configure_default_pipeline
from bioagent.datasets.blast import blast_dataset_status, bootstrap_blast_database, list_blast_databases
from bioagent.datasets.pfam import bootstrap_pfam, pfam_status


KNOWN_COMMANDS = {"run", "init", "doctor", "quickstart", "show-agent-manifest", "show-tools"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run and manage the local autonomous bioinformatics pipeline.")
    subparsers = parser.add_subparsers(dest="command")

    run_parser = subparsers.add_parser("run", help="Run a local analysis.")
    run_parser.add_argument("query", help="Gene symbol, accession, FASTA, or raw sequence.")
    _add_runtime_arguments(run_parser)
    run_parser.add_argument("--json", action="store_true", help="Print the final result as JSON.")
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

    init_parser = subparsers.add_parser("init", help="Create a starter config and local directories.")
    _add_runtime_arguments(init_parser, include_workflow=False)
    init_parser.add_argument("--force", action="store_true", help="Overwrite an existing config file.")

    doctor_parser = subparsers.add_parser("doctor", help="Validate the config, workflow, and local toolchain.")
    _add_runtime_arguments(doctor_parser)

    quickstart_parser = subparsers.add_parser("quickstart", help="Show the shortest path to a first successful run.")
    _add_runtime_arguments(quickstart_parser)

    manifest_parser = subparsers.add_parser("show-agent-manifest", help="Print the selected agent backend manifest.")
    _add_runtime_arguments(manifest_parser)

    tools_parser = subparsers.add_parser("show-tools", help="Print the registered tool manifest.")
    _add_runtime_arguments(tools_parser, include_agent=False, include_workflow=False)

    datasets_parser = subparsers.add_parser("datasets", help="Bootstrap and inspect local datasets (BLAST, Pfam).")
    datasets_sub = datasets_parser.add_subparsers(dest="dataset_command")

    blast_parser = datasets_sub.add_parser("blast", help="Manage local BLAST databases.")
    blast_parser.add_argument("--database", default=None, help="Database name (e.g., nt, nr).")
    blast_parser.add_argument("--install", action="store_true", help="Install/refresh the database using update_blastdb.pl when available.")
    blast_parser.add_argument("--update-blastdb", default=None, help="Path to update_blastdb.pl (optional).")
    blast_parser.add_argument("--no-decompress", action="store_true", help="Do not decompress archives (if supported).")
    _add_runtime_arguments(blast_parser, include_agent=False, include_workflow=False)

    pfam_parser = datasets_sub.add_parser("pfam", help="Manage Pfam-A HMM database for hmmscan.")
    pfam_parser.add_argument("--install", action="store_true", help="Download Pfam-A.hmm.gz and install to the configured path.")
    pfam_parser.add_argument("--url", default=None, help="Override Pfam-A.hmm.gz download URL.")
    pfam_parser.add_argument("--no-hmmpress", action="store_true", help="Skip hmmpress indexing step.")
    pfam_parser.add_argument("--hmmpress-bin", default="hmmpress", help="hmmpress binary name or path.")
    _add_runtime_arguments(pfam_parser, include_agent=False, include_workflow=False)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args(_normalize_argv(sys.argv[1:]))

    if args.command == "init":
        print(json.dumps(initialize_workspace(args.config, agent_name=args.agent, force=args.force), indent=2))
        return

    if args.command == "doctor":
        print(json.dumps(doctor_report(args.config, workflow_path=args.workflow), indent=2))
        return

    if args.command == "quickstart":
        print(json.dumps(quickstart_guide(args.config, agent_name=args.agent), indent=2))
        return

    if args.command == "datasets":
        _ensure_config_exists(args.config, getattr(args, "agent", "openclaw"))
        pipeline = AutonomousBioPipeline.from_config(args.config)
        settings = pipeline.settings
        if args.dataset_command == "blast":
            if not args.database:
                print(json.dumps({"databases": list_blast_databases(settings.blast.database_root)}, indent=2))
                return
            if args.install:
                result = bootstrap_blast_database(
                    settings.blast.database_root,
                    args.database,
                    update_blastdb_path=args.update_blastdb,
                    decompress=not bool(args.no_decompress),
                )
            else:
                result = blast_dataset_status(settings.blast.database_root, args.database)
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
        parser.error("datasets requires a subcommand (blast|pfam)")

    _ensure_config_exists(args.config, getattr(args, "agent", "openclaw"))
    pipeline = AutonomousBioPipeline.from_config(args.config)
    configure_default_pipeline(pipeline)

    if args.command == "show-tools":
        print(json.dumps(build_tool_registry(pipeline).manifest(), indent=2))
        return

    if args.command == "show-agent-manifest":
        print(json.dumps(pipeline.agent_manifest(args.agent, workflow_path=args.workflow), indent=2))
        return

    if args.command != "run":
        parser.error("a command is required")

    result = pipeline.agent_adapter(args.agent, workflow_path=args.workflow).run(
        args.query,
        resume_state_path=args.resume,
        resume_allow_input_mismatch=bool(args.resume_allow_input_mismatch),
        report_formats=[item.strip() for item in str(args.report_format).split(",") if item.strip()],
    )
    if args.json:
        print(json.dumps(to_jsonable(result), indent=2))
        return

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
            default="openclaw",
            help="Select which agent backend to use.",
        )
    if include_workflow:
        parser.add_argument("--workflow", default=None, help="Override the workflow YAML path for the selected agent.")


def _normalize_argv(argv: list[str]) -> list[str]:
    if not argv:
        return ["quickstart"]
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


def _ensure_config_exists(config_path: str, agent_name: str) -> None:
    if config_path and not os.path.exists(config_path):
        initialize_workspace(config_path, agent_name=agent_name, force=False)


if __name__ == "__main__":
    main()
