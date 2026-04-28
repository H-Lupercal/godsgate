from __future__ import annotations

from bioagent.models import AlignmentSummary
from bioagent.utils import parse_multi_fasta_text


def summarize_alignment_output(
    alignment_text: str,
    program: str,
    query_identifier: str,
    source_programs: list[str] | None = None,
) -> AlignmentSummary:
    records = parse_multi_fasta_text(alignment_text)
    if not records:
        raise ValueError("Alignment output did not contain FASTA records.")

    query_header, query_sequence = records[0]
    aligned_length = len(query_sequence)
    compared_identifiers: list[str] = []
    identities: list[float] = []

    for header, sequence in records[1:]:
        compared_identifiers.append(header or "unknown_sequence")
        identity = _pairwise_identity(query_sequence, sequence)
        if identity is not None:
            identities.append(identity)

    mean_identity = round(sum(identities) / len(identities), 2) if identities else 0.0
    notes = []
    if not identities:
        notes.append("No comparable aligned residues were available after gap filtering.")

    return AlignmentSummary(
        program=program,
        query_identifier=query_header or query_identifier,
        sequence_count=len(records),
        aligned_length=aligned_length,
        mean_identity_to_query=mean_identity,
        compared_identifiers=compared_identifiers,
        source_programs=source_programs or [],
        notes=notes,
    )


def _pairwise_identity(query_sequence: str, subject_sequence: str) -> float | None:
    compared_positions = 0
    matches = 0
    for query_residue, subject_residue in zip(query_sequence, subject_sequence):
        if query_residue == "-" or subject_residue == "-":
            continue
        compared_positions += 1
        if query_residue == subject_residue:
            matches += 1
    if compared_positions == 0:
        return None
    return round((matches / compared_positions) * 100, 2)
