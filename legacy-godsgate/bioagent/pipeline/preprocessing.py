from __future__ import annotations

from bioagent.models import SequenceRecord, SequenceType


CODON_TABLE = {
    "TTT": "F", "TTC": "F", "TTA": "L", "TTG": "L",
    "CTT": "L", "CTC": "L", "CTA": "L", "CTG": "L",
    "ATT": "I", "ATC": "I", "ATA": "I", "ATG": "M",
    "GTT": "V", "GTC": "V", "GTA": "V", "GTG": "V",
    "TCT": "S", "TCC": "S", "TCA": "S", "TCG": "S",
    "CCT": "P", "CCC": "P", "CCA": "P", "CCG": "P",
    "ACT": "T", "ACC": "T", "ACA": "T", "ACG": "T",
    "GCT": "A", "GCC": "A", "GCA": "A", "GCG": "A",
    "TAT": "Y", "TAC": "Y", "TAA": "*", "TAG": "*",
    "CAT": "H", "CAC": "H", "CAA": "Q", "CAG": "Q",
    "AAT": "N", "AAC": "N", "AAA": "K", "AAG": "K",
    "GAT": "D", "GAC": "D", "GAA": "E", "GAG": "E",
    "TGT": "C", "TGC": "C", "TGA": "*", "TGG": "W",
    "CGT": "R", "CGC": "R", "CGA": "R", "CGG": "R",
    "AGT": "S", "AGC": "S", "AGA": "R", "AGG": "R",
    "GGT": "G", "GGC": "G", "GGA": "G", "GGG": "G",
}


def gc_content(sequence: str) -> float:
    if not sequence:
        return 0.0
    gc = sum(1 for base in sequence if base in {"G", "C"})
    return round((gc / len(sequence)) * 100, 2)


def translate_sequence(sequence: str) -> str:
    dna = sequence.replace("U", "T")
    protein = []
    for index in range(0, len(dna) - 2, 3):
        codon = dna[index : index + 3]
        protein.append(CODON_TABLE.get(codon, "X"))
    return "".join(protein)


def find_orfs(sequence: str, min_length: int = 90) -> list[dict[str, int | str]]:
    dna = sequence.replace("U", "T")
    stop_codons = {"TAA", "TAG", "TGA"}
    orfs: list[dict[str, int | str]] = []
    for frame in range(3):
        start = None
        for index in range(frame, len(dna) - 2, 3):
            codon = dna[index : index + 3]
            if codon == "ATG" and start is None:
                start = index
            if start is not None and codon in stop_codons:
                length = index + 3 - start
                if length >= min_length:
                    protein = translate_sequence(dna[start : index + 3])
                    orfs.append(
                        {
                            "frame": frame + 1,
                            "start": start + 1,
                            "end": index + 3,
                            "length": length,
                            "protein_length": len(protein.rstrip("*")),
                        }
                    )
                start = None
    return orfs


def preprocess_sequence(record: SequenceRecord) -> dict[str, object]:
    result: dict[str, object] = {
        "length": len(record.sequence),
        "sequence_type": record.sequence_type.value,
    }
    if record.sequence_type in {SequenceType.DNA, SequenceType.RNA}:
        orfs = find_orfs(record.sequence)
        translated = ""
        if orfs:
            longest = max(orfs, key=lambda item: int(item["length"]))
            translated = translate_sequence(record.sequence[int(longest["start"]) - 1 : int(longest["end"])])
        result.update(
            {
                "gc_content": gc_content(record.sequence),
                "orfs": orfs,
                "translated_protein": translated.rstrip("*"),
            }
        )
    else:
        result["translated_protein"] = record.sequence.rstrip("*")
    return result

