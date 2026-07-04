from __future__ import annotations

import re

from bioagent.models import IdentifierKind, PipelineInput, QueryKind, SequenceType
from bioagent.utils import normalize_sequence, parse_fasta_text


DNA_ALPHABET = set("ACGTRYSWKMBDHVN")
RNA_ALPHABET = set("ACGURYSWKMBDHVN")
PROTEIN_ALPHABET = set("ABCDEFGHIKLMNPQRSTVWXYZ*")
QUESTION_PREFIXES = ("what", "how", "why", "which", "who", "where", "when", "can", "could", "should", "is", "are", "do", "does")
GENE_SYMBOL_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9-]{0,15}$")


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
    return classify_identifier_kind(value) not in {IdentifierKind.UNKNOWN, IdentifierKind.GENE_SYMBOL, IdentifierKind.FREE_TEXT}


def looks_like_sequence(value: str) -> bool:
    cleaned = normalize_sequence(value)
    if not cleaned or not re.fullmatch(r"[A-Za-z*]+", cleaned):
        return False
    sequence_type = detect_sequence_type(cleaned)
    if sequence_type in {SequenceType.DNA, SequenceType.RNA}:
        return len(cleaned) >= 12
    if sequence_type == SequenceType.PROTEIN:
        return len(cleaned) >= 20
    return False


def looks_like_natural_language(value: str) -> bool:
    normalized = " ".join(value.strip().split())
    if not normalized:
        return False
    lowered = normalized.lower()
    if lowered.startswith(QUESTION_PREFIXES):
        return True
    if "?" in normalized:
        return True
    if len(normalized.split()) >= 3:
        return True
    if any(char in normalized for char in ",!'\"()[]{}") and " " in normalized:
        return True
    return False


def classify_identifier_kind(value: str) -> IdentifierKind:
    normalized = value.strip()
    candidate = normalized.upper()
    if not candidate:
        return IdentifierKind.UNKNOWN
    if looks_like_natural_language(value):
        return IdentifierKind.FREE_TEXT
    if re.fullmatch(r"ENSG\d+", candidate):
        return IdentifierKind.ENSEMBL_GENE
    if re.fullmatch(r"ENST\d+", candidate):
        return IdentifierKind.ENSEMBL_TRANSCRIPT
    if re.fullmatch(r"ENSP\d+", candidate):
        return IdentifierKind.ENSEMBL_PROTEIN
    if re.fullmatch(r"(?:NM|NR|XM|XR)_\d+(?:\.\d+)?", candidate):
        return IdentifierKind.REFSEQ_NUCLEOTIDE
    if re.fullmatch(r"(?:NP|XP|YP|WP)_\d+(?:\.\d+)?", candidate):
        return IdentifierKind.REFSEQ_PROTEIN
    if re.fullmatch(r"[OPQ][0-9][A-Z0-9]{3}[0-9]", candidate):
        return IdentifierKind.UNIPROT_PROTEIN
    if re.fullmatch(r"[A-Z]{1,2}_\d+(?:\.\d+)?", candidate):
        return IdentifierKind.GENERIC_ACCESSION
    if re.fullmatch(r"[A-Z]{1,4}\d{5,8}(?:\.\d+)?", candidate):
        return IdentifierKind.GENERIC_ACCESSION
    if _looks_like_gene_symbol(normalized):
        return IdentifierKind.GENE_SYMBOL
    return IdentifierKind.UNKNOWN


def needs_organism_disambiguation(value: str) -> bool:
    normalized, organism_hint = _split_organism_hint(str(value or "").strip())
    if organism_hint:
        return False
    return classify_identifier_kind(normalized) == IdentifierKind.GENE_SYMBOL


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
            identifier_kind=IdentifierKind.FASTA,
            target_hint=sequence_type.value.lower(),
        )

    if looks_like_sequence(value):
        sequence = normalize_sequence(value)
        sequence_type = detect_sequence_type(sequence)
        validate_sequence(sequence, sequence_type)
        return PipelineInput(
            query="RAW_SEQUENCE",
            kind=QueryKind.RAW_SEQUENCE,
            original_input=raw_value,
            sequence=sequence,
            sequence_type=sequence_type,
            identifier_kind=IdentifierKind.RAW_SEQUENCE,
            target_hint=sequence_type.value.lower(),
        )

    normalized_value, organism_hint = _split_organism_hint(value)
    identifier_kind = classify_identifier_kind(normalized_value)
    identifier_issue = classify_identifier_issue(normalized_value)
    if identifier_kind == IdentifierKind.FREE_TEXT:
        return PipelineInput(
            query=normalized_value,
            kind=QueryKind.FREE_TEXT,
            original_input=raw_value,
            identifier_kind=identifier_kind,
            organism_hint=organism_hint,
            is_natural_language=True,
        )
    if identifier_kind not in {IdentifierKind.UNKNOWN, IdentifierKind.GENE_SYMBOL}:
        return PipelineInput(
            query=normalized_value,
            kind=QueryKind.ACCESSION,
            original_input=raw_value,
            identifier_kind=identifier_kind,
            identifier_issue=identifier_issue,
            provider_hint=_provider_hint(identifier_kind),
            target_hint=_target_hint(identifier_kind),
            organism_hint=organism_hint,
        )
    if identifier_issue:
        return PipelineInput(
            query=normalized_value,
            kind=QueryKind.ACCESSION,
            original_input=raw_value,
            identifier_kind=IdentifierKind.UNKNOWN,
            identifier_issue=identifier_issue,
            provider_hint="generic",
            target_hint="accession",
            organism_hint=organism_hint,
        )
    if not _looks_like_gene_symbol(normalized_value):
        return PipelineInput(
            query=normalized_value,
            kind=QueryKind.ACCESSION,
            original_input=raw_value,
            identifier_kind=IdentifierKind.UNKNOWN,
            provider_hint="generic",
            target_hint="accession",
            organism_hint=organism_hint,
        )

    return PipelineInput(
        query=normalized_value,
        kind=QueryKind.GENE_SYMBOL,
        original_input=raw_value,
        identifier_kind=IdentifierKind.GENE_SYMBOL,
        provider_hint="symbol",
        target_hint="gene",
        organism_hint=organism_hint,
    )


def _split_organism_hint(value: str) -> tuple[str, str | None]:
    match = re.fullmatch(r"(.+?)\s*(?:\[(.+?)\]|\((.+?)\))\s*$", value)
    if not match:
        return value, None
    query = match.group(1).strip()
    organism_hint = (match.group(2) or match.group(3) or "").strip()
    if not query or not organism_hint:
        return value, None
    return query, organism_hint


def classify_identifier_issue(value: str) -> str | None:
    candidate = value.strip().upper()
    if not candidate:
        return None
    if candidate.startswith(("ENSG", "ENST", "ENSP")) and classify_identifier_kind(candidate) == IdentifierKind.UNKNOWN:
        return "malformed_ensembl_identifier"
    if re.match(r"^(?:NM|NR|XM|XR|NP|XP|YP|WP)_", candidate) and classify_identifier_kind(candidate) == IdentifierKind.UNKNOWN:
        return "malformed_refseq_identifier"
    return None


def _looks_like_gene_symbol(value: str) -> bool:
    text = value.strip()
    if not text or " " in text:
        return False
    if text.count("-") > 1:
        return False
    if "_" in text:
        return False
    if any(char in text for char in ",.;:!?/\\'\"()[]{}"):
        return False
    if not GENE_SYMBOL_PATTERN.fullmatch(text):
        return False
    return any(char.isalpha() for char in text)


def _provider_hint(identifier_kind: IdentifierKind) -> str | None:
    if identifier_kind in {IdentifierKind.ENSEMBL_GENE, IdentifierKind.ENSEMBL_TRANSCRIPT, IdentifierKind.ENSEMBL_PROTEIN}:
        return "ensembl"
    if identifier_kind in {IdentifierKind.REFSEQ_NUCLEOTIDE, IdentifierKind.REFSEQ_PROTEIN}:
        return "ncbi"
    if identifier_kind == IdentifierKind.UNIPROT_PROTEIN:
        return "uniprot"
    if identifier_kind == IdentifierKind.GENERIC_ACCESSION:
        return "generic"
    return None


def _target_hint(identifier_kind: IdentifierKind) -> str | None:
    mapping = {
        IdentifierKind.ENSEMBL_GENE: "gene",
        IdentifierKind.ENSEMBL_TRANSCRIPT: "transcript",
        IdentifierKind.ENSEMBL_PROTEIN: "protein",
        IdentifierKind.REFSEQ_NUCLEOTIDE: "transcript",
        IdentifierKind.REFSEQ_PROTEIN: "protein",
        IdentifierKind.UNIPROT_PROTEIN: "protein",
        IdentifierKind.GENERIC_ACCESSION: "accession",
    }
    return mapping.get(identifier_kind)
