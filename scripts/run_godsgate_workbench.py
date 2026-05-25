#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


REPO = Path(__file__).resolve().parents[1]
OUTPUTS = REPO / "outputs"


CASES: list[dict[str, Any]] = [
    {
        "case_id": "01",
        "slug": "coronavirus-accessory",
        "question": "Can conserved coronavirus accessory proteins be distinguished from lineage-specific ones by combining NCBI sequence retrieval, BLAST similarity, multiple alignment, domain annotation, and functional summarization?",
        "commands": [["research-paper", "--online-first", "--work-mode", "research_and_pipeline", "--pipeline-mode", "always", "--research-mode", "always"]],
    },
    {
        "case_id": "02",
        "slug": "tp53-human",
        "question": "For human TP53, retrieve canonical protein and gene evidence from online databases, summarize conserved domains, identify close homologs with BLAST, and produce a reproducible evidence-backed research report.",
        "commands": [["run", "TP53 [Homo sapiens]"], ["research-paper", "--context", "Homo sapiens TP53 canonical protein/gene evidence", "--online-first", "--work-mode", "research_and_pipeline", "--pipeline-mode", "always", "--research-mode", "always"]],
    },
    {
        "case_id": "03",
        "slug": "sars2-spike",
        "question": "Given the SARS-CoV-2 spike protein sequence, identify related coronavirus spike proteins using BLAST, align the top homologs, annotate domains, and summarize functional conservation.",
        "commands": [["run", "YP_009724390.1"], ["research-paper", "--context", "Use SARS-CoV-2 spike RefSeq accession YP_009724390.1 as the query sequence.", "--online-first", "--work-mode", "research_and_pipeline", "--pipeline-mode", "always", "--research-mode", "always"]],
    },
    {
        "case_id": "04",
        "slug": "brca1-orthologs",
        "question": "Compare BRCA1 ortholog evidence across human, mouse, and zebrafish using online gene/protein databases, literature retrieval, and sequence similarity evidence.",
        "commands": [["run", "BRCA1 [Homo sapiens]"], ["run", "Brca1 [Mus musculus]"], ["run", "brca1 [Danio rerio]"], ["research-paper", "--online-first", "--work-mode", "research_and_pipeline", "--pipeline-mode", "always", "--research-mode", "always"]],
    },
    {
        "case_id": "05",
        "slug": "bulk-rnaseq",
        "question": "Using a small public RNA-seq count matrix or built-in example data, run the differential-expression workflow, summarize quality control, identify top differentially expressed genes, and generate a publication-style report.",
        "commands": [["research-paper", "--online-first", "--work-mode", "research_and_pipeline", "--pipeline-mode", "always", "--research-mode", "always"]],
    },
    {
        "case_id": "06",
        "slug": "ace2-host-range",
        "question": "Find literature and database evidence for whether ACE2 variation affects coronavirus host range, prioritizing resolved online sources over placeholder sources, and produce a cited research paper.",
        "commands": [["research-paper", "--online-first", "--work-mode", "research_only", "--pipeline-mode", "never", "--research-mode", "always"]],
    },
    {
        "case_id": "07",
        "slug": "egfr-domain-vs-seq",
        "question": "Retrieve Pfam/CDD/InterPro-style domain evidence for EGFR, compare it against sequence-based similarity evidence, and explain any conflicts or missing annotations.",
        "commands": [["run", "EGFR [Homo sapiens]"], ["research-paper", "--context", "Homo sapiens EGFR domain evidence and sequence similarity evidence.", "--online-first", "--work-mode", "research_and_pipeline", "--pipeline-mode", "always", "--research-mode", "always"]],
    },
    {
        "case_id": "08",
        "slug": "influenza-ha",
        "question": "For influenza hemagglutinin, retrieve sequence evidence, run similarity search and alignment, identify conserved regions, and summarize functional implications.",
        "commands": [["run", "YP_009118626.1"], ["research-paper", "--context", "Use influenza A hemagglutinin RefSeq accession YP_009118626.1 as the query sequence.", "--online-first", "--work-mode", "research_and_pipeline", "--pipeline-mode", "always", "--research-mode", "always"]],
    },
]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the Godsgate regression workbench and archive outputs.")
    parser.add_argument("--output-root", required=True, help="Folder where case folders and summaries will be written.")
    parser.add_argument("--smoke", action="store_true", help="Exercise the runner without launching expensive Godsgate workflows.")
    args = parser.parse_args(argv)

    output_root = Path(args.output_root).resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    selected_cases = CASES[:2] if args.smoke else CASES
    results = [_run_case(output_root, case, smoke=bool(args.smoke)) for case in selected_cases]
    (output_root / "batch_results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    (output_root / "WORKBENCH_SUMMARY.md").write_text(_render_summary(results), encoding="utf-8")
    print(str(output_root))
    return 0


def _run_case(output_root: Path, case: dict[str, Any], *, smoke: bool) -> dict[str, Any]:
    case_dir = output_root / f"{case['case_id']}-{case['slug']}"
    case_dir.mkdir(parents=True, exist_ok=True)
    (case_dir / "question.txt").write_text(str(case["question"]) + "\n", encoding="utf-8")
    commands: list[dict[str, Any]] = []
    archives: list[str] = []
    if smoke:
        commands.append({"label": "smoke", "argv": [], "exit_code": 0, "skipped": True})
    else:
        for index, spec in enumerate(list(case["commands"])):
            command = _build_command(_prepare_command_spec(case_dir, case, spec), str(case["question"]))
            result = _run_command(case_dir, f"command_{index + 1}", command)
            commands.append(result)
            if result.get("selected_output_dir_name"):
                archive = _archive_output(case_dir, str(result["selected_output_dir_name"]))
                if archive:
                    archives.append(archive)
    completed = all(int(command.get("exit_code", 1)) == 0 for command in commands)
    case_result = {
        "case_id": case["case_id"],
        "slug": case["slug"],
        "question": case["question"],
        "case_dir": str(case_dir),
        "completed": completed,
        "commands": commands,
        "archives": archives,
        "submission_ready_overall": _submission_ready(archives),
        "observed_failures": _observed_failures(commands, archives),
    }
    (case_dir / "case_result.json").write_text(json.dumps(case_result, indent=2), encoding="utf-8")
    return case_result


def _prepare_command_spec(case_dir: Path, case: dict[str, Any], spec: list[str]) -> list[str]:
    if str(case.get("slug")) != "bulk-rnaseq" or spec[0] != "research-paper" or "--count-matrix" in spec:
        return list(spec)
    input_dir = case_dir / "inputs"
    input_dir.mkdir(parents=True, exist_ok=True)
    count_matrix = input_dir / "bulk_rnaseq_counts.tsv"
    sample_sheet = input_dir / "bulk_rnaseq_samples.tsv"
    count_matrix.write_text(
        "gene_id\tcontrol_1\tcontrol_2\tstress_1\tstress_2\n"
        "GeneA\t10\t12\t30\t28\n"
        "GeneB\t40\t42\t8\t10\n"
        "GeneC\t18\t20\t21\t19\n",
        encoding="utf-8",
    )
    sample_sheet.write_text(
        "sample_id\tcondition\n"
        "control_1\tcontrol\n"
        "control_2\tcontrol\n"
        "stress_1\tstress\n"
        "stress_2\tstress\n",
        encoding="utf-8",
    )
    return [*spec, "--count-matrix", str(count_matrix), "--sample-sheet", str(sample_sheet), "--contrasts", "stress:control"]


def _build_command(spec: list[str], question: str) -> list[str]:
    command = [sys.executable, "-m", "bioagent.cli", spec[0], "--config", "configs/system.toml"]
    if spec[0] == "research-paper":
        command.extend(["--workflow", "configs/hermes_research_paper_workflow.yaml", "--paper-format", "md,html,docx", "--include-supplement", "--auto"])
        command.extend(spec[1:])
        command.append(question)
    else:
        command.extend(["--report-format", "md,json,html"])
        command.extend(spec[1:])
    return command


def _run_command(case_dir: Path, label: str, argv: list[str]) -> dict[str, Any]:
    command_dir = case_dir / "commands" / label
    command_dir.mkdir(parents=True, exist_ok=True)
    before = _output_dirs()
    started = datetime.now(UTC).isoformat()
    proc = subprocess.run(argv, cwd=REPO, env=os.environ.copy(), capture_output=True, text=True)
    finished = datetime.now(UTC).isoformat()
    (command_dir / "command.json").write_text(json.dumps(argv, indent=2), encoding="utf-8")
    (command_dir / "stdout.txt").write_text(proc.stdout, encoding="utf-8")
    (command_dir / "stderr.txt").write_text(proc.stderr, encoding="utf-8")
    created = sorted(_output_dirs() - before)
    selected = _newest_output(created)
    result = {
        "label": label,
        "argv": argv,
        "exit_code": proc.returncode,
        "started_at_utc": started,
        "finished_at_utc": finished,
        "stdout_path": str(command_dir / "stdout.txt"),
        "stderr_path": str(command_dir / "stderr.txt"),
        "created_output_dirs": created,
        "selected_output_dir_name": selected,
    }
    (command_dir / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def _output_dirs() -> set[str]:
    if not OUTPUTS.exists():
        return set()
    return {path.name for path in OUTPUTS.iterdir() if path.is_dir()}


def _newest_output(names: list[str]) -> str | None:
    paths = [OUTPUTS / name for name in names if (OUTPUTS / name).is_dir()]
    if not paths:
        return None
    paths.sort(key=lambda path: path.stat().st_mtime, reverse=True)
    return paths[0].name


def _archive_output(case_dir: Path, run_name: str) -> str | None:
    source = OUTPUTS / run_name
    if not source.is_dir():
        return None
    archive_root = case_dir / "archived_outputs"
    archive_root.mkdir(parents=True, exist_ok=True)
    destination = archive_root / run_name
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(source, destination)
    return str(destination)


def _submission_ready(archives: list[str]) -> bool:
    readiness_values: list[bool] = []
    for archive in archives:
        path = Path(archive) / "quality_checks" / "submission_readiness.json"
        if not path.exists():
            continue
        try:
            readiness_values.append(bool(json.loads(path.read_text(encoding="utf-8")).get("submission_ready")))
        except Exception:
            readiness_values.append(False)
    return bool(readiness_values and all(readiness_values))


def _observed_failures(commands: list[dict[str, Any]], archives: list[str]) -> list[str]:
    failures = [f"{command['label']} exit_code={command['exit_code']}" for command in commands if int(command.get("exit_code", 1)) != 0]
    for archive in archives:
        readiness = Path(archive) / "quality_checks" / "submission_readiness.json"
        if readiness.exists():
            try:
                data = json.loads(readiness.read_text(encoding="utf-8"))
            except Exception:
                data = {}
            if data.get("blocking_checks"):
                failures.append(f"{Path(archive).name} blocking_checks={','.join(data['blocking_checks'])}")
    return failures


def _render_summary(results: list[dict[str, Any]]) -> str:
    lines = [
        "# WORKBENCH SUMMARY",
        "",
        f"Generated: {datetime.now(UTC).isoformat()}",
        f"Repo: {REPO}",
        "",
        "| Run | Question | Completed | Submission-ready | Failures |",
        "|---|---|---|---|---|",
    ]
    for result in results:
        question = re.sub(r"\s+", " ", str(result["question"]))[:80]
        failures = "; ".join(result.get("observed_failures") or []) or "none recorded"
        lines.append(
            f"| {result['case_id']} | {question} | {'yes' if result['completed'] else 'no'} | "
            f"{'yes' if result['submission_ready_overall'] else 'no'} | {failures} |"
        )
    lines.extend(["", "## Issues to Fix", "", "- Review non-ready runs and command logs in each case folder."])
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    raise SystemExit(main())
