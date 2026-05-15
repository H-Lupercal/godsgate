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
from bioagent.models import PipelineInput, QueryKind, SequenceRecord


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
            return SequenceRecord(
                identifier=parsed_input.header or parsed_input.query,
                sequence=parsed_input.sequence,
                sequence_type=parsed_input.sequence_type,
                source="user_input",
            )
        if parsed_input.kind == QueryKind.ACCESSION:
            record = self.fetch_accession(parsed_input.query, strategy=strategy, sources=sources)
        else:
            record = self.fetch_gene_symbol(parsed_input.query, self.default_organism, strategy=strategy, sources=sources)
        if record:
            return record

        if not self.settings.enabled and not self.settings.remote_fallback:
            raise RuntimeError("Retrieval is disabled and the input did not include a raw sequence.")
        raise LookupError(f"Unable to resolve sequence for input '{parsed_input.query}'.")

    def fetch_accession(
        self,
        accession: str,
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
            router_loader=lambda key: self._fetch_via_database_router(key),
            strategy=strategy,
            sources=sources,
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
            router_loader=lambda key: self._fetch_via_database_router(key),
            strategy=strategy,
            sources=sources,
        )

    def _fetch_with_strategy(
        self,
        key: str,
        loaders: dict[str, Callable[[str], SequenceRecord | None]],
        local_store,
        router_loader: Callable[[str], SequenceRecord | None] | None = None,
        strategy: str | None = None,
        sources: list[str] | None = None,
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
                routed = router_loader(key)
                if routed:
                    self._persist_remote_record(routed, local_record, local_store, policy)
                    return routed
            if source_name == "local_mirror":
                record = local_record
            else:
                record = loader(key)
            if record:
                if source_name != "local_mirror":
                    self._persist_remote_record(record, local_record, local_store, policy)
                return record
        return None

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

    def _fetch_via_database_router(self, raw_input: str) -> SequenceRecord | None:
        database_settings = self.settings_root.databases if self.settings_root else None
        if not database_settings or not database_settings.enabled or not database_settings.route_retrieval:
            return None
        bundle = self.database_service.collect_database_evidence(raw_input)
        for source in bundle.source_records:
            provider = (source.provider or source.database_name or "").lower()
            if "uniprot" in provider:
                record = self.uniprot.fetch_accession(source.accessions[0]) if source.accessions else self.uniprot.fetch_gene_symbol(raw_input, self.default_organism)
            elif "ensembl" in provider:
                record = self.ensembl.fetch_accession(source.accessions[0]) if source.accessions else self.ensembl.fetch_gene_symbol(raw_input, self.default_organism)
            else:
                record = self.ncbi.fetch_accession(source.accessions[0]) if source.accessions else self.ncbi.fetch_gene_symbol(raw_input, self.default_organism)
            if record is not None:
                adapted = from_pipeline_sequence(record)
                record.metadata = dict(record.metadata or {})
                record.metadata.setdefault("database_router", {"provider": source.provider, "database_name": source.database_name})
                record.metadata.setdefault("accession", adapted.accession)
                return record
        return None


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
