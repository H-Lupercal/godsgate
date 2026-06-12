from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass

from bioagent.config import BlastSettings
from bioagent.integrations.blast import BlastController, BlastUnavailableError
from bioagent.models import BlastHit, SequenceRecord, SequenceType
from bioagent.workflow.schema import RelaxedHitPolicy


@dataclass
class HomologySearchEngine:
    settings: BlastSettings
    max_workers: int = 4

    def __post_init__(self) -> None:
        self.controller = BlastController(self.settings)

    def search(self, record: SequenceRecord, translated_protein: str | None = None) -> dict[str, object]:
        plan = self._build_plan(record, translated_protein)
        return self.search_plan(plan, RelaxedHitPolicy())

    def search_plan(
        self,
        plan: list[dict[str, str]],
        relaxed_policy: RelaxedHitPolicy,
    ) -> dict[str, object]:
        hits_by_program: dict[str, list[BlastHit]] = {}
        errors: dict[str, str] = {}

        def _run(program: str, query_sequence: str, database_name: str) -> tuple[str, list[BlastHit]]:
            return program, self.controller.run(query_sequence, program, database_name)

        if self.settings.parallel_variants and len(plan) > 1:
            with ThreadPoolExecutor(max_workers=min(len(plan), self.max_workers)) as executor:
                futures = {
                    executor.submit(_run, item["program"], item["query_sequence"], item["database"]): item["program"]
                    for item in plan
                }
                for future in as_completed(futures):
                    program = futures[future]
                    try:
                        name, hits = future.result()
                        hits_by_program[name] = hits
                    except Exception as exc:
                        errors[program] = str(exc)
        else:
            for item in plan:
                try:
                    program, hits = _run(item["program"], item["query_sequence"], item["database"])
                    hits_by_program[program] = hits
                except Exception as exc:
                    errors[item["program"]] = str(exc)

        raw_hits = self._deduplicate([hit for hits in hits_by_program.values() for hit in hits])
        combined_hits = self._filter_hits(raw_hits)
        relaxed_hits = self._filter_hits(raw_hits, relaxed_policy=relaxed_policy)
        search_provenance = []
        for item in plan:
            program = item["program"]
            backend = self.controller.resolve_backend(item["database"])
            search_provenance.append(
                {
                    "program": program,
                    "database": item["database"],
                    "backend": backend.get("backend"),
                    "database_publication_ready": bool(backend.get("database_publication_ready")),
                    "completed": program not in errors,
                    "hit_count": len(hits_by_program.get(program, [])),
                    "error": errors.get(program),
                }
            )
        return {
            "plan": plan,
            "hits_by_program": hits_by_program,
            "raw_hits": raw_hits,
            "hits": combined_hits,
            "relaxed_hits": relaxed_hits,
            "errors": errors,
            "search_provenance": search_provenance,
        }

    def _build_plan(self, record: SequenceRecord, translated_protein: str | None) -> list[dict[str, str]]:
        if record.sequence_type == SequenceType.PROTEIN:
            return [
                {"program": "blastp", "database": self.settings.nr_database, "query_sequence": record.sequence},
                {"program": "tblastn", "database": self.settings.nt_database, "query_sequence": record.sequence},
            ]
        plan = [
            {"program": "blastn", "database": self.settings.nt_database, "query_sequence": record.sequence},
        ]
        if record.sequence_type in {SequenceType.DNA, SequenceType.RNA}:
            plan.append({"program": "blastx", "database": self.settings.nr_database, "query_sequence": record.sequence})
            if translated_protein:
                plan.append({"program": "tblastn", "database": self.settings.nt_database, "query_sequence": translated_protein})
        return plan

    def _filter_hits(
        self,
        hits: list[BlastHit],
        relaxed_policy: RelaxedHitPolicy | None = None,
    ) -> list[BlastHit]:
        evalue_threshold = self.settings.evalue_threshold
        identity_threshold = self.settings.identity_threshold
        coverage_threshold = self.settings.coverage_threshold
        if relaxed_policy and relaxed_policy.enabled:
            evalue_threshold = max(self.settings.evalue_threshold * relaxed_policy.evalue_multiplier, self.settings.evalue_threshold)
            identity_threshold = max(self.settings.identity_threshold - 10.0, relaxed_policy.identity_floor)
            coverage_threshold = max(self.settings.coverage_threshold - 15.0, relaxed_policy.coverage_floor)
        return [
            hit
            for hit in hits
            if hit.evalue <= evalue_threshold
            and hit.identity >= identity_threshold
            and hit.coverage >= coverage_threshold
        ]

    def _deduplicate(self, hits: list[BlastHit]) -> list[BlastHit]:
        best_by_accession: dict[str, BlastHit] = {}
        for hit in sorted(hits, key=lambda item: (item.evalue, -item.bitscore)):
            current = best_by_accession.get(hit.accession)
            if current is None or hit.bitscore > current.bitscore:
                best_by_accession[hit.accession] = hit
        return sorted(best_by_accession.values(), key=lambda item: (item.evalue, -item.bitscore))
