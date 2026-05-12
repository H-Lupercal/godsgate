from __future__ import annotations

from collections.abc import Iterable

from protein_function_agent.models.schemas import TranslationCandidate


DNA_BASES = set("ACGTRYSWKMBDHVN")
RNA_BASES = set("ACGURYSWKMBDHVN")
PROTEIN_LETTERS = set("ABCDEFGHIKLMNPQRSTVWXYZJUO*")

STANDARD_CODE = {
    "TTT": "F",
    "TTC": "F",
    "TTA": "L",
    "TTG": "L",
    "TCT": "S",
    "TCC": "S",
    "TCA": "S",
    "TCG": "S",
    "TAT": "Y",
    "TAC": "Y",
    "TAA": "*",
    "TAG": "*",
    "TGT": "C",
    "TGC": "C",
    "TGA": "*",
    "TGG": "W",
    "CTT": "L",
    "CTC": "L",
    "CTA": "L",
    "CTG": "L",
    "CCT": "P",
    "CCC": "P",
    "CCA": "P",
    "CCG": "P",
    "CAT": "H",
    "CAC": "H",
    "CAA": "Q",
    "CAG": "Q",
    "CGT": "R",
    "CGC": "R",
    "CGA": "R",
    "CGG": "R",
    "ATT": "I",
    "ATC": "I",
    "ATA": "I",
    "ATG": "M",
    "ACT": "T",
    "ACC": "T",
    "ACA": "T",
    "ACG": "T",
    "AAT": "N",
    "AAC": "N",
    "AAA": "K",
    "AAG": "K",
    "AGT": "S",
    "AGC": "S",
    "AGA": "R",
    "AGG": "R",
    "GTT": "V",
    "GTC": "V",
    "GTA": "V",
    "GTG": "V",
    "GCT": "A",
    "GCC": "A",
    "GCA": "A",
    "GCG": "A",
    "GAT": "D",
    "GAC": "D",
    "GAA": "E",
    "GAG": "E",
    "GGT": "G",
    "GGC": "G",
    "GGA": "G",
    "GGG": "G",
}

START_CODONS = {"ATG"}
STOP_CODONS = {"TAA", "TAG", "TGA"}
COMPLEMENT = str.maketrans("ACGTRYMKSWBDHVN", "TGCAYRKMWSVHDBN")


def strip_fasta_headers(raw: str) -> tuple[str, list[str]]:
    headers: list[str] = []
    sequence_lines: list[str] = []
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith(">"):
            headers.append(stripped[1:].strip())
            continue
        sequence_lines.append(stripped)
    return "".join(sequence_lines), headers


def normalize_sequence_text(raw: str) -> str:
    no_headers, _ = strip_fasta_headers(raw)
    return "".join(no_headers.split()).upper()


def parse_fasta_records(raw: str) -> list[tuple[str | None, str]]:
    records: list[tuple[str | None, str]] = []
    current_header: str | None = None
    current_lines: list[str] = []
    saw_header = False
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith(">"):
            saw_header = True
            if current_header is not None or current_lines:
                records.append((current_header, "".join(current_lines).upper()))
            current_header = stripped[1:].strip()
            current_lines = []
        else:
            current_lines.append("".join(stripped.split()))
    if current_header is not None or current_lines:
        records.append((current_header, "".join(current_lines).upper()))
    if not saw_header and not records:
        sequence = normalize_sequence_text(raw)
        if sequence:
            records.append((None, sequence))
    return records


def to_dna(sequence: str) -> str:
    return sequence.upper().replace("U", "T")


def reverse_complement(sequence: str) -> str:
    return to_dna(sequence).translate(COMPLEMENT)[::-1]


def translate_nucleotide(sequence: str, frame: int = 0) -> str:
    dna = to_dna(sequence)
    amino_acids: list[str] = []
    for index in range(frame, len(dna) - 2, 3):
        codon = dna[index : index + 3]
        amino_acids.append(STANDARD_CODE.get(codon, "X"))
    return "".join(amino_acids)


def _translation_candidate(
    dna: str,
    frame: int,
    strand: str,
    source_length: int,
) -> TranslationCandidate:
    sequence = dna[frame:]
    trimmed_length = len(sequence) - (len(sequence) % 3)
    coding_sequence = sequence[:trimmed_length]
    protein = translate_nucleotide(dna, frame=frame)
    codons = [coding_sequence[i : i + 3] for i in range(0, len(coding_sequence), 3)]
    starts = sum(1 for codon in codons if codon in START_CODONS)
    stops = sum(1 for codon in codons if codon in STOP_CODONS)
    internal_stops = protein[:-1].count("*") if protein else 0
    has_start = bool(codons and codons[0] in START_CODONS)
    has_terminal_stop = bool(codons and codons[-1] in STOP_CODONS)
    usable_aa = len(protein.replace("*", ""))
    length_score = min(1.0, usable_aa / 100.0)
    start_bonus = 0.20 if has_start else 0.0
    stop_bonus = 0.12 if has_terminal_stop else 0.0
    frame_bonus = 0.10 if source_length % 3 == frame else 0.0
    stop_penalty = min(0.55, internal_stops * 0.08 + max(0, stops - 1) * 0.05)
    ambiguity_penalty = min(0.20, protein.count("X") * 0.01)
    coding_score = max(
        0.0,
        min(1.0, length_score + start_bonus + stop_bonus + frame_bonus - stop_penalty - ambiguity_penalty),
    )
    is_partial = not has_start or not has_terminal_stop or source_length % 3 != 0
    return TranslationCandidate(
        frame=frame + 1,
        strand=strand,  # type: ignore[arg-type]
        protein_sequence=protein.rstrip("*"),
        starts=starts,
        stops=stops,
        internal_stops=internal_stops,
        length_nt=trimmed_length,
        coding_score=round(coding_score, 4),
        is_partial=is_partial,
    )


def six_frame_translations(sequence: str) -> list[TranslationCandidate]:
    dna = to_dna(sequence)
    reverse = reverse_complement(dna)
    candidates = [
        _translation_candidate(dna, frame, "+", len(dna))
        for frame in range(3)
    ]
    candidates.extend(
        _translation_candidate(reverse, frame, "-", len(dna))
        for frame in range(3)
    )
    return sorted(candidates, key=lambda item: item.coding_score, reverse=True)


def sequence_contains_only(sequence: str, allowed: Iterable[str]) -> bool:
    allowed_set = set(allowed)
    return all(char in allowed_set for char in sequence)

