from __future__ import annotations

import re

from bioagent.databases.base import ConnectorExecution, TaskContext
from bioagent.databases.schemas import EvidenceBundle
from bioagent.pipeline.input_parser import parse_input


def classify_task(raw_input: str) -> TaskContext:
    normalized = " ".join(raw_input.split())
    lowered = normalized.lower()
    try:
        parsed = parse_input(normalized)
    except ValueError:
        parsed = None
    accessions = _extract_accessions(normalized)

    if _looks_like_gene_symbol(normalized):
        biological_object = "gene"
        task_intent = "gene_metadata"
    elif parsed is not None and parsed.sequence is not None:
        biological_object = "sequence"
        if any(term in lowered for term in ("domain", "motif", "pfam", "cdd")):
            task_intent = "domain_annotation"
        elif any(term in lowered for term in ("structure", "pdb", "fold")):
            task_intent = "structure_lookup"
        else:
            task_intent = "homology_search"
    elif re.search(r"\bGSE\d+\b", normalized, flags=re.IGNORECASE):
        biological_object = "dataset"
        task_intent = "expression_dataset_lookup"
    elif any(term in lowered for term in ("arrayexpress", "expression atlas", "expression dataset", "rnaseq", "rna-seq")):
        biological_object = "dataset"
        task_intent = "expression_dataset_lookup"
    elif _looks_broad_paper_evidence_question(normalized, lowered, parsed, accessions):
        biological_object = "unknown"
        task_intent = "paper_evidence_collection"
    elif any(term in lowered for term in ("domain", "motif", "architecture", "pfam", "cdd", "prosite", "smart", "tigrfam", "bacterial family", "prokaryotic family", "operon-associated")):
        biological_object = "protein" if any(term in lowered for term in ("protein", "signaling", "extracellular")) else "gene"
        task_intent = "domain_annotation"
    elif any(term in lowered for term in ("mirna", "microrna", "lncrna", "noncode", "rfam", "ncrna")):
        biological_object = "transcript"
        task_intent = "noncoding_rna_lookup"
    elif any(term in lowered for term in ("enzyme", "kinetics", "substrate", "catalytic", " ec ", "ec:", "brenda", "cazy", "merops", "protease", "peptidase", "caspase", "glycosyl", "carbohydrate-active", "cell wall")):
        biological_object = "protein" if any(term in lowered for term in ("protein", "enzyme")) else "gene"
        task_intent = "enzyme_function_lookup"
    elif any(term in lowered for term in ("ortholog", "orthology", "eggnog", "panther family", "orthologous matrix")) or re.search(r"\boma\b", lowered):
        biological_object = "protein" if any(term in lowered for term in ("protein", "uniprot")) else "gene"
        task_intent = "orthology_lookup"
    elif any(term in lowered for term in ("interaction", "interactome", "network", "string-db", "biogrid")):
        biological_object = "protein" if any(term in lowered for term in ("protein", "uniprot")) else "gene"
        task_intent = "interaction_network_lookup"
    elif any(term in lowered for term in ("locus", "coordinate", "track", "browser", "ucsc", "genome region")):
        biological_object = "gene" if any(term in lowered for term in ("gene", "locus")) else "organism"
        task_intent = "genome_browser_lookup"
    elif any(term in lowered for term in ("pathway", "metabolism", "reactome", "kegg", "organism-specific pathway", "biocyc", "metabolic map", "strain pathway")):
        biological_object = "pathway"
        task_intent = "pathway_lookup"
    elif any(term in lowered for term in ("ena", "ddbj", "european nucleotide archive", "japanese archive")):
        biological_object = "accession"
        task_intent = "sequence_lookup"
    elif any(term in lowered for term in ("scop", "superfamily", "structural class", "fold family")):
        biological_object = "protein"
        task_intent = "structure_lookup"
    elif parsed is not None and parsed.kind.value == "accession":
        biological_object = "accession"
        if normalized.upper().startswith(("NP_", "XP_", "WP_", "YP_", "P", "Q", "O")):
            task_intent = "protein_function"
        else:
            task_intent = "sequence_lookup"
    elif any(term in lowered for term in ("protein function", "protein annotation", "uniprot")):
        biological_object = "protein"
        task_intent = "protein_function"
    elif any(term in lowered for term in ("gene", "ensembl", "symbol")) or " " not in normalized:
        biological_object = "gene"
        task_intent = "gene_metadata"
    else:
        biological_object = "unknown"
        task_intent = "paper_evidence_collection"

    return TaskContext(
        raw_input=raw_input,
        biological_object=biological_object,
        task_intent=task_intent,
        normalized_query=normalized,
        sequence_type=parsed.sequence_type.value if parsed is not None and parsed.sequence_type else None,
        accessions=accessions,
        metadata={"query_kind": parsed.kind.value if parsed is not None else "free_text"},
    )


def route_task(task: TaskContext, registry) -> list[ConnectorExecution]:
    ranked = registry.rank_for_task(task)
    ranked = _apply_overlap_groups(task, ranked)
    ranked = ranked[: _max_connectors_for_task(task)]
    fallback_tools = [connector.name for _, connector in ranked[1:4]]
    return [
        ConnectorExecution(
            connector_name=connector.name,
            score=score,
            reason=_route_reason(task, connector.name),
            fallback_tools=[item for item in fallback_tools if item != connector.name],
            risks=_route_risks(task),
        )
        for score, connector in ranked
    ]


def collect_database_evidence(task: TaskContext, registry) -> EvidenceBundle:
    bundle = EvidenceBundle(task_context=task)
    planned = route_task(task, registry)
    bundle.planned_connectors = [item.connector_name for item in planned]
    for item in planned:
        connector = registry.by_name(item.connector_name)
        if connector is None:
            continue
        query = connector.prepare_query(task)
        query.route_reason = item.reason
        query.confidence = round(float(item.score), 3)
        query.fallback_tools = list(item.fallback_tools)
        query.risks = list(item.risks)
        raw_result = connector.submit(query)
        parsed = connector.parse(raw_result)
        parsed.query = query.normalized_query
        parsed = connector.normalize(parsed)
        validation = connector.validate(parsed)
        parsed.warnings.extend(validation.warnings)
        if validation.valid:
            bundle.add_result(parsed)
        else:
            bundle.warnings.extend(validation.errors)
    return bundle


def _extract_accessions(value: str) -> list[str]:
    return re.findall(
        r"\b(?:GSE\d+|PRJNA\d+|SRR\d+|ENSG\d+|ENST\d+|ENSP\d+|[A-Z]{1,2}_\d+(?:\.\d+)?|[OPQ][0-9][A-Z0-9]{3}[0-9])\b",
        value,
        flags=re.IGNORECASE,
    )


def _looks_like_gene_symbol(value: str) -> bool:
    candidate = value.strip()
    if " " in candidate or len(candidate) > 12:
        return False
    if re.fullmatch(r"[A-Za-z0-9-]{2,10}", candidate) is None:
        return False
    if re.fullmatch(r"[A-Z]{1,5}\d{1,4}", candidate) is not None:
        return True
    return candidate.isalpha()


def _looks_broad_paper_evidence_question(normalized: str, lowered: str, parsed, accessions: list[str]) -> bool:
    if len(normalized.split()) < 12:
        return False
    if accessions:
        return False
    if parsed is not None and (parsed.sequence is not None or parsed.kind.value == "accession"):
        return False
    if _has_specific_gene_or_protein_target(normalized):
        return False
    broad_terms = (
        "workflow",
        "literature",
        "evidence",
        "research",
        "public",
        "studies",
        "trait",
        "traits",
        "panomics",
        "pangenome",
        "pan-genomics",
        "multi-omics",
        "machine-learning",
        "machine learning",
    )
    return any(term in lowered for term in broad_terms)


def _has_specific_gene_or_protein_target(normalized: str) -> bool:
    exclusions = {
        "BLAST",
        "CDD",
        "DNA",
        "ENA",
        "FASTA",
        "FASTQ",
        "GEO",
        "GWAS",
        "HMMER",
        "INTERPRO",
        "NCBI",
        "PAV",
        "PFAM",
        "QTL",
        "RNA",
        "RNA-SEQ",
        "SNP",
        "SV",
        "TE",
    }
    for match in re.finditer(r"\b[A-Z][A-Z0-9-]{1,15}\b", normalized):
        token = match.group(0)
        if token in exclusions:
            continue
        if re.fullmatch(r"[A-Z]{1,5}\d{0,4}", token) is not None:
            return True
    return False


def _max_connectors_for_task(task: TaskContext) -> int:
    limits = {
        "gene_metadata": 3,
        "sequence_lookup": 3,
        "protein_function": 5,
        "homology_search": 1,
        "domain_annotation": 5,
        "structure_lookup": 3,
        "pathway_lookup": 3,
        "orthology_lookup": 3,
        "interaction_network_lookup": 2,
        "enzyme_function_lookup": 3,
        "genome_browser_lookup": 2,
        "expression_dataset_lookup": 2,
        "noncoding_rna_lookup": 3,
        "paper_evidence_collection": 3,
    }
    return limits.get(task.task_intent, 3)


def _apply_overlap_groups(task: TaskContext, ranked: list[tuple[float, object]]) -> list[tuple[float, object]]:
    if not ranked:
        return ranked
    grouped_limits = {
        "nucleotide_archives": 3 if task.task_intent == "sequence_lookup" else 99,
        "structural_classification": 2 if task.task_intent == "structure_lookup" else 99,
        "orthology_secondary": 3 if task.task_intent == "orthology_lookup" else 99,
        "pathway_secondary": 3 if task.task_intent == "pathway_lookup" else 99,
        "domain_specialists": 5 if task.task_intent == "domain_annotation" else 99,
    }
    counts: dict[str, int] = {}
    filtered: list[tuple[float, object]] = []
    for score, connector in ranked:
        group = getattr(connector, "overlap_group", None)
        if not group:
            filtered.append((score, connector))
            continue
        limit = grouped_limits.get(group, 99)
        current = counts.get(group, 0)
        if current >= limit:
            continue
        counts[group] = current + 1
        filtered.append((score, connector))
    return filtered


def _route_reason(task: TaskContext, connector_name: str) -> str:
    return (
        f"Selected {connector_name} because the input was classified as {task.biological_object} "
        f"for {task.task_intent}, and this connector is ranked among the best available matches."
    )


def _route_risks(task: TaskContext) -> list[str]:
    risks: list[str] = []
    if task.biological_object == "accession":
        risks.append("accession may be obsolete or ambiguous across databases")
    if task.biological_object in {"gene", "protein"}:
        risks.append("aliases or species context may shift the best match")
    if task.task_intent in {"interaction_network_lookup", "orthology_lookup", "pathway_lookup"}:
        risks.append("predicted or cross-species evidence may need conservative interpretation")
    return risks
