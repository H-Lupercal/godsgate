from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

from bioagent.config import RetrievalSettings, Settings
from bioagent.databases import build_database_service
from bioagent.databases.schemas import from_pipeline_sequence
from bioagent.integrations.ensembl import EnsemblClient
from bioagent.integrations.local_mirror import LocalMirrorClient
from bioagent.integrations.ncbi import NCBIClient
from bioagent.integrations.uniprot import UniProtClient
from bioagent.models import EntityEvidence, IdentifierKind, PipelineInput, QueryKind, SequenceRecord, SequenceType, to_jsonable
from bioagent.pipeline.preprocessing import preprocess_sequence


@dataclass
class _Candidate:
    source_name: str
    record: SequenceRecord
    score: int


class OrganismHintRequiredError(LookupError):
    def __init__(self, query: str) -> None:
        self.query = query
        self.hint = (
            f"'{query}' can refer to multiple organisms. Re-run with an organism hint, "
            f"for example '{query} [Homo sapiens]' or '{query} [Mus musculus]'."
        )
        super().__init__(self.hint)


class InvalidIdentifierError(LookupError):
    def __init__(self, query: str, reason: str | None = None) -> None:
        self.query = query
        self.reason = reason or "invalid_identifier"
        message = f"'{query}' is not a valid supported biological identifier."
        if self.reason == "malformed_ensembl_identifier":
            message = f"'{query}' looks like an Ensembl identifier, but its format is invalid."
        elif self.reason == "malformed_refseq_identifier":
            message = f"'{query}' looks like a RefSeq identifier, but its format is invalid."
        self.hint = (
            message
            + " Use a valid gene symbol with an organism hint, a valid accession, or a FASTA/raw sequence."
        )
        super().__init__(self.hint)


@dataclass
class RetrievalOrchestrator:
    settings: RetrievalSettings
    default_organism: str
    settings_root: Settings | None = None

    def __post_init__(self) -> None:
        self.local_mirror = LocalMirrorClient(self.settings.local_mirror_root)
        self.ncbi = NCBIClient(timeout_seconds=self.settings.timeout_seconds, email=self.settings.email)
        self.ensembl = EnsemblClient(timeout_seconds=self.settings.timeout_seconds)
        self.uniprot = UniProtClient(timeout_seconds=self.settings.timeout_seconds)
        if self.settings_root is None:
            self.settings_root = Settings(retrieval=self.settings)
        self.database_service = build_database_service(self.settings_root)

    def resolve(
        self,
        parsed_input: PipelineInput,
        strategy: str | None = None,
        sources: list[str] | None = None,
    ) -> SequenceRecord:
        if parsed_input.sequence:
            record = SequenceRecord(
                identifier=parsed_input.header or parsed_input.query,
                sequence=parsed_input.sequence,
                sequence_type=parsed_input.sequence_type,
                source="user_input",
                metadata={"normalization": self._normalization_metadata(parsed_input, None, "direct_input", [])},
            )
            return record
        if parsed_input.kind == QueryKind.FREE_TEXT or parsed_input.is_natural_language:
            raise LookupError(f"Unable to resolve sequence for input '{parsed_input.query}'.")
        if parsed_input.identifier_issue:
            raise InvalidIdentifierError(parsed_input.query, parsed_input.identifier_issue)
        if parsed_input.kind == QueryKind.ACCESSION:
            record = self.fetch_accession(
                parsed_input.query,
                identifier_kind=parsed_input.identifier_kind,
                strategy=strategy,
                sources=sources,
            )
        else:
            if not parsed_input.organism_hint:
                raise OrganismHintRequiredError(parsed_input.query)
            preferred_organism = _normalize_organism_hint(parsed_input.organism_hint)
            organism_basis = "user_supplied_hint"
            organism_ambiguous = False
            record = None
            for symbol_variant, organism_variant, basis_variant, ambiguous_variant in _gene_symbol_resolution_candidates(
                parsed_input.query,
                self.default_organism,
                organism_hint=parsed_input.organism_hint,
            ):
                record = self.fetch_gene_symbol(
                    symbol_variant,
                    organism_variant,
                    strategy=strategy,
                    sources=sources,
                )
                if record is not None:
                    preferred_organism = organism_variant
                    organism_basis = basis_variant
                    organism_ambiguous = ambiguous_variant
                    if symbol_variant != parsed_input.query:
                        record.annotations = dict(record.annotations or {})
                        record.annotations.setdefault("query_gene_symbol", parsed_input.query)
                    break
        if record:
            if parsed_input.kind == QueryKind.GENE_SYMBOL:
                record.metadata = dict(record.metadata or {})
                record.metadata["organism_selection"] = {
                    "selected_organism": _canonical_organism_name(record.organism) or preferred_organism.replace("_", " "),
                    "basis": organism_basis,
                    "ambiguous": organism_ambiguous,
                }
            normalized = self._normalize_record(record, parsed_input, strategy=strategy, sources=sources)
            if normalized.sequence_type == SequenceType.UNKNOWN or _looks_like_error_payload(normalized):
                raise LookupError(f"Unable to resolve sequence for input '{parsed_input.query}'.")
            return normalized

        if not self.settings.enabled and not self.settings.remote_fallback:
            raise RuntimeError("Retrieval is disabled and the input did not include a raw sequence.")
        raise LookupError(f"Unable to resolve sequence for input '{parsed_input.query}'.")

    def fetch_accession(
        self,
        accession: str,
        identifier_kind: IdentifierKind = IdentifierKind.UNKNOWN,
        strategy: str | None = None,
        sources: list[str] | None = None,
    ) -> SequenceRecord | None:
        policy = (self.settings.cache_policy or "refresh_on_stale").lower()
        store = (
            (lambda record: self.local_mirror.store_accession_snapshot(accession, record))
            if policy == "immutable_snapshot"
            else (lambda record: self.local_mirror.store_accession(accession, record))
        )
        return self._fetch_with_strategy(
            key=accession,
            loaders={
                "local_mirror": lambda key: self.local_mirror.fetch_accession(key),
                "ncbi": self.ncbi.fetch_accession,
                "ensembl": self.ensembl.fetch_accession,
                "uniprot": self.uniprot.fetch_accession,
            },
            local_store=store,
            router_loader=lambda key, allowed_sources=None: self._fetch_via_database_router(
                key,
                identifier_kind=identifier_kind,
                allowed_sources=allowed_sources,
            ),
            strategy=strategy,
            sources=sources,
            score_record=lambda record: _candidate_score(
                record,
                expected_target=_expected_target_for_identifier(identifier_kind),
                organism=None,
                gene_symbol=None,
            ),
        )

    def fetch_gene_symbol(
        self,
        gene_symbol: str,
        organism: str,
        strategy: str | None = None,
        sources: list[str] | None = None,
    ) -> SequenceRecord | None:
        policy = (self.settings.cache_policy or "refresh_on_stale").lower()
        store = (
            (lambda record: self.local_mirror.store_gene_symbol_snapshot(gene_symbol, organism, record))
            if policy == "immutable_snapshot"
            else (lambda record: self.local_mirror.store_gene_symbol(gene_symbol, organism, record))
        )
        return self._fetch_with_strategy(
            key=gene_symbol,
            loaders={
                "local_mirror": lambda key: self.local_mirror.fetch_gene_symbol(key, organism),
                "ncbi": lambda key: self.ncbi.fetch_gene_symbol(key, organism),
                "ensembl": lambda key: self.ensembl.fetch_gene_symbol(key, organism),
                "uniprot": lambda key: self.uniprot.fetch_gene_symbol(key, organism),
            },
            local_store=store,
            router_loader=lambda key, allowed_sources=None: self._fetch_via_database_router(
                key,
                identifier_kind=IdentifierKind.GENE_SYMBOL,
                allowed_sources=allowed_sources,
            ),
            strategy=strategy,
            sources=sources,
            score_record=lambda record: _candidate_score(
                record,
                expected_target="protein",
                organism=organism.replace("_", " "),
                gene_symbol=gene_symbol,
                species_bias_organism=_species_bias_organism(gene_symbol),
            ),
        )

    def _fetch_with_strategy(
        self,
        key: str,
        loaders: dict[str, Callable[[str], SequenceRecord | None]],
        local_store,
        router_loader: Callable[[str, set[str] | None], SequenceRecord | None] | None = None,
        strategy: str | None = None,
        sources: list[str] | None = None,
        score_record: Callable[[SequenceRecord], int | None] | None = None,
    ) -> SequenceRecord | None:
        policy = (self.settings.cache_policy or "refresh_on_stale").lower()
        ttl_seconds = int(self.settings.cache_ttl_seconds or 0)

        ordered = self._ordered_sources(strategy, sources)
        # strict_offline never attempts remote sources
        if policy == "strict_offline":
            ordered = [name for name in ordered if name == "local_mirror"]
        local_preferred = bool(ordered) and ordered[0] == "local_mirror"

        local_record: SequenceRecord | None = None
        if "local_mirror" in ordered:
            local_record = loaders.get("local_mirror")(key) if loaders.get("local_mirror") else None
            if local_record and score_record and score_record(local_record) is None:
                local_record = None
            if local_record and policy == "strict_offline":
                return local_record
            if local_record and policy == "immutable_snapshot" and local_preferred:
                return local_record
            if local_record and policy == "refresh_on_stale" and local_preferred and not _is_stale(local_record, ttl_seconds):
                return local_record
            if local_record and policy == "refresh_on_stale" and local_preferred and _is_stale(local_record, ttl_seconds):
                # Force a remote refresh attempt before falling back to stale cache.
                ordered = [name for name in ordered if name != "local_mirror"] + ["local_mirror"]

        router_attempted = False
        best_candidate: _Candidate | None = None
        allowed_router_sources = _allowed_remote_sources(sources)
        for source_name in ordered:
            loader = loaders.get(source_name)
            if loader is None:
                continue
            if source_name != "local_mirror" and not self.settings.enabled:
                continue
            if source_name != "local_mirror" and not self.settings.remote_fallback:
                continue
            if source_name != "local_mirror" and router_loader is not None and not router_attempted:
                router_attempted = True
                routed = router_loader(key, allowed_router_sources)
                candidate = self._candidate_from_record("database_router", routed, score_record)
                if candidate and (best_candidate is None or candidate.score > best_candidate.score):
                    best_candidate = candidate
            if source_name == "local_mirror":
                record = local_record
            else:
                record = loader(key)
            candidate = self._candidate_from_record(source_name, record, score_record)
            if candidate and (best_candidate is None or candidate.score > best_candidate.score):
                best_candidate = candidate

        if best_candidate:
            if best_candidate.source_name not in {"local_mirror", "database_router"}:
                self._persist_remote_record(best_candidate.record, local_record, local_store, policy)
            return best_candidate.record
        return None

    def _candidate_from_record(
        self,
        source_name: str,
        record: SequenceRecord | None,
        score_record: Callable[[SequenceRecord], int | None] | None,
    ) -> _Candidate | None:
        if record is None:
            return None
        score = score_record(record) if score_record else 1
        if score is None:
            return None
        return _Candidate(source_name=source_name, record=record, score=score)

    def _persist_remote_record(self, record: SequenceRecord, local_record: SequenceRecord | None, local_store, policy: str) -> None:
        if not self.settings.persist_remote_results:
            return
        if policy == "immutable_snapshot":
            # only persist when missing (no overwrite)
            if local_record is None:
                local_store(record)
        elif policy != "strict_offline":
            local_store(record)

    def _ordered_sources(self, strategy: str | None, sources: list[str] | None) -> list[str]:
        selected_sources = list(sources or ["local_mirror", "ncbi", "ensembl", "uniprot"])
        normalized_strategy = (strategy or self._default_strategy()).lower()
        local_sources = [name for name in selected_sources if name == "local_mirror"]
        remote_sources = [name for name in selected_sources if name != "local_mirror"]

        if normalized_strategy == "local_only":
            return local_sources
        if normalized_strategy == "remote_only":
            return remote_sources
        if normalized_strategy == "remote_first":
            return remote_sources + local_sources
        return local_sources + remote_sources

    def _default_strategy(self) -> str:
        return "local_first" if self.settings.prefer_local_mirror else "remote_first"

    def _fetch_via_database_router(
        self,
        raw_input: str,
        identifier_kind: IdentifierKind = IdentifierKind.UNKNOWN,
        allowed_sources: set[str] | None = None,
    ) -> SequenceRecord | None:
        database_settings = self.settings_root.databases if self.settings_root else None
        if not database_settings or not database_settings.enabled or not database_settings.route_retrieval:
            return None
        bundle = self.database_service.collect_database_evidence(raw_input)
        for source in bundle.source_records:
            source_name = _database_source_name(source)
            if allowed_sources is not None and source_name not in allowed_sources:
                continue
            if source_name == "uniprot":
                record = self.uniprot.fetch_accession(source.accessions[0]) if source.accessions else self.uniprot.fetch_gene_symbol(raw_input, self.default_organism)
            elif source_name == "ensembl":
                record = self.ensembl.fetch_accession(source.accessions[0]) if source.accessions else self.ensembl.fetch_gene_symbol(raw_input, self.default_organism)
            else:
                record = self.ncbi.fetch_accession(source.accessions[0]) if source.accessions else self.ncbi.fetch_gene_symbol(raw_input, self.default_organism)
            if record is not None:
                adapted = from_pipeline_sequence(record)
                record.metadata = dict(record.metadata or {})
                record.metadata.setdefault("database_router", {"provider": source.provider, "database_name": source.database_name})
                record.metadata.setdefault("accession", adapted.accession)
                record.metadata.setdefault("identifier_kind", identifier_kind.value)
                return record
        return None

    def _normalize_record(
        self,
        record: SequenceRecord,
        parsed_input: PipelineInput,
        *,
        strategy: str | None,
        sources: list[str] | None,
    ) -> SequenceRecord:
        record = self._clone_record(record)
        fallback_path: list[str] = []
        self._ensure_canonical_organism(record, parsed_input)
        if _expects_protein_target(parsed_input.identifier_kind, parsed_input.kind) and record.sequence_type != SequenceType.PROTEIN:
            gene_symbol = _extract_gene_symbol(record, parsed_input)
            if gene_symbol:
                fallback_path.append(f"gene_symbol:{gene_symbol}")
                normalized = self.fetch_gene_symbol(gene_symbol, record.organism or self.default_organism, strategy=strategy, sources=sources)
                if normalized and normalized.sequence_type == SequenceType.PROTEIN and not _looks_like_error_payload(normalized):
                    record = self._clone_record(normalized)
                    fallback_path.append("normalized_to_canonical_protein")
                    self._ensure_canonical_organism(record, parsed_input)
            if record.sequence_type != SequenceType.PROTEIN:
                translated = self._translate_record_to_protein(record)
                if translated is not None:
                    record = translated
                    fallback_path.append("translated_longest_orf")

        self._supplement_entity_metadata(record, parsed_input, sources=sources)
        self._ensure_canonical_organism(record, parsed_input)
        self._canonicalize_entity_metadata(record, parsed_input)
        evidence = _build_entity_evidence(record, parsed_input)
        record.metadata = dict(record.metadata or {})
        if evidence is not None:
            record.metadata["entity_evidence"] = to_jsonable(evidence)
        record.metadata["normalization"] = self._normalization_metadata(parsed_input, record, "resolved", fallback_path)
        return record

    def refine_record(
        self,
        record: SequenceRecord,
        parsed_input: PipelineInput,
        *,
        strategy: str | None = None,
        sources: list[str] | None = None,
        allow_target_reselection: bool = True,
    ) -> SequenceRecord:
        working = self._clone_record(record)
        if allow_target_reselection and parsed_input.kind in {QueryKind.GENE_SYMBOL, QueryKind.ACCESSION}:
            refreshed = self.resolve(parsed_input, strategy=strategy, sources=sources)
            if refreshed.sequence_type != SequenceType.UNKNOWN and not _looks_like_error_payload(refreshed):
                working = refreshed
        return self._normalize_record(working, parsed_input, strategy=strategy, sources=sources)

    def _supplement_entity_metadata(self, record: SequenceRecord, parsed_input: PipelineInput, sources: list[str] | None = None) -> None:
        annotations = record.annotations or {}
        if annotations.get("entity_summary") and annotations.get("protein_name") and not _annotation_needs_enrichment("protein_name", annotations.get("protein_name")):
            return
        gene_symbol = _extract_gene_symbol(record, parsed_input)
        organism = record.organism or self.default_organism
        if not gene_symbol or not self.settings.enabled or not self.settings.remote_fallback:
            return
        if not _source_allowed("ncbi", sources):
            return
        enriched = self.ncbi.fetch_gene_symbol(gene_symbol, organism.replace(" ", "_"))
        if enriched is None:
            return
        for key in ("gene_symbol", "protein_name", "aliases", "entity_summary", "reviewed"):
            current = record.annotations.get(key)
            enriched_value = enriched.annotations.get(key)
            if key in enriched.annotations and (_annotation_needs_enrichment(key, current) or not current):
                record.annotations[key] = enriched.annotations[key]
        enriched_organism = _canonical_organism_name(enriched.organism)
        current_organism = _canonical_organism_name(record.organism)
        if not current_organism and enriched_organism:
            record.organism = enriched_organism
        elif current_organism and enriched_organism and current_organism != enriched_organism:
            record.metadata = dict(record.metadata or {})
            record.metadata.setdefault("quality_flags", [])
            if "organism_metadata_conflict" not in record.metadata["quality_flags"]:
                record.metadata["quality_flags"].append("organism_metadata_conflict")
        gene_metadata = enriched.metadata.get("gene_metadata") if isinstance(enriched.metadata, dict) else None
        if gene_metadata:
            record.metadata = dict(record.metadata or {})
            record.metadata.setdefault("gene_metadata", gene_metadata)
        record.metadata = dict(record.metadata or {})
        record.metadata.setdefault("metadata_enriched_from", [])
        enriched_from = record.metadata["metadata_enriched_from"]
        if isinstance(enriched_from, list) and "NCBI" not in enriched_from:
            enriched_from.append("NCBI")

    def _canonicalize_entity_metadata(self, record: SequenceRecord, parsed_input: PipelineInput) -> None:
        record.annotations = dict(record.annotations or {})
        record.metadata = dict(record.metadata or {})
        record.metadata.setdefault("raw_provider_annotations", {})
        raw_provider_annotations = record.metadata["raw_provider_annotations"]
        if isinstance(raw_provider_annotations, dict):
            for key in ("protein_name", "display_name", "gene_symbol"):
                if key in record.annotations and key not in raw_provider_annotations:
                    raw_provider_annotations[key] = record.annotations.get(key)

        normalization = self._normalization_metadata(parsed_input, record, "resolved", [])
        quality_flags = list(normalization.get("quality_flags", []) or [])

        normalized_symbol = _normalized_gene_symbol(record)
        if normalized_symbol:
            record.annotations["gene_symbol"] = normalized_symbol

        current_name = str(record.annotations.get("protein_name", "") or "").strip()
        canonical_name = _best_canonical_entity_name(record)
        if canonical_name and canonical_name != current_name and _prefer_canonical_name(current_name, canonical_name, record):
            record.annotations["protein_name"] = canonical_name
            if "canonical_name_replaced" not in quality_flags:
                quality_flags.append("canonical_name_replaced")
        if _looks_weak_provider_name(current_name):
            if "weak_provider_label" not in quality_flags:
                quality_flags.append("weak_provider_label")
        if not record.annotations.get("protein_name") or _looks_weak_provider_name(str(record.annotations.get("protein_name", "") or "")):
            if "unresolved_naming_ambiguity" not in quality_flags:
                quality_flags.append("unresolved_naming_ambiguity")
        record.metadata["quality_flags"] = list(dict.fromkeys(quality_flags))

    def _ensure_canonical_organism(self, record: SequenceRecord, parsed_input: PipelineInput) -> None:
        record.metadata = dict(record.metadata or {})
        canonical = _infer_record_organism(record, parsed_input, self.default_organism)
        if canonical:
            record.organism = canonical
        selection = dict((record.metadata or {}).get("organism_selection", {}) or {})
        if record.organism and not selection.get("selected_organism"):
            selection["selected_organism"] = record.organism
        if selection and not selection.get("basis"):
            if parsed_input.organism_hint:
                selection["basis"] = "user_supplied_hint"
            elif record.source == "user_input":
                selection["basis"] = "direct_input"
            elif record.organism:
                selection["basis"] = "provider_resolved"
        if selection:
            record.metadata["organism_selection"] = selection

    def _translate_record_to_protein(self, record: SequenceRecord) -> SequenceRecord | None:
        if record.sequence_type not in {SequenceType.DNA, SequenceType.RNA}:
            return None
        preprocessing = preprocess_sequence(record)
        translated = str(preprocessing.get("translated_protein") or "").rstrip("*")
        if len(translated) < 20:
            return None
        translated_record = self._clone_record(record)
        translated_record.identifier = f"{record.identifier}_translated"
        translated_record.sequence = translated
        translated_record.sequence_type = SequenceType.PROTEIN
        translated_record.metadata = dict(record.metadata or {})
        translated_record.metadata.setdefault("quality_flags", []).append("translated_from_nucleotide")
        return translated_record

    def _clone_record(self, record: SequenceRecord) -> SequenceRecord:
        return SequenceRecord(
            identifier=record.identifier,
            sequence=record.sequence,
            sequence_type=record.sequence_type,
            organism=record.organism,
            source=record.source,
            annotations=dict(record.annotations or {}),
            metadata=dict(record.metadata or {}),
        )

    def _normalization_metadata(
        self,
        parsed_input: PipelineInput,
        record: SequenceRecord | None,
        stage: str,
        fallback_path: list[str],
    ) -> dict[str, object]:
        quality_flags = []
        if record is not None:
            if _looks_like_error_payload(record):
                quality_flags.append("invalid_payload")
            if record.sequence_type == SequenceType.UNKNOWN:
                quality_flags.append("unknown_sequence_type")
            if "partial" in str((record.annotations or {}).get("header", "")).lower():
                quality_flags.append("partial_record")
            for item in list((record.metadata or {}).get("quality_flags", []) or []):
                if item not in quality_flags:
                    quality_flags.append(str(item))
        return {
            "original_input": parsed_input.original_input or parsed_input.query,
            "parsed_kind": parsed_input.kind.value,
            "identifier_kind": parsed_input.identifier_kind.value,
            "identifier_issue": parsed_input.identifier_issue,
            "provider_hint": parsed_input.provider_hint,
            "target_hint": parsed_input.target_hint,
            "organism_hint": parsed_input.organism_hint,
            "stage": stage,
            "normalized_target_type": record.sequence_type.value.lower() if record is not None else None,
            "source_provider": record.source if record is not None else None,
            "selected_organism": (record.organism if record is not None else None),
            "organism_selection_basis": ((record.metadata or {}).get("organism_selection", {}) or {}).get("basis") if record is not None else None,
            "metadata_enriched_from": ((record.metadata or {}).get("metadata_enriched_from", [])) if record is not None else [],
            "fallback_path": fallback_path,
            "quality_flags": quality_flags,
        }


def _is_stale(record: SequenceRecord, ttl_seconds: int) -> bool:
    if ttl_seconds <= 0:
        return False
    cached_at = None
    if isinstance(record.metadata, dict):
        cached_at = record.metadata.get("cached_at")
    if not cached_at:
        return True
    try:
        ts = str(cached_at).replace("Z", "+00:00")
        cached_dt = datetime.fromisoformat(ts)
    except ValueError:
        return True
    age_seconds = (datetime.now(timezone.utc) - cached_dt).total_seconds()
    return age_seconds > ttl_seconds


def _normalized_source_set(sources: list[str] | None) -> set[str] | None:
    if sources is None:
        return None
    return {str(source).strip().lower() for source in sources if str(source).strip()}


def _source_allowed(source_name: str, sources: list[str] | None) -> bool:
    normalized = _normalized_source_set(sources)
    if normalized is None:
        return True
    return source_name.lower() in normalized


def _allowed_remote_sources(sources: list[str] | None) -> set[str] | None:
    normalized = _normalized_source_set(sources)
    if normalized is None:
        return None
    return {source for source in normalized if source != "local_mirror"}


def _database_source_name(source) -> str | None:
    provider = f"{source.provider or ''} {source.database_name or ''}".lower()
    if "uniprot" in provider:
        return "uniprot"
    if "ensembl" in provider:
        return "ensembl"
    if "ncbi" in provider or "refseq" in provider or "genbank" in provider:
        return "ncbi"
    return None


def _candidate_score(
    record: SequenceRecord,
    *,
    expected_target: str | None,
    organism: str | None,
    gene_symbol: str | None,
    species_bias_organism: str | None = None,
) -> int | None:
    sequence = (record.sequence or "").strip()
    if not sequence:
        return None
    if _looks_like_error_payload(record):
        return None
    if (record.identifier or "").strip().upper() == "ROUTED":
        return None
    score = 0
    if record.sequence_type != SequenceType.UNKNOWN:
        score += 20
    if len(sequence) >= 20:
        score += 10
    if expected_target == "protein" and record.sequence_type == SequenceType.PROTEIN:
        score += 30
    elif expected_target == "transcript" and record.sequence_type in {SequenceType.DNA, SequenceType.RNA}:
        score += 25
    elif expected_target == "gene":
        score += 10
    header = str((record.annotations or {}).get("header", "")).lower()
    if "partial" in header:
        score -= 25
    if str((record.annotations or {}).get("reviewed", False)).lower() == "true":
        score += 10
    if record.metadata.get("canonical_transcript") or record.annotations.get("canonical_transcript"):
        score += 10
    if organism and record.organism and record.organism.lower() == organism.lower():
        score += 10
    if species_bias_organism and record.organism:
        normalized_organism = record.organism.replace("_", " ").lower()
        normalized_bias = species_bias_organism.replace("_", " ").lower()
        if normalized_organism == normalized_bias:
            score += 12
        else:
            score -= 8
    if gene_symbol:
        annotated_symbol = str((record.annotations or {}).get("gene_symbol", "")).strip().upper()
        if annotated_symbol and annotated_symbol == gene_symbol.strip().upper():
            score += 10
        elif annotated_symbol and annotated_symbol != gene_symbol.strip().upper():
            score -= 10
    return score if score > 0 else None


def _expected_target_for_identifier(identifier_kind: IdentifierKind) -> str | None:
    mapping = {
        IdentifierKind.ENSEMBL_GENE: "gene",
        IdentifierKind.ENSEMBL_TRANSCRIPT: "transcript",
        IdentifierKind.ENSEMBL_PROTEIN: "protein",
        IdentifierKind.REFSEQ_NUCLEOTIDE: "transcript",
        IdentifierKind.REFSEQ_PROTEIN: "protein",
        IdentifierKind.UNIPROT_PROTEIN: "protein",
    }
    return mapping.get(identifier_kind)


def _expects_protein_target(identifier_kind: IdentifierKind, query_kind: QueryKind) -> bool:
    if query_kind == QueryKind.GENE_SYMBOL:
        return True
    return identifier_kind in {
        IdentifierKind.ENSEMBL_GENE,
        IdentifierKind.ENSEMBL_TRANSCRIPT,
        IdentifierKind.ENSEMBL_PROTEIN,
        IdentifierKind.REFSEQ_NUCLEOTIDE,
        IdentifierKind.REFSEQ_PROTEIN,
        IdentifierKind.UNIPROT_PROTEIN,
    }


def _looks_like_error_payload(record: SequenceRecord) -> bool:
    sequence = (record.sequence or "").upper()
    if "ERROR:" in sequence or "FAILEDTOUNDERSTANDID" in sequence:
        return True
    return False


def _extract_gene_symbol(record: SequenceRecord, parsed_input: PipelineInput) -> str | None:
    annotations = record.annotations or {}
    candidates = [
        annotations.get("gene_symbol"),
        annotations.get("display_name"),
        parsed_input.query if parsed_input.kind == QueryKind.GENE_SYMBOL else None,
    ]
    for candidate in candidates:
        if not candidate:
            continue
        text = str(candidate).strip()
        if text and " " not in text and len(text) <= 16:
            return text
    header = str(annotations.get("header", "") or "")
    if "(" in header and ")" in header:
        inner = header[header.rfind("(") + 1 : header.find(")", header.rfind("("))].strip()
        if inner and " " not in inner and len(inner) <= 16:
            return inner
    return None


def _build_entity_evidence(record: SequenceRecord, parsed_input: PipelineInput) -> EntityEvidence | None:
    annotations = record.annotations or {}
    metadata = record.metadata or {}
    gene_metadata = metadata.get("gene_metadata", {}) if isinstance(metadata.get("gene_metadata"), dict) else {}
    aliases = list(annotations.get("aliases", []) or gene_metadata.get("aliases", []) or [])
    description = (
        annotations.get("entity_summary")
        or gene_metadata.get("summary")
        or annotations.get("protein_name")
        or gene_metadata.get("description")
    )
    canonical_name = _preferred_entity_name(record)
    reviewed = annotations.get("reviewed")
    confidence = 0.6
    if description:
        confidence += 0.2
    if reviewed:
        confidence += 0.1
    if _is_weak_entity_metadata(record):
        confidence -= 0.15
    entity_type = parsed_input.target_hint or ("protein" if record.sequence_type == SequenceType.PROTEIN else "sequence")
    if not canonical_name and not description:
        return None
    return EntityEvidence(
        entity_id=record.identifier,
        entity_type=str(entity_type),
        canonical_name=str(canonical_name) if canonical_name else None,
        description=str(description) if description else None,
        aliases=[str(item) for item in aliases if str(item).strip()],
        organism=record.organism,
        source=record.source,
        reviewed=bool(reviewed) if reviewed is not None else None,
        confidence=min(confidence, 0.95),
    )


def _preferred_organism_for_gene_symbol(gene_symbol: str, default_organism: str) -> tuple[str, str, bool]:
    symbol = gene_symbol.strip()
    if _looks_mouse_style_gene_symbol(symbol):
        return "Mus_musculus", "case_aware_mouse_bias", False
    return default_organism, "configured_default_organism", False


def _looks_mouse_style_gene_symbol(symbol: str) -> bool:
    if not symbol or " " in symbol:
        return False
    if symbol.upper() == symbol:
        return False
    return symbol[:1].isupper() and any(char.islower() for char in symbol[1:])


def _species_bias_organism(gene_symbol: str) -> str | None:
    if _looks_mouse_style_gene_symbol(gene_symbol):
        return "Mus_musculus"
    return None


def _gene_symbol_resolution_candidates(
    gene_symbol: str,
    default_organism: str,
    *,
    organism_hint: str | None = None,
) -> list[tuple[str, str, str, bool]]:
    if organism_hint:
        selected_organism = _normalize_organism_hint(organism_hint)
        candidates: list[tuple[str, str, str, bool]] = [(gene_symbol, selected_organism, "user_supplied_hint", False)]
        uppercase_variant = gene_symbol.upper()
        if uppercase_variant != gene_symbol:
            candidates.append((uppercase_variant, selected_organism, "orthography_variant_with_user_hint", False))
        return candidates

    preferred_organism, basis, ambiguous = _preferred_organism_for_gene_symbol(gene_symbol, default_organism)
    candidates: list[tuple[str, str, str, bool]] = [(gene_symbol, preferred_organism, basis, ambiguous)]
    if preferred_organism != default_organism:
        uppercase_variant = gene_symbol.upper()
        if uppercase_variant != gene_symbol:
            candidates.append((uppercase_variant, default_organism, "orthography_fallback_to_default_organism", True))
        candidates.append((gene_symbol, default_organism, "fallback_to_default_organism", True))
    return candidates


def _normalize_organism_hint(organism_hint: str) -> str:
    return "_".join(part for part in organism_hint.strip().split() if part)


def _canonical_organism_name(value: object) -> str | None:
    if isinstance(value, dict):
        candidate = value.get("scientificName") or value.get("scientific_name") or value.get("name")
        return _canonical_organism_name(candidate)
    text = str(value or "").strip()
    if not text:
        return None
    text = text.replace("_", " ")
    pieces = [part for part in text.split() if part]
    if not pieces:
        return None
    normalized = [pieces[0][:1].upper() + pieces[0][1:].lower()]
    normalized.extend(part.lower() for part in pieces[1:])
    return " ".join(normalized)


def _organism_from_metadata(metadata: dict[str, object]) -> str | None:
    for key in ("organism", "species", "scientificName", "scientific_name"):
        if key in metadata:
            canonical = _canonical_organism_name(metadata.get(key))
            if canonical:
                return canonical
    organism_payload = metadata.get("organism")
    if isinstance(organism_payload, dict):
        canonical = _canonical_organism_name(organism_payload)
        if canonical:
            return canonical
    return None


def _organism_from_header(header: object) -> str | None:
    text = str(header or "").strip()
    if not text or "[" not in text or "]" not in text:
        return None
    candidate = text.rsplit("[", 1)[-1].split("]", 1)[0].strip()
    if not candidate or " " not in candidate:
        return None
    return _canonical_organism_name(candidate)


def _infer_record_organism(record: SequenceRecord, parsed_input: PipelineInput, default_organism: str) -> str | None:
    annotations = dict(record.annotations or {})
    metadata = dict(record.metadata or {})
    candidates = [
        record.organism,
        _organism_from_metadata(metadata),
        _organism_from_metadata(dict(metadata.get("gene_metadata", {}) or {})) if isinstance(metadata.get("gene_metadata"), dict) else None,
        _organism_from_header(annotations.get("header")),
        _organism_from_header(metadata.get("header")),
        parsed_input.organism_hint,
        ((metadata.get("organism_selection", {}) or {}).get("selected_organism") if isinstance(metadata.get("organism_selection"), dict) else None),
    ]
    for candidate in candidates:
        canonical = _canonical_organism_name(candidate)
        if canonical:
            return canonical
    if record.source != "user_input" and parsed_input.kind in {QueryKind.GENE_SYMBOL, QueryKind.ACCESSION}:
        return _canonical_organism_name(default_organism)
    return None


def _annotation_needs_enrichment(key: str, value: object) -> bool:
    text = str(value or "").strip()
    if not text:
        return True
    if key == "protein_name":
        normalized = text.lower()
        return _looks_like_accession_name(text) or "partial" in normalized or _looks_weak_provider_name(text)
    if key == "entity_summary":
        return len(text) < 12
    return False


def _preferred_entity_name(record: SequenceRecord) -> str | None:
    annotations = record.annotations or {}
    metadata = record.metadata or {}
    gene_metadata = metadata.get("gene_metadata", {}) if isinstance(metadata.get("gene_metadata"), dict) else {}
    candidates = [
        annotations.get("protein_name"),
        gene_metadata.get("description"),
        annotations.get("display_name"),
        annotations.get("gene_symbol"),
        record.identifier,
    ]
    for candidate in candidates:
        text = str(candidate or "").strip()
        if not text:
            continue
        if _looks_like_accession_name(text) or _looks_weak_provider_name(text):
            continue
        return text
    return str(record.identifier or "").strip() or None


def _looks_like_accession_name(value: str) -> bool:
    text = value.strip()
    if not text:
        return False
    if "-" in text:
        return False
    if text.upper() == text and any(char.isdigit() for char in text):
        return True
    return False


def _is_weak_entity_metadata(record: SequenceRecord) -> bool:
    annotations = record.annotations or {}
    protein_name = str(annotations.get("protein_name", "") or "").lower()
    display_name = str(annotations.get("display_name", "") or "").strip()
    if "partial" in protein_name or _looks_weak_provider_name(protein_name):
        return True
    if not protein_name and _looks_like_accession_name(display_name):
        return True
    return False


def _normalized_gene_symbol(record: SequenceRecord) -> str | None:
    annotations = record.annotations or {}
    current_symbol = str(annotations.get("gene_symbol", "") or "").strip()
    display_symbol = _gene_symbol_from_name(annotations.get("display_name"))
    metadata_display_symbol = _gene_symbol_from_name((record.metadata or {}).get("display_name")) if isinstance(record.metadata, dict) else None
    candidates = []
    if display_symbol and _is_more_specific_symbol(display_symbol, current_symbol):
        candidates.append(display_symbol)
    if metadata_display_symbol and _is_more_specific_symbol(metadata_display_symbol, current_symbol):
        candidates.append(metadata_display_symbol)
    candidates.extend([annotations.get("gene_symbol"), display_symbol, metadata_display_symbol])
    for candidate in candidates:
        text = str(candidate or "").strip()
        if text and " " not in text and len(text) <= 24:
            return text
    return None


def _best_canonical_entity_name(record: SequenceRecord) -> str | None:
    annotations = record.annotations or {}
    metadata = record.metadata or {}
    gene_metadata = metadata.get("gene_metadata", {}) if isinstance(metadata.get("gene_metadata"), dict) else {}
    description = _clean_metadata_description(metadata.get("description"))
    candidates = [
        gene_metadata.get("description"),
        description,
        annotations.get("protein_name"),
        annotations.get("display_name"),
        annotations.get("gene_symbol"),
    ]
    for candidate in candidates:
        text = str(candidate or "").strip()
        if not text:
            continue
        if _looks_like_accession_name(text) or _looks_weak_provider_name(text):
            continue
        return text
    return None


def _prefer_canonical_name(current_name: str, canonical_name: str, record: SequenceRecord) -> bool:
    if not canonical_name:
        return False
    if not current_name:
        return True
    if _looks_weak_provider_name(current_name):
        return True
    display_name = str((record.annotations or {}).get("display_name", "") or "")
    if canonical_name == display_name and not _looks_weak_provider_name(canonical_name):
        return True
    return False


def _clean_metadata_description(value: object) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    if "[" in text:
        text = text.split("[", 1)[0].strip()
    return text or None


def _looks_weak_provider_name(value: str) -> bool:
    text = str(value or "").strip()
    if not text:
        return False
    lowered = text.lower()
    if "partial" in lowered or _looks_like_accession_name(text):
        return True
    if " " not in text and any(char.islower() for char in text[1:]) and any(char.isupper() for char in text):
        if text.upper() != text and text.lower() != text:
            return True
    return False


def _gene_symbol_from_name(value: object) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    if "-" in text:
        prefix, suffix = text.rsplit("-", 1)
        if suffix.isdigit():
            return prefix.strip() or None
    return text if " " not in text and len(text) <= 24 else None


def _is_more_specific_symbol(candidate: str | None, current: str | None) -> bool:
    candidate_text = str(candidate or "").strip()
    current_text = str(current or "").strip()
    if not candidate_text:
        return False
    if not current_text:
        return True
    return candidate_text != current_text and candidate_text.startswith(f"{current_text}-")
