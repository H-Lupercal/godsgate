from __future__ import annotations

from pathlib import Path
import json
import re


def extract_style_profile(reference_paper: str | Path) -> dict[str, object]:
    reference_path = Path(reference_paper)
    if not reference_path.is_file():
        return _neutral_style_profile(reference_path, fallback_reason="missing_style_reference")
    text = reference_path.read_text(encoding="utf-8")
    paragraphs = [item.strip() for item in text.split("\n\n") if item.strip()]
    sentences = re.split(r"(?<=[.!?])\s+", text.replace("\n", " ").strip())
    sentences = [item for item in sentences if item]
    avg_sentence_length = round(sum(len(item.split()) for item in sentences) / max(len(sentences), 1), 2)
    avg_paragraph_length = round(sum(len(item.split()) for item in paragraphs) / max(len(paragraphs), 1), 2)
    headings = [line.strip() for line in text.splitlines() if re.match(r"^\d+(?:\.\d+)?\s", line.strip())]
    return {
        "reference_path": str(reference_path),
        "sentence_length": avg_sentence_length,
        "paragraph_length": avg_paragraph_length,
        "tone": "measured, specific, manuscript-focused",
        "caution_level": "high",
        "novelty_style": "state gap first, then narrow novelty claim",
        "limitations_style": "explicit and non-defensive",
        "citation_density": "moderate",
        "section_structure": headings[:12],
    }


def _neutral_style_profile(reference_path: Path, *, fallback_reason: str) -> dict[str, object]:
    return {
        "reference_path": str(reference_path),
        "sentence_length": 18.0,
        "paragraph_length": 85.0,
        "tone": "measured, specific, manuscript-focused",
        "caution_level": "high",
        "novelty_style": "state evidence first, then narrow interpretation",
        "limitations_style": "explicit and non-defensive",
        "citation_density": "moderate",
        "section_structure": ["Introduction", "Methods", "Results", "Discussion"],
        "fallback_reason": fallback_reason,
    }


def apply_style_profile(draft: str, style_profile: dict[str, object]) -> str:
    tone = str(style_profile.get("tone", "measured"))
    intro = (
        f"<!-- style: {tone}; avg_sentence_words={style_profile.get('sentence_length')}; "
        f"avg_paragraph_words={style_profile.get('paragraph_length')} -->\n"
    )
    return intro + draft.strip() + "\n"


def check_style_drift(draft: str, style_profile: dict[str, object], *, max_drift: float | None = None) -> dict[str, object]:
    sentences = [item for item in re.split(r"(?<=[.!?])\s+", draft.replace("\n", " ")) if item]
    avg_sentence_length = round(sum(len(item.split()) for item in sentences) / max(len(sentences), 1), 2)
    target = float(style_profile.get("sentence_length", avg_sentence_length))
    drift = round(abs(avg_sentence_length - target), 2)
    threshold = float(max_drift if max_drift is not None else style_profile.get("max_drift", 8.0))
    return {
        "target_sentence_length": target,
        "observed_sentence_length": avg_sentence_length,
        "drift_score": drift,
        "within_expected_range": drift <= threshold,
        "max_drift": threshold,
    }


def write_style_profile(output_dir: str | Path, style_profile: dict[str, object], drift_report: dict[str, object] | None = None) -> dict[str, str]:
    style_dir = Path(output_dir) / "style"
    style_dir.mkdir(parents=True, exist_ok=True)
    profile_path = style_dir / "final_research_paper_style.json"
    profile_path.write_text(json.dumps(style_profile, indent=2), encoding="utf-8")
    paths = {"style_profile": str(profile_path)}
    if drift_report is not None:
        report_path = style_dir / "style_check_report.md"
        report_path.write_text(
            "# Style Check Report\n\n"
            f"- Target average sentence length: {drift_report['target_sentence_length']}\n"
            f"- Observed average sentence length: {drift_report['observed_sentence_length']}\n"
            f"- Drift score: {drift_report['drift_score']}\n"
            f"- Max drift: {drift_report.get('max_drift', 8.0)}\n"
            f"- Within expected range: {drift_report['within_expected_range']}\n",
            encoding="utf-8",
        )
        paths["style_report"] = str(report_path)
    return paths
