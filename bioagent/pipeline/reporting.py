from __future__ import annotations

from pathlib import Path
import json
import html

from bioagent.models import AlignmentSummary, DomainAnnotation, FunctionHypothesis, PipelineState, SequenceRecord, to_jsonable


def write_report(
    state: PipelineState,
    record: SequenceRecord,
    preprocessing: dict[str, object],
    homology: dict[str, object],
    analysis: dict[str, object],
    domains: list[DomainAnnotation],
    inference: FunctionHypothesis,
    alignment: AlignmentSummary | None = None,
    formats: list[str] | None = None,
) -> dict[str, str]:
    output_dir = Path(state.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    report_payload = {
        "sequence_record": to_jsonable(record),
        "preprocessing": to_jsonable(preprocessing),
        "homology": to_jsonable(homology),
        "analysis": to_jsonable(analysis),
        "domains": to_jsonable(domains),
        "alignment": to_jsonable(alignment),
        "inference": to_jsonable(inference),
        "state": to_jsonable(state),
    }

    requested = [item.strip().lower() for item in (formats or ["md", "json"]) if str(item).strip()]
    if not requested:
        requested = ["md", "json"]

    paths: dict[str, str] = {}

    markdown_text = _render_markdown(record, preprocessing, analysis, domains, inference, alignment)
    if "json" in requested:
        json_path = output_dir / "report.json"
        json_path.write_text(json.dumps(report_payload, indent=2), encoding="utf-8")
        paths["json"] = str(json_path)
    if "md" in requested or "markdown" in requested:
        markdown_path = output_dir / "report.md"
        markdown_path.write_text(markdown_text, encoding="utf-8")
        paths["markdown"] = str(markdown_path)
    if "html" in requested:
        html_path = output_dir / "report.html"
        html_path.write_text(_render_html(markdown_text, report_payload), encoding="utf-8")
        paths["html"] = str(html_path)
    if "ipynb" in requested or "notebook" in requested:
        ipynb_path = output_dir / "report.ipynb"
        ipynb_path.write_text(json.dumps(_render_ipynb(markdown_text, report_payload), indent=2), encoding="utf-8")
        paths["ipynb"] = str(ipynb_path)

    # Back-compat: ensure both default keys exist when possible
    if "markdown" not in paths:
        md_path = output_dir / "report.md"
        md_path.write_text(markdown_text, encoding="utf-8")
        paths["markdown"] = str(md_path)
    if "json" not in paths:
        json_path = output_dir / "report.json"
        json_path.write_text(json.dumps(report_payload, indent=2), encoding="utf-8")
        paths["json"] = str(json_path)

    return paths


def _render_markdown(
    record: SequenceRecord,
    preprocessing: dict[str, object],
    analysis: dict[str, object],
    domains: list[DomainAnnotation],
    inference: FunctionHypothesis,
    alignment: AlignmentSummary | None,
) -> str:
    hit_lines = []
    for hit in analysis.get("ranked_hits", [])[:10]:
        hit_lines.append(
            f"- `{hit.accession}` | {hit.description} | {hit.organism} | {hit.identity:.1f}% id | {hit.coverage:.1f}% cov | e={hit.evalue}"
        )
    domain_lines = [
        f"- `{domain.name}` | {domain.description} | evidence={domain.evidence}"
        for domain in domains
    ]
    alignment_lines = []
    if alignment:
        alignment_lines.extend(
            [
                f"- Program: `{alignment.program}`",
                f"- Sequence count: `{alignment.sequence_count}`",
                f"- Aligned length: `{alignment.aligned_length}`",
                f"- Mean identity to query: `{alignment.mean_identity_to_query}`",
            ]
        )
        if alignment.compared_identifiers:
            alignment_lines.append(f"- Compared sequences: {', '.join(f'`{item}`' for item in alignment.compared_identifiers)}")
        if alignment.notes:
            alignment_lines.extend(f"- {note}" for note in alignment.notes)
    rationale_lines = [f"- {line}" for line in inference.rationale]
    step_lines = [f"- {line}" for line in inference.recommended_next_steps]
    return (
        "# Bioinformatics Function Report\n\n"
        "## Sequence Summary\n"
        f"- Identifier: `{record.identifier}`\n"
        f"- Source: `{record.source}`\n"
        f"- Sequence type: `{record.sequence_type.value}`\n"
        f"- Length: `{preprocessing.get('length')}`\n"
        f"- Organism: `{record.organism or 'unknown'}`\n"
        f"- GC content: `{preprocessing.get('gc_content', 'n/a')}`\n\n"
        "## Functional Hypothesis\n"
        f"- Summary: {inference.summary}\n"
        f"- Confidence: `{inference.confidence}`\n"
        f"- Source: `{inference.source}`\n\n"
        "## Supporting Evidence\n"
        + ("\n".join(rationale_lines) if rationale_lines else "- No rationale generated.")
        + "\n\n## Top Homologs\n"
        + ("\n".join(hit_lines) if hit_lines else "- No filtered BLAST hits were available.")
        + "\n\n## Domains\n"
        + ("\n".join(domain_lines) if domain_lines else "- No domains detected.")
        + "\n\n## Alignment Follow-up\n"
        + ("\n".join(alignment_lines) if alignment_lines else "- Alignment follow-up was not run.")
        + "\n\n## Recommended Next Steps\n"
        + ("\n".join(step_lines) if step_lines else "- No next steps suggested.")
        + "\n"
    )


def _render_html(markdown_text: str, report_payload: dict[str, object]) -> str:
    # Minimal, self-contained HTML for offline sharing/review.
    escaped_md = html.escape(markdown_text)
    escaped_json = html.escape(json.dumps(report_payload, indent=2))
    return (
        "<!doctype html>\n"
        "<html>\n"
        "<head>\n"
        '  <meta charset="utf-8"/>\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1"/>\n'
        "  <title>BioAgent Report</title>\n"
        "  <style>\n"
        "    body { font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; margin: 24px; max-width: 980px; }\n"
        "    pre { background: #0b1020; color: #e6e6e6; padding: 16px; border-radius: 10px; overflow-x: auto; }\n"
        "    details { margin-top: 16px; }\n"
        "    summary { cursor: pointer; font-weight: 600; }\n"
        "    h1,h2,h3 { margin: 0.6em 0 0.3em; }\n"
        "  </style>\n"
        "</head>\n"
        "<body>\n"
        "  <h1>BioAgent Report</h1>\n"
        "  <p>This HTML export embeds the canonical Markdown and JSON payload.</p>\n"
        "  <h2>Markdown</h2>\n"
        f"  <pre>{escaped_md}</pre>\n"
        "  <details>\n"
        "    <summary>Structured JSON payload</summary>\n"
        f"    <pre>{escaped_json}</pre>\n"
        "  </details>\n"
        "</body>\n"
        "</html>\n"
    )


def _render_ipynb(markdown_text: str, report_payload: dict[str, object]) -> dict[str, object]:
    return {
        "cells": [
            {
                "cell_type": "markdown",
                "metadata": {},
                "source": [markdown_text],
            },
            {
                "cell_type": "code",
                "execution_count": None,
                "metadata": {},
                "outputs": [],
                "source": [
                    "import json\n",
                    "report = json.loads('''\\\n",
                    json.dumps(report_payload, indent=2),
                    "\n''')\n",
                    "report\n",
                ],
            },
        ],
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python", "version": "3"},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }
