from __future__ import annotations

from protein_function_agent.models.schemas import FinalReport


class ReportingService:
    def render_markdown(self, report: FinalReport) -> str:
        lines: list[str] = []
        sample = report.sample_summary
        lines.append("# Protein Function Inference Report")
        lines.append("")
        lines.append("## 1. Sample identification")
        lines.append(
            f"- Input mode: {sample.input_mode}; resolved type: {sample.resolved_type}; "
            f"sequence type: {sample.sequence_type}"
        )
        lines.append(f"- Organism: {sample.organism or 'unknown'}")
        lines.append(f"- Coding status: {sample.coding_status}; partial: {sample.is_partial}")
        lines.append("")
        lines.append("## 2. What the agent determined")
        if report.best_hypothesis_id:
            best = next((item for item in report.hypotheses if item.hypothesis_id == report.best_hypothesis_id), None)
            if best:
                lines.append(f"{best.label} ({best.confidence_band}, confidence {best.confidence:.2f}).")
                if report.acceptance_reason:
                    lines.append(report.acceptance_reason)
        else:
            lines.append("No reliable hypothesis met the configured confidence threshold.")
        if report.failure_category:
            lines.append(f"Failure category: {report.failure_category}")
        if report.outcome_explanation:
            lines.append(report.outcome_explanation)
        lines.append("")
        lines.append("Per-kind confidence:")
        lines.append(f"- Family: {report.confidence_by_kind.get('family', 0.0):.2f}")
        lines.append(f"- Mechanistic function: {report.confidence_by_kind.get('mechanistic_function', 0.0):.2f}")
        lines.append(f"- Organism role: {report.confidence_by_kind.get('organism_role', 0.0):.2f}")
        lines.append("")
        lines.append("## 3. Closest known matches")
        match = report.closest_known_match
        lines.append(f"- {match.name or 'unknown'} ({match.id or 'no id'}): {match.summary}")
        lines.append("")
        lines.append("## 4. Best hypotheses by kind")
        for kind, label in (
            ("mechanistic_function", "Mechanistic function"),
            ("family", "Family / similarity"),
            ("organism_role", "Organism role"),
        ):
            hypothesis_id = report.best_hypothesis_by_kind.get(kind)
            hypothesis = next((item for item in report.hypotheses if item.hypothesis_id == hypothesis_id), None)
            if hypothesis:
                lines.append(f"- {label}: {hypothesis.label} ({hypothesis.confidence:.2f})")
            else:
                lines.append(f"- {label}: no supported hypothesis")
        lines.append("")
        lines.append("## 5. Ranked hypotheses")
        for index, hypothesis in enumerate(_presentation_order(report.hypotheses), start=1):
            lines.append(
                f"{index}. {hypothesis.label} [{hypothesis.kind}] "
                f"confidence={hypothesis.confidence:.2f} ({hypothesis.confidence_band})"
            )
            lines.append(f"   Evidence: {', '.join(hypothesis.supporting_evidence_ids) or 'none'}")
            if hypothesis.contradicting_evidence_ids:
                lines.append(f"   Contradicting evidence: {', '.join(hypothesis.contradicting_evidence_ids)}")
            lines.append(f"   {hypothesis.description}")
        lines.append("")
        lines.append("## 6. Confidence explanation")
        lines.append(
            "Scores combine similarity strength, domain support, curated annotation agreement, "
            "taxonomy/pathway context, and penalties for partial or uncertain coding evidence. "
            "Final success requires mechanistic-function confidence, not family similarity alone."
        )
        lines.append("")
        lines.append("## 7. Why weaker hypotheses were ranked lower")
        lines.append(
            "Lower-ranked hypotheses generally had less direct support, depended on only one evidence class, "
            "or described organism role rather than sequence-level identity or mechanism."
        )
        lines.append("")
        lines.append("## 8. Limitations")
        for limitation in report.limitations:
            lines.append(f"- {limitation}")
        if report.status == "abstained":
            lines.append("")
            lines.append("## 9. Abstention")
            lines.append(report.abstention_reason or "No hypothesis crossed the acceptance threshold.")
            if report.failure_category:
                lines.append(f"Machine-readable category: {report.failure_category}")
        lines.append("")
        lines.append("## 10. Suggested next evidence directions")
        for direction in report.next_recommended_evidence:
            lines.append(f"- {direction}")
        return "\n".join(lines)


def _presentation_order(hypotheses):
    kind_priority = {
        "mechanistic_function": 0,
        "family": 1,
        "organism_role": 2,
    }
    return sorted(
        hypotheses,
        key=lambda hypothesis: (kind_priority.get(hypothesis.kind, 9), -hypothesis.confidence),
    )
