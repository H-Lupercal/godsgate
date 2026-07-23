from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib

from bioagent.config import BlastSettings, DiamondSettings
from bioagent.integrations.blast import BlastController, BlastRemoteTimeoutError
from bioagent.integrations.diamond import DiamondController, DiamondPrerequisiteError, DiamondTimeoutError, DiamondUnavailableError
from bioagent.models import BlastHit, SequenceRecord, SequenceType
from bioagent.workflow.schema import RelaxedHitPolicy
from bioagent.integrations.galaxy_tool_executor import GalaxyToolExecutor


@dataclass
class SimilarityRoute:
    backend_name: str
    controller: object


@dataclass
class SimilarityRouter:
    blast_controller: BlastController
    diamond_controller: DiamondController | None = None

    def resolve(self, item: dict[str, str]) -> SimilarityRoute:
        program = item["program"]
        if (
            self.diamond_controller is not None
            and getattr(self.diamond_controller.settings, "prefer_for_protein", True)
            and program in {"blastp", "blastx"}
            and self.diamond_controller.database_ready(item["database"])
        ):
            return SimilarityRoute("diamond_local", self.diamond_controller)
        return SimilarityRoute("blast", self.blast_controller)

    def run(
        self,
        item: dict[str, str],
        *,
        blast_timeout: int,
        diamond_timeout: int | None = None,
    ) -> list[BlastHit]:
        route = self.resolve(item)
        timeout = diamond_timeout if route.backend_name == "diamond_local" else blast_timeout
        return route.controller.run(  # type: ignore[attr-defined]
            item["query_sequence"],
            item["program"],
            item["database"],
            timeout_override=timeout,
        )

    def resolve_backend(self, item: dict[str, str]) -> dict[str, object]:
        route = self.resolve(item)
        return route.controller.resolve_backend(item["database"])  # type: ignore[attr-defined]

    def describe_command(self, item: dict[str, str]) -> list[str]:
        route = self.resolve(item)
        return route.controller.describe_command(  # type: ignore[attr-defined]
            item["program"],
            item["database"],
            sequence=item.get("query_sequence", "QUERY"),
        )


@dataclass
class HomologySearchEngine:
    settings: BlastSettings
    diamond_settings: DiamondSettings | None = None
    max_workers: int = 4
    galaxy_executor: GalaxyToolExecutor | None = None

    def __post_init__(self) -> None:
        self.controller = BlastController(self.settings, executor=self.galaxy_executor)
        self.diamond_controller = (
            DiamondController(self.diamond_settings)
            if self.diamond_settings is not None and self.galaxy_executor is None
            else None
        )
        self.router = SimilarityRouter(self.controller, self.diamond_controller)

    def search(self, record: SequenceRecord, translated_protein: str | None = None) -> dict[str, object]:
        plan = self._build_plan(record, translated_protein)
        return self.search_plan(plan, RelaxedHitPolicy())

    def search_plan(
        self,
        plan: list[dict[str, str]],
        relaxed_policy: RelaxedHitPolicy,
    ) -> dict[str, object]:
        self.router.blast_controller = self.controller
        hits_by_program: dict[str, list[BlastHit]] = {}
        errors: dict[str, str] = {}
        error_kinds: dict[str, str] = {}
        timings: dict[str, dict[str, str]] = {}

        def _run(program: str, query_sequence: str, database_name: str) -> tuple[str, list[BlastHit]]:
            key = _plan_key(program, database_name)
            timings[key] = {"started_at": datetime.now(timezone.utc).isoformat()}
            item = {"program": program, "query_sequence": query_sequence, "database": database_name}
            try:
                return program, self.router.run(
                    item,
                    blast_timeout=self.settings.homology_remote_timeout_seconds,
                    diamond_timeout=(self.diamond_settings.timeout_seconds if self.diamond_settings else None),
                )
            finally:
                timings.setdefault(key, {})["finished_at"] = datetime.now(timezone.utc).isoformat()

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
                    except BlastRemoteTimeoutError as exc:
                        errors[program] = str(exc)
                        error_kinds[program] = "remote_timeout"
                    except DiamondTimeoutError as exc:
                        errors[program] = str(exc)
                        error_kinds[program] = "timeout"
                    except DiamondUnavailableError as exc:
                        errors[program] = str(exc)
                        error_kinds[program] = "missing_binary"
                    except DiamondPrerequisiteError as exc:
                        errors[program] = str(exc)
                        error_kinds[program] = "missing_database"
                    except Exception as exc:
                        errors[program] = str(exc)
                        error_kinds[program] = "error"
        else:
            for item in plan:
                try:
                    program, hits = _run(item["program"], item["query_sequence"], item["database"])
                    hits_by_program[program] = hits
                except BlastRemoteTimeoutError as exc:
                    errors[item["program"]] = str(exc)
                    error_kinds[item["program"]] = "remote_timeout"
                except DiamondTimeoutError as exc:
                    errors[item["program"]] = str(exc)
                    error_kinds[item["program"]] = "timeout"
                except DiamondUnavailableError as exc:
                    errors[item["program"]] = str(exc)
                    error_kinds[item["program"]] = "missing_binary"
                except DiamondPrerequisiteError as exc:
                    errors[item["program"]] = str(exc)
                    error_kinds[item["program"]] = "missing_database"
                except Exception as exc:
                    errors[item["program"]] = str(exc)
                    error_kinds[item["program"]] = "error"

        raw_hits = self._deduplicate([hit for hits in hits_by_program.values() for hit in hits])
        combined_hits = self._filter_hits(raw_hits)
        relaxed_hits = self._filter_hits(raw_hits, relaxed_policy=relaxed_policy)
        search_provenance = []
        for item in plan:
            program = item["program"]
            key = _plan_key(program, item["database"])
            backend = self.router.resolve_backend(item)
            completed = program not in errors
            hit_count = len(hits_by_program.get(program, []))
            search_provenance.append(
                {
                    "program": program,
                    "database": item["database"],
                    "backend": backend.get("backend"),
                    "database_publication_ready": bool(backend.get("database_publication_ready")),
                    "scientific_quality": backend.get("scientific_quality") or "unknown",
                    "database_scope": backend.get("database_scope") or backend.get("scientific_quality") or "unknown",
                    "command": _safe_describe_command(self.router, item),
                    "completed": completed,
                    "status": _search_status(completed, hit_count, error_kinds.get(program)),
                    "hit_count": hit_count,
                    "error": errors.get(program),
                    "error_kind": error_kinds.get(program),
                    "query_hash": _query_hash(item.get("query_sequence", "")),
                    "result_path": None,
                    "started_at": timings.get(key, {}).get("started_at"),
                    "finished_at": timings.get(key, {}).get("finished_at"),
                    "parameters": _search_parameters(backend, self.settings, self.diamond_settings),
                }
            )
        timed_out = any(kind == "remote_timeout" for kind in error_kinds.values())
        all_failed = bool(plan) and len(errors) == len(plan)
        if timed_out and all_failed:
            status = "remote_timeout"
        elif all_failed:
            status = "degraded_no_hits"
        elif not combined_hits and not relaxed_hits and errors:
            status = "degraded_no_hits"
        else:
            status = "ok"
        return {
            "plan": plan,
            "hits_by_program": hits_by_program,
            "raw_hits": raw_hits,
            "hits": combined_hits,
            "relaxed_hits": relaxed_hits,
            "errors": errors,
            "error_kinds": error_kinds,
            "search_provenance": search_provenance,
            "status": status,
            "timed_out": timed_out,
        }

    def _build_plan(self, record: SequenceRecord, translated_protein: str | None) -> list[dict[str, str]]:
        if record.sequence_type == SequenceType.PROTEIN:
            return [
                {"program": "blastp", "database": _database_for_program(self.settings, "blastp", self.diamond_settings), "query_sequence": record.sequence},
                {"program": "tblastn", "database": _database_for_program(self.settings, "tblastn"), "query_sequence": record.sequence},
            ]
        plan = [
            {"program": "blastn", "database": _database_for_program(self.settings, "blastn"), "query_sequence": record.sequence},
        ]
        if record.sequence_type in {SequenceType.DNA, SequenceType.RNA}:
            plan.append({"program": "blastx", "database": _database_for_program(self.settings, "blastx", self.diamond_settings), "query_sequence": record.sequence})
            if translated_protein:
                plan.append({"program": "tblastn", "database": _database_for_program(self.settings, "tblastn"), "query_sequence": translated_protein})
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


def _safe_describe_command(router: SimilarityRouter, item: dict[str, str]) -> list[str]:
    try:
        return router.describe_command(item)
    except Exception:
        return []


def _database_for_program(settings: BlastSettings, program: str, diamond_settings: DiamondSettings | None = None) -> str:
    if (
        diamond_settings is not None
        and bool(getattr(diamond_settings, "enabled", False))
        and bool(getattr(diamond_settings, "prefer_for_protein", True))
        and program in {"blastp", "blastx"}
        and str(getattr(diamond_settings, "protein_database", "") or "").strip()
    ):
        return str(diamond_settings.protein_database)
    if program in {"blastp", "blastx"}:
        return str(getattr(settings, "curated_protein_database", "") or settings.nr_database)
    return str(getattr(settings, "curated_nucleotide_database", "") or settings.nt_database)


def _query_hash(sequence: str) -> str:
    return "sha256:" + hashlib.sha256(sequence.encode("utf-8")).hexdigest()


def _plan_key(program: str, database_name: str) -> str:
    return f"{program}\t{database_name}"


def _search_status(completed: bool, hit_count: int, error_kind: str | None) -> str:
    if completed:
        return "completed_with_hits" if hit_count else "completed_zero_hits"
    if error_kind == "remote_timeout":
        return "remote_timeout"
    if error_kind in {"timeout", "missing_binary", "missing_database"}:
        return error_kind
    return "failed"


def _search_parameters(
    backend: dict[str, object],
    blast_settings: BlastSettings,
    diamond_settings: DiamondSettings | None,
) -> dict[str, object]:
    if backend.get("backend") == "diamond_local" and diamond_settings is not None:
        return {
            "sensitivity": diamond_settings.sensitivity,
            "evalue_threshold": diamond_settings.evalue_threshold,
            "max_target_seqs": diamond_settings.max_target_seqs,
        }
    return {
        "evalue_threshold": blast_settings.evalue_threshold,
        "max_target_seqs": blast_settings.max_target_seqs,
    }
