from __future__ import annotations

from pathlib import Path
import json

from bioagent.config import Settings
from bioagent.integrations.blast import inspect_blast_database
from bioagent.models import ResearchPlan
from bioagent.pipeline.input_parser import parse_input


def decide_execution_mode(topic: str, plan: ResearchPlan, settings: Settings) -> dict[str, object]:
    normalized = " ".join(topic.split())
    lowered = normalized.lower()
    try:
        parsed = parse_input(normalized)
    except Exception:
        parsed = None

    evidence_review_terms = ("review", "survey", "literature", "evidence synthesis", "meta-analysis")
    if any(term in lowered for term in evidence_review_terms):
        return {
            "execution_mode": "literature_only",
            "needs_pipeline": False,
            "route": "literature_only",
            "reason": "The request is framed as a literature or evidence review.",
            "blocking_issues": [],
        }

    if parsed is not None and (parsed.sequence is not None or parsed.kind.value == "accession"):
        blocking = _pipeline_blockers(settings)
        route = "galaxy_pipeline" if settings.galaxy.enabled and settings.galaxy.api_key.strip() else "local_pipeline"
        if route == "local_pipeline" and blocking:
            return {
                "execution_mode": "blocked",
                "needs_pipeline": True,
                "route": route,
                "reason": "Sequence-like input requires real analysis, but local prerequisites are missing.",
                "blocking_issues": blocking,
            }
        return {
            "execution_mode": route,
            "needs_pipeline": True,
            "route": route,
            "reason": "Sequence-like input requires computational analysis.",
            "blocking_issues": [],
        }

    computational_terms = ("sequence", "protein", "gene", "accession", "motif", "domain", "ortholog", "alignment", "blast", "lncrna", "transcript")
    if parsed is not None and parsed.kind.value == "free_text":
        return {
            "execution_mode": "literature_only",
            "needs_pipeline": False,
            "route": "literature_only",
            "reason": "The request is natural language rather than a sequence-oriented pipeline input.",
            "blocking_issues": [],
        }

    if any(term in lowered for term in computational_terms):
        route = "galaxy_pipeline" if settings.galaxy.enabled and settings.galaxy.api_key.strip() else "local_pipeline"
        blocking = _pipeline_blockers(settings) if route == "local_pipeline" else []
        mode = route if not blocking else "blocked"
        return {
            "execution_mode": mode,
            "needs_pipeline": True,
            "route": route,
            "reason": "The request is computationally oriented and should not stop at literature scaffolding.",
            "blocking_issues": blocking,
        }

    return {
        "execution_mode": "literature_only",
        "needs_pipeline": False,
        "route": "literature_only",
        "reason": "No sequence-like or computational trigger was detected.",
        "blocking_issues": [],
    }


def build_capability_status(settings: Settings) -> dict[str, object]:
    from bioagent.agent.hermes_inference import HermesInferenceClient

    blast_root = Path(settings.blast.database_root)
    pfam_path = Path(settings.domains.pfam_database)
    hermes_probe = HermesInferenceClient(settings.hermes).readiness_probe()
    nt_ready = _blast_db_present(blast_root, settings.blast.nt_database)
    nr_ready = _blast_db_present(blast_root, settings.blast.nr_database)
    nt_metadata = inspect_blast_database(str(blast_root), settings.blast.nt_database) if nt_ready else None
    nr_metadata = inspect_blast_database(str(blast_root), settings.blast.nr_database) if nr_ready else None
    statuses = {
        "blast_nt": {
            "configured": settings.blast.enabled,
            "ready": bool(nt_metadata.get("query_ready")) if nt_metadata else nt_ready,
            "database": settings.blast.nt_database,
            "metadata": _blast_metadata_payload(nt_metadata, nt_ready),
        },
        "blast_nr": {
            "configured": settings.blast.enabled,
            "ready": bool(nr_metadata.get("query_ready")) if nr_metadata else nr_ready,
            "database": settings.blast.nr_database,
            "metadata": _blast_metadata_payload(nr_metadata, nr_ready),
        },
        "pfam": {"configured": settings.domains.enabled, "ready": pfam_path.exists()},
        "alignment": {"configured": settings.alignment.enabled, "ready": settings.alignment.enabled},
        "hermes_inference": {"configured": settings.hermes.enabled, "ready": bool(hermes_probe.get("ok"))},
        "galaxy": {"configured": settings.galaxy.enabled, "ready": bool(settings.galaxy.api_key.strip())},
    }
    return statuses


def write_execution_artifacts(
    output_dir: str | Path,
    *,
    execution_decision: dict[str, object],
    capability_status: dict[str, object],
    galaxy_jobs: list[dict[str, object]] | None = None,
) -> dict[str, str]:
    analysis_dir = Path(output_dir) / "analysis"
    analysis_dir.mkdir(parents=True, exist_ok=True)
    environment_dir = Path(output_dir) / "environment"
    environment_dir.mkdir(parents=True, exist_ok=True)

    decisions_path = analysis_dir / "workflow_decisions.json"
    summary_path = analysis_dir / "execution_summary.json"
    galaxy_jobs_path = analysis_dir / "galaxy_jobs.json"
    capability_path = environment_dir / "capability_status.json"

    decisions_path.write_text(json.dumps(execution_decision, indent=2), encoding="utf-8")
    summary_path.write_text(
        json.dumps(
            {
                "execution_mode": execution_decision.get("execution_mode"),
                "route": execution_decision.get("route"),
                "needs_pipeline": execution_decision.get("needs_pipeline"),
                "blocking_issues": execution_decision.get("blocking_issues", []),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    galaxy_jobs_path.write_text(json.dumps(galaxy_jobs or [], indent=2), encoding="utf-8")
    capability_path.write_text(json.dumps(capability_status, indent=2), encoding="utf-8")
    return {
        "workflow_decisions": str(decisions_path),
        "execution_summary": str(summary_path),
        "galaxy_jobs": str(galaxy_jobs_path),
        "capability_status": str(capability_path),
    }


def _pipeline_blockers(settings: Settings) -> list[str]:
    blockers: list[str] = []
    blast_root = Path(settings.blast.database_root)
    if settings.blast.enabled and not _blast_db_present(blast_root, settings.blast.nt_database):
        blockers.append(f"missing BLAST database: {settings.blast.nt_database}")
    if settings.blast.enabled and not _blast_db_present(blast_root, settings.blast.nr_database):
        blockers.append(f"missing BLAST database: {settings.blast.nr_database}")
    if settings.domains.enabled and not Path(settings.domains.pfam_database).exists():
        blockers.append("missing Pfam-A.hmm")
    return blockers


def _blast_db_present(root: Path, db_name: str) -> bool:
    suffixes = [".nhr", ".nin", ".nsq", ".phr", ".pin", ".psq", ".nal", ".pal"]
    base = root / db_name
    return any(base.with_suffix(suffix).exists() for suffix in suffixes)


def _blast_metadata_payload(metadata: dict[str, object] | None, present: bool) -> dict[str, object]:
    payload = dict(metadata or {})
    payload.setdefault("query_ready", present)
    payload.setdefault("scientific_quality", "unknown")
    payload.setdefault("sequence_count", None)
    payload.setdefault("total_bases_or_residues", payload.get("residue_count"))
    payload.setdefault("looks_like_smoke_test", False)
    payload.setdefault("is_tiny", False)
    return payload
