from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import csv
import io
import re


ROLES = (
    "genome_fasta",
    "protein_fasta",
    "fastq",
    "bam",
    "gff_gtf",
    "count_matrix",
    "sample_sheet",
    "image",
    "vcf",
    "anndata_h5ad",
    "unknown",
)


@dataclass(frozen=True)
class FileRoleDetection:
    path: str
    role: str
    confidence: float
    ambiguous: bool
    evidence: str


def detect_file_role(path: str | Path) -> FileRoleDetection:
    candidate = Path(path)
    suffix = candidate.suffix.lower()
    try:
        data = candidate.read_bytes()[:8192]
    except OSError as exc:
        return FileRoleDetection(str(candidate), "unknown", 0.0, True, f"unreadable:{exc.__class__.__name__}")

    magic = _detect_magic(candidate, data)
    if magic is not None:
        return magic

    text = data.decode("utf-8", errors="replace")
    lines = [line.rstrip("\n\r") for line in text.splitlines()[:40] if line.strip()]
    if suffix in {".fastq", ".fq"} or _looks_like_fastq(lines):
        if _looks_like_fastq(lines):
            return FileRoleDetection(str(candidate), "fastq", 0.95, False, "extension/content:fastq")
        return FileRoleDetection(str(candidate), "unknown", 0.2, True, "extension:fastq_without_four_line_record")
    if suffix in {".gff", ".gff3", ".gtf"} or _looks_like_gff_gtf(lines):
        if _looks_like_gff_gtf(lines):
            return FileRoleDetection(str(candidate), "gff_gtf", 0.9, False, "extension/content:gff_gtf")
        return FileRoleDetection(str(candidate), "unknown", 0.2, True, "extension:gff_gtf_without_features")
    if suffix == ".vcf" or _looks_like_vcf(lines):
        if _looks_like_vcf(lines):
            return FileRoleDetection(str(candidate), "vcf", 0.95, False, "content:vcf_header")
        return FileRoleDetection(str(candidate), "unknown", 0.2, True, "extension:vcf_without_header")
    if suffix in {".fa", ".fasta", ".faa", ".fna"} or _looks_like_fasta(lines):
        return _detect_fasta_role(candidate, lines)
    if suffix in {".csv", ".tsv", ".txt"}:
        table_role = _detect_table_role(candidate, text)
        if table_role is not None:
            return table_role
    return FileRoleDetection(str(candidate), "unknown", 0.0, True, "no_supported_extension_magic_or_content")


def detect_roles(paths: list[str | Path]) -> list[FileRoleDetection]:
    return [detect_file_role(path) for path in paths]


def route_eligibility(detections: list[FileRoleDetection]) -> dict[str, dict[str, object]]:
    has_count_matrix = any(item.role == "count_matrix" and not item.ambiguous for item in detections)
    has_sample_sheet = any(item.role == "sample_sheet" and not item.ambiguous for item in detections)
    result: dict[str, dict[str, object]] = {}
    for detection in detections:
        routed = _route_flags(detection.role, has_count_matrix=has_count_matrix, has_sample_sheet=has_sample_sheet)
        if detection.ambiguous:
            routed = {"local": False, "galaxy": False, "optional_executor": False}
        entry = result.setdefault(
            detection.role,
            {"local": False, "galaxy": False, "optional_executor": False, "paths": [], "ambiguous": False},
        )
        entry["local"] = bool(entry["local"] or routed["local"])
        entry["galaxy"] = bool(entry["galaxy"] or routed["galaxy"])
        entry["optional_executor"] = bool(entry["optional_executor"] or routed["optional_executor"])
        entry["ambiguous"] = bool(entry["ambiguous"] or detection.ambiguous)
        paths = entry["paths"]
        if isinstance(paths, list):
            paths.append(detection.path)
    return result


def _detect_magic(path: Path, data: bytes) -> FileRoleDetection | None:
    if data.startswith(b"BAM\1"):
        return FileRoleDetection(str(path), "bam", 0.99, False, "magic:bam")
    if path.suffix.lower() == ".bam" and data.startswith(b"\x1f\x8b"):
        return FileRoleDetection(str(path), "bam", 0.85, False, "extension:gzip_wrapped_bam")
    if path.suffix.lower() == ".h5ad" and data.startswith(b"\x89HDF\r\n\x1a\n"):
        return FileRoleDetection(str(path), "anndata_h5ad", 0.95, False, "extension/magic:hdf5_h5ad")
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return FileRoleDetection(str(path), "image", 0.98, False, "magic:png")
    if data.startswith(b"\xff\xd8\xff"):
        return FileRoleDetection(str(path), "image", 0.98, False, "magic:jpeg")
    if data.startswith((b"II*\x00", b"MM\x00*")):
        return FileRoleDetection(str(path), "image", 0.98, False, "magic:tiff")
    return None


def _looks_like_fastq(lines: list[str]) -> bool:
    return len(lines) >= 4 and lines[0].startswith("@") and lines[2].startswith("+")


def _looks_like_gff_gtf(lines: list[str]) -> bool:
    if any(line.startswith("##gff-version") for line in lines):
        return True
    for line in lines:
        if line.startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) == 9 and fields[2] and fields[8]:
            return True
    return False


def _looks_like_vcf(lines: list[str]) -> bool:
    return any(line.startswith("##fileformat=VCF") for line in lines[:5])


def _looks_like_fasta(lines: list[str]) -> bool:
    return bool(lines and lines[0].startswith(">"))


def _detect_fasta_role(path: Path, lines: list[str]) -> FileRoleDetection:
    if not _looks_like_fasta(lines):
        return FileRoleDetection(str(path), "unknown", 0.2, True, "extension:fasta_without_header")
    sequence = "".join(line.strip() for line in lines if line and not line.startswith(">")).upper()
    if not sequence or not re.fullmatch(r"[A-Z*.-]+", sequence):
        return FileRoleDetection(str(path), "unknown", 0.2, True, "content:fasta_sequence_missing_or_invalid")
    residue_set = {char for char in sequence if char.isalpha()}
    dna_set = set("ACGTRYSWKMBDHVN")
    amino_acid_only = set("EFILPQZ")
    if residue_set & amino_acid_only:
        return FileRoleDetection(str(path), "protein_fasta", 0.92, False, "content:amino_acid_residues")
    if residue_set <= dna_set:
        ambiguous = len(sequence.replace("N", "")) < 20 and path.suffix.lower() not in {".fna"}
        confidence = 0.65 if ambiguous else 0.88
        return FileRoleDetection(str(path), "genome_fasta", confidence, ambiguous, "content:nucleotide_residues")
    return FileRoleDetection(str(path), "unknown", 0.3, True, "content:mixed_fasta_alphabet")


def _detect_table_role(path: Path, text: str) -> FileRoleDetection | None:
    rows = _table_rows(text)
    if len(rows) < 2:
        return None
    header = [cell.strip().lower() for cell in rows[0]]
    if _looks_like_sample_sheet(header):
        return FileRoleDetection(str(path), "sample_sheet", 0.9, False, "content:sample_condition_header")
    if _looks_like_count_matrix(header, rows[1:]):
        return FileRoleDetection(str(path), "count_matrix", 0.88, False, "content:numeric_feature_matrix")
    return None


def _table_rows(text: str) -> list[list[str]]:
    sample = "\n".join(line for line in text.splitlines()[:40] if line.strip())
    if not sample:
        return []
    delimiter = "\t" if sample.count("\t") >= sample.count(",") else ","
    reader = csv.reader(io.StringIO(sample), delimiter=delimiter)
    return [row for row in reader if row]


def _looks_like_sample_sheet(header: list[str]) -> bool:
    normalized = {re.sub(r"[^a-z0-9]+", "_", cell).strip("_") for cell in header}
    has_sample = bool({"sample", "sample_id", "sample_name", "run", "run_accession"} & normalized)
    has_group = bool({"condition", "group", "treatment", "phenotype", "batch"} & normalized)
    return has_sample and has_group


def _looks_like_count_matrix(header: list[str], data_rows: list[list[str]]) -> bool:
    if len(header) < 2 or not data_rows:
        return False
    first = re.sub(r"[^a-z0-9]+", "_", header[0]).strip("_")
    feature_header = first in {"gene", "gene_id", "feature", "feature_id", "transcript", "id"} or "gene" in first or "feature" in first
    numeric_rows = 0
    for row in data_rows[:10]:
        if len(row) < 2:
            continue
        values = row[1:]
        if values and all(_is_number(value) for value in values):
            numeric_rows += 1
    return feature_header and numeric_rows >= max(1, min(2, len(data_rows)))


def _is_number(value: str) -> bool:
    try:
        float(str(value).strip())
    except ValueError:
        return False
    return True


def _route_flags(role: str, *, has_count_matrix: bool, has_sample_sheet: bool) -> dict[str, bool]:
    if role == "protein_fasta":
        return {"local": True, "galaxy": False, "optional_executor": True}
    if role == "genome_fasta":
        return {"local": False, "galaxy": True, "optional_executor": True}
    if role in {"fastq", "bam", "gff_gtf", "vcf", "anndata_h5ad", "image"}:
        return {"local": False, "galaxy": True, "optional_executor": True}
    if role in {"count_matrix", "sample_sheet"}:
        paired = has_count_matrix and has_sample_sheet
        return {"local": False, "galaxy": paired, "optional_executor": paired}
    return {"local": False, "galaxy": False, "optional_executor": False}
