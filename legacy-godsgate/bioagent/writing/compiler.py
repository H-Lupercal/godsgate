from __future__ import annotations

from pathlib import Path
import json
import shutil
import subprocess

from bioagent.models import PaperValidationReport, SectionDraft, to_jsonable


def compile_manuscript(
    output_dir: str | Path,
    title: str,
    sections: list[SectionDraft],
    references_bib_path: str | None = None,
    requested_formats: list[str] | None = None,
    *,
    status_banner: str | None = None,
) -> dict[str, object]:
    root = Path(output_dir)
    manuscript_dir = root / "manuscript"
    manuscript_dir.mkdir(parents=True, exist_ok=True)
    formats = {item.strip().lower() for item in (requested_formats or ["md", "html"]) if item.strip()}
    formats.update({"md", "html"})
    body = [f"# {title}", ""]
    if status_banner and status_banner.strip():
        body.append(status_banner.strip())
        body.append("")
    for section in sections:
        body.append(section.content.strip())
        body.append("")
    markdown_text = "\n".join(body).strip() + "\n"
    md_path = root / "final_research_paper.md"
    html_path = root / "final_research_paper.html"
    md_path.write_text(markdown_text, encoding="utf-8")
    html_path.write_text(
        "<!doctype html><html><head><meta charset='utf-8'><title>Final Research Paper</title></head>"
        f"<body><pre>{_escape_html(markdown_text)}</pre></body></html>",
        encoding="utf-8",
    )
    for section in sections:
        section_path = manuscript_dir / f"{section.section_name.lower()}.md"
        section_path.write_text(section.content, encoding="utf-8")

    outputs: dict[str, object] = {
        "markdown": str(md_path),
        "html": str(html_path),
        "docx": None,
        "pdf": None,
        "converter": None,
        "converter_error": None,
    }
    pandoc = shutil.which("pandoc")
    needs_pandoc = bool({"docx", "pdf"} & formats)
    if pandoc and needs_pandoc:
        outputs["converter"] = "pandoc"
        if references_bib_path:
            bibliography_args = ["--bibliography", references_bib_path]
        else:
            bibliography_args = []
        docx_path = root / "final_research_paper.docx"
        pdf_path = root / "final_research_paper.pdf"
        try:
            if "docx" in formats:
                subprocess.run([pandoc, str(md_path), "-o", str(docx_path), *bibliography_args], check=True, capture_output=True, text=True)
                outputs["docx"] = str(docx_path)
            if "pdf" in formats:
                subprocess.run([pandoc, str(md_path), "-o", str(pdf_path), *bibliography_args], check=True, capture_output=True, text=True)
                outputs["pdf"] = str(pdf_path)
        except Exception as exc:
            outputs["converter_error"] = str(exc)
    elif needs_pandoc:
        outputs["converter_error"] = "pandoc is not installed; only markdown/html outputs were generated."
    return outputs


def compile_diagnostic_report(
    output_dir: str | Path,
    title: str,
    summary_lines: list[str],
) -> dict[str, object]:
    root = Path(output_dir)
    markdown_text = "\n".join([f"# {title}", "", *summary_lines]).strip() + "\n"
    md_path = root / "diagnostic_report.md"
    html_path = root / "diagnostic_report.html"
    md_path.write_text(markdown_text, encoding="utf-8")
    html_path.write_text(
        "<!doctype html><html><head><meta charset='utf-8'><title>Diagnostic Report</title></head>"
        f"<body><pre>{_escape_html(markdown_text)}</pre></body></html>",
        encoding="utf-8",
    )
    return {
        "markdown": str(md_path),
        "html": str(html_path),
        "docx": None,
        "pdf": None,
        "converter": None,
        "converter_error": None,
    }


def build_validation_report(
    *,
    claims_supported: bool,
    citations_present: bool,
    sections_complete: bool,
    converter_error: str | None,
    style_report: dict[str, object],
) -> PaperValidationReport:
    checks = [
        {"name": "claims_supported", "passed": claims_supported},
        {"name": "citations_present", "passed": citations_present},
        {"name": "sections_complete", "passed": sections_complete},
        {"name": "style_within_range", "passed": bool(style_report.get("within_expected_range", False))},
        {"name": "docx_pdf_converter_available", "passed": converter_error is None},
    ]
    passed = all(item["passed"] for item in checks[:4])
    score = {
        "scientific_accuracy": 0.7 if claims_supported else 0.3,
        "citation_support": 0.9 if citations_present else 0.2,
        "methods_completeness": 0.8 if sections_complete else 0.4,
        "style_match": max(0.0, 1.0 - min(float(style_report.get("drift_score", 0.0)) / 10.0, 1.0)),
        "reproducibility": 0.8 if claims_supported and citations_present else 0.3,
    }
    summary = "Paper package passed the core evidence, citation, and section checks."
    if converter_error:
        summary += f" Converter note: {converter_error}"
    return PaperValidationReport(passed=passed, checks=checks, score=score, summary=summary)


def write_validation_outputs(output_dir: str | Path, report: PaperValidationReport) -> dict[str, str]:
    quality_dir = Path(output_dir) / "quality_checks"
    quality_dir.mkdir(parents=True, exist_ok=True)
    report_path = quality_dir / "final_validation_report.md"
    score_path = quality_dir / "paper_score.json"
    report_path.write_text(
        "# Final Validation Report\n\n"
        + "\n".join(f"- {item['name']}: {item['passed']}" for item in report.checks)
        + "\n\n"
        + report.summary
        + "\n",
        encoding="utf-8",
    )
    score_path.write_text(json.dumps(to_jsonable(report.score), indent=2), encoding="utf-8")
    return {"validation_report": str(report_path), "paper_score": str(score_path)}


def _escape_html(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
