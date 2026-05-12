from __future__ import annotations

import re
from typing import Any


ORGANISM_BRACKET_RE = re.compile(r"\s+\[([^\[\]]+)\]\s*$")
UNIPROT_OS_RE = re.compile(r"\sOS=([^=]+?)(?:\sOX=|\sGN=|\sPE=|\sSV=|$)")
ACCESSION_PREFIX_RE = re.compile(r"^(?:sp|tr|gb|ref|emb|dbj|pdb)\|[^|]+\|", re.IGNORECASE)
EVIDENCE_TAG_RE = re.compile(r"\{[^{}]*\}")


def first_blast_title(raw_title: str | None) -> str:
    if not raw_title:
        return ""
    text = raw_title.strip().lstrip(">")
    return re.split(r"\s+>\s*", text, maxsplit=1)[0].strip()


def extract_organism(raw_title: str | None) -> str | None:
    title = first_blast_title(raw_title)
    os_match = UNIPROT_OS_RE.search(title)
    if os_match:
        return clean_label(os_match.group(1), strip_organism=False)
    bracket_match = ORGANISM_BRACKET_RE.search(title)
    if bracket_match:
        return clean_label(bracket_match.group(1), strip_organism=False)
    return None


def extract_accession(hit_id: str | None, accession: str | None) -> str | None:
    if accession:
        return accession.strip()
    if not hit_id:
        return None
    pieces = [piece for piece in hit_id.split("|") if piece]
    if len(pieces) >= 2 and pieces[0].lower() in {"sp", "tr", "gb", "ref", "emb", "dbj", "pdb"}:
        return pieces[1]
    return hit_id.strip() or None


def clean_label(value: Any, *, max_length: int = 160, strip_organism: bool = True) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    text = first_blast_title(text)
    text = ACCESSION_PREFIX_RE.sub("", text)
    text = EVIDENCE_TAG_RE.sub("", text)
    text = text.replace("_", " ")
    text = re.sub(r"^[A-Z0-9]+(?:\s+[A-Z0-9]+)?\s+(?=(?:RecName|AltName|SubName):)", "", text)
    text = re.sub(r"\b(?:RecName|AltName|SubName):\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\bFull=", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\bShort=", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\bContains:\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\bFlags:\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\bEC=\S+", "", text)
    text = re.sub(r"\sOS=.+$", " ", text)
    text = re.sub(r"\s(?:OX|GN|PE|SV)=\S+", " ", text)
    if strip_organism:
        text = ORGANISM_BRACKET_RE.sub("", text)
    text = text.replace(";", " ")
    text = re.sub(r"\s+", " ", text).strip(" ,.;:-")
    text = _collapse_name_noise(text)
    if not text:
        return ""
    if len(text) <= max_length:
        return text
    truncated = text[:max_length].rsplit(" ", 1)[0].strip(" ,.;:-")
    return truncated or text[:max_length].strip(" ,.;:-")


def canonical_protein_name(value: Any, *, max_length: int = 160) -> str:
    return clean_label(value, max_length=max_length)


def functional_signature(value: Any) -> str:
    text = clean_label(value, strip_organism=True).lower()
    if not text:
        return ""
    signatures = (
        ("insulin", ("insulin", "insulin-like peptide")),
        ("hemoglobin", ("hemoglobin", "haemoglobin", "globin", "oxygen transport", "heme protein")),
        ("p53", ("tp53", "p53", "tumor suppressor")),
        ("ras_gtpase", ("ras", "gtpase", "gtp-binding", "gtp binding")),
        ("kinase", ("kinase",)),
        ("phosphatase", ("phosphatase",)),
        ("protease", ("protease", "peptidase")),
        ("helicase", ("helicase",)),
        ("polymerase", ("polymerase",)),
        ("transporter", ("transporter", "transport protein")),
        ("receptor", ("receptor",)),
        ("transcription_factor", ("transcription factor", "dna-binding", "dna binding")),
        ("fluorescent_protein", ("gfp", "green fluorescent", "fluorescent protein", "chromophore")),
    )
    for signature, markers in signatures:
        if any(marker in text for marker in markers):
            return signature
    words = [
        word
        for word in re.findall(r"[a-z0-9]+", text)
        if word
        not in {
            "protein",
            "putative",
            "uncharacterized",
            "isoform",
            "precursor",
            "chain",
            "subunit",
            "family",
            "domain",
            "containing",
            "like",
            "homolog",
            "fragment",
        }
    ]
    return "_".join(words[:3])


def clean_sentence(value: Any, *, max_length: int = 280) -> str:
    text = " ".join(str(value or "").split())
    text = EVIDENCE_TAG_RE.sub("", text).strip()
    if "." in text:
        text = text.split(".", 1)[0].strip() + "."
    if len(text) > max_length:
        text = text[:max_length].rsplit(" ", 1)[0].strip(" ,.;:-") + "."
    return text


def _collapse_name_noise(text: str) -> str:
    if not text:
        return text
    words = text.split()
    if not words:
        return text
    base = words[0]
    if len(base) >= 3:
        escaped = re.escape(base)
        # UniProt "Contains" fields often expand a mature precursor into chain
        # fragments. Keep the canonical product name and precursor cue.
        text = re.sub(
            rf"\b{escaped}\s+(?:[A-Z]|[A-Za-z]+)\s+chain\b",
            " ",
            text,
            flags=re.IGNORECASE,
        )
        text = re.sub(rf"\b({escaped})\s+\1\b", r"\1", text, flags=re.IGNORECASE)
    text = re.sub(r"\b([A-Za-z][A-Za-z0-9-]*)\s+\1\b", r"\1", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(?:mature|processed)\s+protein\b", "protein", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+", " ", text).strip(" ,.;:-")
    # If cleanup leaves only chain fragments before a precursor cue, avoid a
    # misleading chain-centric display name.
    text = re.sub(r"\b(?:[A-Z]|[A-Za-z]+)\s+chain\s+(Precursor)$", r"\1", text, flags=re.IGNORECASE)
    return text


def classify_domain_feature(domain: dict[str, Any]) -> str:
    declared = domain.get("evidence_class")
    if declared in {"core_functional_domain", "supporting_feature", "preprocessing_or_localization_feature"}:
        return str(declared)
    blob = " ".join(
        str(domain.get(key) or "")
        for key in ("id", "name", "description", "type", "signature")
    ).lower()
    preprocessing_markers = (
        "signal peptide",
        "signal-peptide",
        "n-region",
        "c-region",
        "h-region",
        "transmembrane",
        "transit peptide",
        "propeptide",
        "cleavage site",
        "low complexity",
        "coiled coil",
        "coiled-coil",
        "disordered",
        "localization",
        "topogenic",
    )
    if any(marker in blob for marker in preprocessing_markers):
        return "preprocessing_or_localization_feature"
    functional_markers = (
        "kinase",
        "phosphatase",
        "protease",
        "peptidase",
        "helicase",
        "polymerase",
        "transferase",
        "dehydrogenase",
        "oxidoreductase",
        "hydrolase",
        "ligase",
        "isomerase",
        "atpase",
        "gtpase",
        "p-loop",
        "binding",
        "receptor",
        "transporter",
        "channel",
        "heme",
        "chromophore",
        "fluorescent",
        "fluorescence",
        "gfp",
        "green fluorescent",
        "homeobox",
        "zinc finger",
        "dna-binding",
        "rna-binding",
    )
    if any(marker in blob for marker in functional_markers):
        return "core_functional_domain"
    return "supporting_feature"
