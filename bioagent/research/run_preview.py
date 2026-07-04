from __future__ import annotations

from typing import Any

from bioagent.config import Settings
from bioagent.research.execution import build_capability_status, build_intent_profile, decide_execution_mode
from bioagent.research.planning import build_research_plan

try:
    from bioagent.galaxy_capabilities.matrix import build_capability_matrix
except ImportError:  # pragma: no cover - supports staggered feature rollout
    build_capability_matrix = None  # type: ignore[assignment]

try:
    from bioagent.pipeline.input_parser import needs_organism_disambiguation
except ImportError:  # pragma: no cover - supports staggered feature rollout
    needs_organism_disambiguation = None  # type: ignore[assignment]


INTENT_KEYS = (
    "work_mode",
    "pipeline_mode",
    "primary_output",
    "subject_type",
    "scientific_goal",
    "organism_or_context",
)


def build_run_preview(
    topic: str,
    runtime_options: dict[str, object] | None,
    settings: Settings,
) -> dict[str, object]:
    """Build a read-only pre-run preview without executing or writing run artifacts."""

    options = dict(runtime_options or {})
    try:
        profile = dict(build_intent_profile(topic, options) or {})
    except Exception as exc:
        profile = _fallback_profile(topic, error=exc)

    capability = _safe_capability_status(settings)
    try:
        research_plan = build_research_plan(topic)
        decision = dict(decide_execution_mode(topic, research_plan, settings, runtime_options=options) or {})
    except Exception as exc:
        decision = {
            "execution_mode": "blocked",
            "branch": "blocked",
            "blocking_issues": [f"{exc.__class__.__name__}: {exc}"],
        }

    clarifications = _clarifications(topic, profile)
    preview_plan = _preview_plan(profile, decision, capability)
    return {
        "intent": {key: profile.get(key) for key in INTENT_KEYS},
        "clarifications": clarifications,
        "plan": preview_plan,
        "capability": capability,
        "confirm_required": bool(clarifications or preview_plan["galaxy_gated"] or preview_plan["blocked"]),
    }


def _safe_capability_status(settings: Settings) -> dict[str, object]:
    try:
        capability = dict(build_capability_status(settings) or {})
    except Exception as exc:
        capability = {"capability_status": {"configured": False, "ready": False, "blocker": f"{exc.__class__.__name__}: {exc}"}}
    matrix_builder = build_capability_matrix
    if matrix_builder is not None:
        try:
            capability["matrix"] = matrix_builder(settings)
        except Exception:
            pass
    return capability


def _clarifications(topic: str, profile: dict[str, object]) -> list[str]:
    questions = [str(question) for question in list(profile.get("questions", []) or []) if str(question).strip()]
    if bool(profile.get("needs_followup")):
        clarifications = list(questions)
    else:
        clarifications = []
    if needs_organism_disambiguation is not None:
        try:
            if needs_organism_disambiguation(topic):
                organism_question = "Which organism should this gene symbol use? For example: TP53 [Homo sapiens]."
                if organism_question not in clarifications:
                    clarifications.append(organism_question)
        except Exception:
            pass
    return clarifications


def _preview_plan(
    profile: dict[str, object],
    decision: dict[str, object],
    capability: dict[str, object],
) -> dict[str, object]:
    execution_mode = str(decision.get("execution_mode") or "blocked")
    will_run: list[str] = []
    galaxy_gated: list[dict[str, str]] = []
    blocked: list[dict[str, str]] = []

    if str(profile.get("work_mode") or "") != "pipeline_only":
        will_run.append("literature retrieval")

    if execution_mode == "local_pipeline":
        will_run.extend(_ready_local_steps(capability))
    elif execution_mode == "galaxy_pipeline":
        galaxy = dict(capability.get("galaxy", {}) or {})
        if bool(galaxy.get("authenticated")):
            will_run.append("Galaxy execution")
        else:
            galaxy_gated.append({"step": "Galaxy execution", "blocker": str(galaxy.get("blocker") or "auth_required")})
    elif str(decision.get("branch") or "") == "sequence_pipeline_galaxy":
        galaxy = dict(capability.get("galaxy", {}) or {})
        if not bool(galaxy.get("authenticated")):
            galaxy_gated.append({"step": "Galaxy execution", "blocker": str(galaxy.get("blocker") or "auth_required")})

    if execution_mode == "blocked":
        reasons = list(decision.get("blocking_issues", []) or decision.get("required_prerequisites", []) or [])
        if not reasons:
            reasons = [str(decision.get("reason") or "execution_blocked")]
        blocked = [{"step": _blocked_step(str(reason)), "reason": str(reason)} for reason in reasons]

    return {
        "execution_mode": execution_mode,
        "will_run": _dedupe(will_run),
        "galaxy_gated": galaxy_gated,
        "blocked": blocked,
    }


def _ready_local_steps(capability: dict[str, object]) -> list[str]:
    steps: list[str] = []
    blast_ready = any(
        bool(dict(capability.get(key, {}) or {}).get("ready"))
        for key in ("blast_nt", "blast_nr", "remote_blast")
    )
    if blast_ready:
        steps.append("homology search")
    if bool(dict(capability.get("alignment", {}) or {}).get("ready")):
        steps.append("alignment")
    if bool(dict(capability.get("pfam", {}) or {}).get("ready")):
        steps.append("domain annotation")
    return steps


def _blocked_step(reason: str) -> str:
    lowered = reason.lower()
    if "galaxy" in lowered:
        return "Galaxy execution"
    if "sequence" in lowered or "accession" in lowered or "input" in lowered:
        return "Pipeline input"
    if "blast" in lowered or "pfam" in lowered or "alignment" in lowered:
        return "Local pipeline"
    return "Execution"


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    deduped: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            deduped.append(value)
    return deduped


def _fallback_profile(topic: str, *, error: Exception) -> dict[str, object]:
    return {
        "work_mode": "research_and_pipeline",
        "pipeline_mode": "auto",
        "primary_output": "undecided",
        "subject_type": "free_text",
        "scientific_goal": "general_genomics",
        "organism_or_context": None,
        "needs_followup": True,
        "questions": [f"Intent could not be inferred for '{topic}': {error}"],
    }
