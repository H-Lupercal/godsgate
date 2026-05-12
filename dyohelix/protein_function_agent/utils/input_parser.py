from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from protein_function_agent.utils.parsing import (
    DNA_BASES,
    PROTEIN_LETTERS,
    RNA_BASES,
    parse_fasta_records,
    strip_fasta_headers,
)


DetectedInputType = Literal["identifier", "dna", "rna", "protein", "unknown"]

IDENTIFIER_HINT_RE = re.compile(r"^[A-Za-z0-9_.:\-|]+$")
TRUNCATION_MARKER_RE = re.compile(
    r"(\.\.\.|…|\b(?:etc|truncated|partial sequence|sequence continues|rest omitted|placeholder)\b)",
    re.IGNORECASE,
)
LABEL_WORDS = {
    "accession",
    "bases",
    "clean",
    "contains",
    "copy",
    "dna",
    "fasta",
    "following",
    "gene",
    "here",
    "input",
    "is",
    "messy",
    "my",
    "nucleotide",
    "paste",
    "pasted",
    "protein",
    "raw",
    "rna",
    "sample",
    "seq",
    "sequence",
    "text",
    "the",
    "this",
    "with",
}
COMMON_WORDS = {
    "and",
    "garbage",
    "hello",
    "invalid",
    "please",
    "random",
    "world",
}


class InputValidationError(ValueError):
    def __init__(self, message: str, *, warnings: list[str] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.warnings = warnings or []


@dataclass(slots=True)
class ParsedBiologicalInput:
    raw_input: str
    input_type: DetectedInputType
    normalized_value: str
    cleaned_sequence: str | None = None
    validation_warnings: list[str] = field(default_factory=list)
    validation_errors: list[str] = field(default_factory=list)

    @property
    def is_sequence(self) -> bool:
        return self.input_type in {"dna", "rna", "protein"}


def parse_biological_input(raw_input: str) -> ParsedBiologicalInput:
    raw = str(raw_input or "")
    if not raw.strip():
        raise InputValidationError("input must not be empty")
    truncation_match = TRUNCATION_MARKER_RE.search(raw)
    if truncation_match:
        marker = truncation_match.group(0)
        raise InputValidationError(
            f"input appears truncated near '{marker}'; provide the full sequence before analysis"
        )

    stripped = raw.strip()
    if _looks_like_identifier(stripped):
        return ParsedBiologicalInput(
            raw_input=raw,
            input_type="identifier",
            normalized_value=stripped,
        )

    fasta_records = parse_fasta_records(raw) if ">" in raw else []
    if len(fasta_records) > 1:
        raise InputValidationError("Multiple sequence candidates detected; submit one sequence at a time.")

    warnings: list[str] = []
    candidates = _distinct_sequence_candidates(_sequence_candidates(raw))
    if not candidates:
        raise InputValidationError(
            "input did not contain a recognizable DNA, RNA, or protein sequence"
        )
    if len(candidates) > 1:
        raise InputValidationError("Multiple sequence candidates detected; submit one sequence at a time.")

    ranked = sorted((_candidate_score(candidate), candidate) for candidate in candidates)
    score, sequence = ranked[-1]
    detected_type = detect_sequence_type(sequence)
    if detected_type == "unknown":
        raise InputValidationError(
            "input sequence alphabet is ambiguous or contains unsupported biological symbols"
        )
    if score[0] < 1:
        raise InputValidationError(
            "input did not contain a sufficiently clear biological sequence"
        )
    if len(sequence) < 15:
        warnings.append("sequence is short and may be fragmentary")

    return ParsedBiologicalInput(
        raw_input=raw,
        input_type=detected_type,
        normalized_value=sequence,
        cleaned_sequence=sequence,
        validation_warnings=warnings,
    )


def detect_sequence_type(sequence: str) -> str:
    if not sequence:
        return "unknown"
    chars = set(sequence.upper())
    nucleotide_chars = chars <= (DNA_BASES | RNA_BASES)
    if nucleotide_chars and "T" in chars and "U" in chars:
        return "unknown"
    if chars <= DNA_BASES and "U" not in chars:
        return "dna"
    if chars <= RNA_BASES and "T" not in chars:
        return "rna"
    if chars <= PROTEIN_LETTERS:
        return "protein"
    return "unknown"


def clean_sequence_candidate(text: str) -> str:
    text = re.sub(r"^\s*\d+\s*", "", text)
    text = re.sub(r"\s*\d+\s*$", "", text)
    text = re.sub(r"\d+", "", text)
    text = re.sub(r"[^A-Za-z*]", "", text)
    return text.upper()


def _looks_like_identifier(stripped: str) -> bool:
    if not stripped or stripped.startswith(">"):
        return False
    if any(char.isspace() for char in stripped):
        return False
    if not IDENTIFIER_HINT_RE.match(stripped):
        return False
    if any(char.isdigit() for char in stripped):
        return True
    if any(char in stripped for char in "_.:-|"):
        return True
    return False


def _sequence_candidates(raw: str) -> list[str]:
    candidates: list[str] = []
    fasta_body, headers = strip_fasta_headers(raw)
    if headers:
        candidate = clean_sequence_candidate(fasta_body)
        if candidate:
            candidates.append(candidate)

    line_sequences: list[str] = []
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(">"):
            continue
        line_candidates: list[str] = []
        for segment in _candidate_segments_from_line(stripped):
            candidate = clean_sequence_candidate(segment)
            if candidate:
                candidates.append(candidate)
                line_candidates.append(candidate)
        if line_candidates and not _contains_label_words(stripped):
            line_sequences.append(max(line_candidates, key=len))
    if len(line_sequences) > 1:
        candidates.append("".join(line_sequences))

    whole = clean_sequence_candidate(raw)
    if whole and not _contains_label_words(raw) and not any(char.isspace() for char in raw.strip()):
        candidates.append(whole)

    deduped: list[str] = []
    for candidate in candidates:
        if candidate not in deduped and detect_sequence_type(candidate) != "unknown":
            deduped.append(candidate)
    return deduped


def _distinct_sequence_candidates(candidates: list[str]) -> list[str]:
    ordered = sorted(candidates, key=len, reverse=True)
    distinct: list[str] = []
    for candidate in ordered:
        if any(candidate == existing or candidate in existing for existing in distinct):
            continue
        distinct.append(candidate)
    return list(reversed(distinct))


def _candidate_segments_from_line(line: str) -> list[str]:
    line = re.sub(r"^\s*\d+\s*", "", line)
    line = re.sub(r"\s*\d+\s*$", "", line)
    segments: list[str] = []
    if ":" in line or "=" in line:
        segments.append(re.split(r"[:=]", line, maxsplit=1)[1])

    long_tokens = [
        token
        for token in re.findall(r"[A-Za-z*]+", line)
        if len(token) >= 8 and token.lower() not in LABEL_WORDS
    ]
    segments.extend(long_tokens)

    tokens = [
        token
        for token in re.findall(r"[A-Za-z*]+", line)
        if token.lower() not in LABEL_WORDS
    ]
    if tokens and not _contains_label_words(line) and not _contains_common_words(line):
        segments.append("".join(tokens))
    return segments


def _candidate_score(sequence: str) -> tuple[int, int]:
    detected_type = detect_sequence_type(sequence)
    if detected_type == "unknown":
        return (0, len(sequence))
    if detected_type in {"dna", "rna"}:
        return (3, len(sequence))
    if len(sequence) >= 15:
        return (2, len(sequence))
    return (1, len(sequence))


def _contains_label_words(text: str) -> bool:
    words = {word.lower() for word in re.findall(r"[A-Za-z]+", text)}
    return bool(words & LABEL_WORDS)


def _contains_common_words(text: str) -> bool:
    words = {word.lower() for word in re.findall(r"[A-Za-z]+", text)}
    return bool(words & COMMON_WORDS)
