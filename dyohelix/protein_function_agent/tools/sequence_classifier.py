from __future__ import annotations

from typing import Any

from protein_function_agent.models.schemas import (
    SequenceClassification,
    ToolResult,
    ToolSpec,
    to_jsonable,
)
from protein_function_agent.tools.base import Tool
from protein_function_agent.utils.input_parser import InputValidationError, parse_biological_input
from protein_function_agent.utils.normalization import guess_sequence_type
from protein_function_agent.utils.parsing import (
    DNA_BASES,
    PROTEIN_LETTERS,
    RNA_BASES,
    sequence_contains_only,
    six_frame_translations,
)


class ClassifySequenceTool(Tool):
    spec = ToolSpec(
        name="classify_sequence",
        description="Classify raw input as DNA, RNA, protein, or unknown and assess coding plausibility.",
        input_schema={"raw_sequence": "string"},
        output_schema={
            "probable_type": "dna|rna|protein|unknown",
            "is_valid": "boolean",
            "coding_plausibility": "number",
            "translation_candidates": "array",
        },
    )

    def run(self, **kwargs: Any) -> ToolResult:
        raw_sequence = str(kwargs.get("raw_sequence", ""))
        classification = classify_sequence(raw_sequence)
        return ToolResult(
            name=self.spec.name,
            ok=classification.is_valid,
            content=to_jsonable(classification),
            error=None if classification.is_valid else "; ".join(classification.warnings),
        )


def classify_sequence(raw_sequence: str) -> SequenceClassification:
    warnings: list[str] = []
    try:
        parsed = parse_biological_input(raw_sequence)
    except InputValidationError as exc:
        return SequenceClassification(
            probable_type="unknown",
            is_valid=False,
            normalized_sequence="",
            warnings=[exc.message, *exc.warnings],
        )
    if parsed.input_type == "identifier":
        return SequenceClassification(
            probable_type="unknown",
            is_valid=False,
            normalized_sequence=parsed.normalized_value,
            warnings=["identifier input cannot be classified as a raw sequence"],
        )
    sequence = parsed.normalized_value
    warnings.extend(parsed.validation_warnings)
    if not sequence:
        return SequenceClassification(
            probable_type="unknown",
            is_valid=False,
            normalized_sequence="",
            warnings=["sequence is empty after normalization"],
        )
    chars = set(sequence)
    probable_type = guess_sequence_type(sequence)
    if probable_type == "dna":
        if not sequence_contains_only(sequence, DNA_BASES):
            warnings.append("DNA candidate contains unsupported characters")
        candidates = six_frame_translations(sequence)
        plausibility = candidates[0].coding_score if candidates else 0.0
        if len(sequence) < 30:
            warnings.append("nucleotide sequence is short for protein-coding inference")
        return SequenceClassification(
            probable_type="dna",
            is_valid=not bool(chars - DNA_BASES),
            normalized_sequence=sequence,
            coding_plausibility=plausibility,
            warnings=warnings,
            translation_candidates=candidates,
        )
    if probable_type == "rna":
        if not sequence_contains_only(sequence, RNA_BASES):
            warnings.append("RNA candidate contains unsupported characters")
        candidates = six_frame_translations(sequence)
        plausibility = candidates[0].coding_score if candidates else 0.0
        if len(sequence) < 30:
            warnings.append("nucleotide sequence is short for protein-coding inference")
        return SequenceClassification(
            probable_type="rna",
            is_valid=not bool(chars - RNA_BASES),
            normalized_sequence=sequence,
            coding_plausibility=plausibility,
            warnings=warnings,
            translation_candidates=candidates,
        )
    if probable_type == "protein":
        warnings.extend(_protein_warnings(sequence))
        return SequenceClassification(
            probable_type="protein",
            is_valid=not bool(chars - PROTEIN_LETTERS),
            normalized_sequence=sequence,
            coding_plausibility=1.0,
            warnings=warnings,
        )
    return SequenceClassification(
        probable_type="unknown",
        is_valid=False,
        normalized_sequence=sequence,
        warnings=["sequence alphabet is not recognizable as DNA, RNA, or protein"],
    )


def _protein_warnings(sequence: str) -> list[str]:
    warnings: list[str] = []
    if len(sequence) < 15:
        warnings.append("protein sequence is short for function inference")
    elif len(sequence) < 80:
        warnings.append("protein sequence may be partial or fragmentary")
    if "*" in sequence[:-1]:
        warnings.append("protein sequence contains internal stop characters")
    if sequence.count("X") / max(1, len(sequence)) > 0.1:
        warnings.append("protein sequence has more than 10% unknown residues")
    return warnings
