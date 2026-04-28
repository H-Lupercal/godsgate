from __future__ import annotations

import re

from bioagent.models import PipelineInput, QueryKind, SequenceType
from bioagent.utils import normalize_sequence, parse_fasta_text


DNA_ALPHABET = set("ACGTN")
RNA_ALPHABET = set("ACGUN")
PROTEIN_ALPHABET = set("ABCDEFGHIKLMNPQRSTVWXYZ*")


def detect_sequence_type(sequence: str) -> SequenceType:
    cleaned = normalize_sequence(sequence)
    if not cleaned:
        return SequenceType.UNKNOWN
    letters = set(cleaned)
    if letters <= DNA_ALPHABET:
        return SequenceType.DNA
    if letters <= RNA_ALPHABET:
        return SequenceType.RNA
    if letters <= PROTEIN_ALPHABET:
        return SequenceType.PROTEIN
    return SequenceType.UNKNOWN


def validate_sequence(sequence: str, sequence_type: SequenceType) -> None:
    if sequence_type == SequenceType.UNKNOWN:
        raise ValueError("Unable to determine sequence type from input.")


def looks_like_accession(value: str) -> bool:
    return bool(
        re.fullmatch(
            r"(?:[A-Z]{1,2}_?\d+(?:\.\d+)?|[A-Z]{2,}\d{3,}|ENSG\d+|ENST\d+|ENSP\d+|[OPQ][0-9][A-Z0-9]{3}[0-9])",
            value.strip(),
        )
    )


def looks_like_sequence(value: str) -> bool:
    cleaned = normalize_sequence(value)
    if len(cleaned) < 20:
        return False
    return bool(re.fullmatch(r"[A-Za-z*]+", cleaned))


def parse_input(raw_value: str) -> PipelineInput:
    value = raw_value.strip()
    if not value:
        raise ValueError("Input is empty.")

    if value.startswith(">"):
        header, sequence = parse_fasta_text(value)
        sequence_type = detect_sequence_type(sequence)
        validate_sequence(sequence, sequence_type)
        return PipelineInput(
            query=header or "FASTA_SEQUENCE",
            kind=QueryKind.FASTA,
            sequence=sequence,
            header=header,
            sequence_type=sequence_type,
        )

    if looks_like_sequence(value):
        sequence = normalize_sequence(value)
        sequence_type = detect_sequence_type(sequence)
        validate_sequence(sequence, sequence_type)
        return PipelineInput(
            query="RAW_SEQUENCE",
            kind=QueryKind.RAW_SEQUENCE,
            sequence=sequence,
            sequence_type=sequence_type,
        )

    if looks_like_accession(value):
        return PipelineInput(query=value, kind=QueryKind.ACCESSION)

    return PipelineInput(query=value, kind=QueryKind.GENE_SYMBOL)

