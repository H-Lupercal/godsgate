Honest BLAST Provenance Gate (Issue 2)
This plan doubles as the Codex spec. On approval it will be written verbatim to ./specs/honest-blast-provenance-gate.md (per the project operating contract).

Context
Issue 2 is a recurring class confirmed by audit: Godsgate conflates BLAST capability with BLAST evidence. The local smoke-test DBs (nt: 1 seq/39 bp scientific_quality=seed; nr: 1 seq/11 aa seed) correctly block most runs, but the contract for "publication-grade sequence similarity evidence" is too weak in two places, and there is no record of a completed public search:

Capability treated as evidence. _non_publication_blast_databases returns [] (clears the blocker) whenever remote_blast.configured && remote_blast.ready. But ready = remote_blast_available, which only checks that BLAST+ binaries exist on PATH — it does not prove a remote search ran.
Generic similarity evidence. sequence_similarity_evidence_available returns True for any top_hits/ranked_hits/positive hit_count, regardless of whether the hits came from public/full sequence space or a tiny/custom diagnostic panel.
No completed-search record. HomologySearchEngine.search_plan returns hits + errors but no per-program provenance. A completed remote search that returns zero hits — the strongest honest novelty signal ("no homologs in public space") — is indistinguishable from "a real public search never ran." Per-hit execution_backend provenance only exists when there are hits.
Outcome: sequence-similarity readiness must depend on a completed publication-grade search (NCBI remote, or a full local DB), not on capability — and a completed public search that finds zero homologs must count as valid evidence.

Decisions (confirmed with user):

Zero-hit completed public searches count as evidence → add a search-level provenance record.
Wrapper/complete_report.md/custom-panel report placement is out of scope (no in-repo generator exists); this spec is code-only.
Constraints & Assumptions
Per-hit provenance already exists: _run_provenance stamps each BlastHit.annotations with execution_backend (ncbi_remote_blast / local_blast), remote, and database. Reuse this; do not duplicate the format.
Existing helpers to reuse: _local_blast_database_publication_ready (full local DB test), is_placeholder_blast_hit, and the per-hit predicate logic in _is_remote_blast_hit.
validate_methods already accepts analysis_summary; all three executor call sites (1524, 1613, 2183) already pass analysis_summary=context.analysis and capability_status. No new wiring at call sites is required.
context.analysis is built by _step_hit_analysis from analyze_hits(...); this is where search provenance must be merged in so it reaches validators.
Affected Files
bioagent/integrations/blast.py — add a public backend-resolver method.
bioagent/pipeline/homology.py — emit search_provenance from search_plan.
bioagent/workflow/executor.py — merge search_provenance into context.analysis.
bioagent/research/novelty.py — provenance-aware sequence_similarity_evidence_available + shared helpers.
bioagent/research/validators.py — _non_publication_blast_databases must require completed publication-grade provenance, not capability.
tests/test_research_validation.py — update the weak-contract test; add provenance tests.
tests/test_research_workflow_executor.py — assert search_provenance flows into analysis.
Public Interfaces
bioagent/integrations/blast.py
Add a public method on BlastController (wraps existing private _should_use_remote / _local_blast_database_publication_ready):


def resolve_backend(self, database_name: str) -> dict[str, object]:
    """Backend that a search against `database_name` would use, without running it."""
    # returns:
    # {
    #   "backend": "ncbi_remote_blast" | "local_blast",   # via _should_use_remote
    #   "database": database_name,
    #   "database_publication_ready": bool,                # _local_blast_database_publication_ready
    # }
bioagent/pipeline/homology.py
search_plan return dict gains one key (existing keys unchanged):


"search_provenance": [
    {
        "program": str,                      # e.g. "blastp"
        "database": str,                     # plan item database
        "backend": "ncbi_remote_blast" | "local_blast",
        "database_publication_ready": bool,
        "completed": bool,                   # True iff program NOT in errors
        "hit_count": int,                    # len(hits_by_program.get(program, []))
        "error": str | None,                 # errors.get(program)
    },
    ...  # one entry per plan item
]
Build it after the run loop, deriving backend/database_publication_ready from self.controller.resolve_backend(item["database"]) and completed/hit_count/error from errors and hits_by_program.

bioagent/research/novelty.py
Replace the body of sequence_similarity_evidence_available; add two module-level helpers:


def publication_grade_search_completed(analysis_summary: dict[str, object] | None) -> bool:
    """True iff search_provenance has a completed entry whose backend is
    ncbi_remote_blast, or local_blast against a publication-ready DB."""

def _is_publication_grade_hit(hit: object) -> bool:
    """True for a non-placeholder hit whose annotations show remote/NCBI provenance.
    Handles both BlastHit objects and jsonable dicts (annotations via get/getattr)."""

def sequence_similarity_evidence_available(analysis_summary: dict[str, object] | None) -> bool:
    # (a) a completed publication-grade search (covers honest zero-hit novelty), OR
    # (b) at least one publication-grade, non-placeholder hit in top_hits/ranked_hits.
bioagent/research/validators.py
Signature change (internal helper):


def _non_publication_blast_databases(
    capability_status: dict[str, object],
    analysis_summary: dict[str, object] | None,
) -> list[str]:
Call site at validators.py:93 passes analysis_summary.

Implementation Plan
blast.py — add BlastController.resolve_backend (above). backend = "ncbi_remote_blast" if self._should_use_remote(database_name) else "local_blast"; database_publication_ready = _local_blast_database_publication_ready(self.settings.database_root, database_name).

homology.py — in search_plan, after computing hits_by_program/errors, build search_provenance (one entry per plan item) and add it to the returned dict.

executor.py — in _step_hit_analysis, after context.analysis = analyze_hits(...), add context.analysis["search_provenance"] = list((context.homology or {}).get("search_provenance", [])). (Both relaxed and primary analysis paths run through this step; the dynamic/Galaxy summaries that set context.analysis directly are non-sequence subtypes and are unaffected.) Refactor _is_remote_blast_hit/_uses_remote_blast_results to call the shared novelty._is_publication_grade_hit to avoid two copies of the predicate.

novelty.py — implement the three functions above. publication_grade_search_completed iterates analysis_summary.get("search_provenance", []): an entry qualifies when entry["completed"] and (backend == "ncbi_remote_blast" or (backend == "local_blast" and entry["database_publication_ready"])). _is_publication_grade_hit reads annotations defensively (dict via .get, object via getattr), returns False for placeholders (reuse is_placeholder_blast_hit for BlastHit; for dicts apply the same accession/description test inline), and True when annotations["remote"] is truthy or annotations["execution_backend"] == "ncbi_remote_blast".

validators.py — _non_publication_blast_databases: first, if publication_grade_search_completed(analysis_summary) → return []. Otherwise run the existing per-DB publication-ready loop (lines 547-560) unchanged. Remove the remote_blast.configured && ready early-return at lines 544-546. Update the call site at line 93 to pass analysis_summary.

Error Handling
analysis_summary is None or lacks search_provenance (pre-execution gate, or non-sequence summary) → publication_grade_search_completed returns False; the methods gate falls through to the per-DB check and blocks tiny/seed DBs. This is the intended fix: capability alone never clears the gate.
A program raised (present in errors) → its search_provenance entry has completed: false and does not satisfy the gate, even if its backend is remote.
Malformed entries (non-dict items in search_provenance, missing keys) are skipped defensively; a missing key is treated as falsy. No exception escapes the helpers.
Mixed hit shapes (BlastHit vs jsonable dict) are both handled by _is_publication_grade_hit.
Test Plan
All tests mock the boundary — no live BLAST/NCBI calls. Use plain dict fixtures for analysis_summary / capability_status.

tests/test_research_validation.py:

Modify test_methods_validation_accepts_remote_blast_fallback_for_sequence_readiness (lines 265-280): capability remote_blast.ready=True alone must now assertFalse pass and include blast_nt/blast_nr in non_publication_blast_databases. Rename to reflect the new contract (e.g. ..._blocks_remote_capability_without_completed_search).
Add test_methods_validation_passes_with_completed_remote_search: pass analysis_summary={"search_provenance": [{"program": "blastp", "database": "nr", "backend": "ncbi_remote_blast", "database_publication_ready": False, "completed": True, "hit_count": 0, "error": None}]} with seed local DBs → assertTrue passed, non_publication_blast_databases == [] (verifies the honest zero-hit case).
Add test_methods_validation_passes_with_full_local_db_search: backend="local_blast", database_publication_ready=True, completed=True → passes.
Add test_methods_validation_blocks_incomplete_remote_search: same as the remote case but completed=False → blocked.
Keep test_methods_validation_blocks_seed_blast_databases_for_preprint_readiness (248-263) and test_sequence_novelty_blocks_without_completed_similarity_evidence (307-323) passing unchanged (no provenance → still blocked).
Add novelty unit tests for sequence_similarity_evidence_available: (a) zero-hit completed remote search → True; (b) hits with annotations.execution_backend == "ncbi_remote_blast" → True; (c) hits without provenance / placeholder hits → False; (d) empty summary → False.
tests/test_research_workflow_executor.py:

Add an assertion that after the hit-analysis step, context.analysis (or the persisted analysis state) contains search_provenance mirroring the homology result.
Run: python -m pytest tests/test_research_validation.py tests/test_research_workflow_executor.py tests/test_research_execution.py -q.

Acceptance Criteria
 BlastController.resolve_backend returns backend + database_publication_ready without executing a search.
 HomologySearchEngine.search_plan result includes search_provenance with one entry per plan item, completed reflecting errors.
 context.analysis["search_provenance"] is populated after _step_hit_analysis for sequence runs.
 _non_publication_blast_databases returns [] only when a publication-grade search completed; remote_blast.ready alone no longer clears it.
 sequence_similarity_evidence_available returns True for a completed remote/full-local search (including zero hits) and for publication-grade hits; False for capability-only, placeholder-only, or untagged hits.
 Methods gate blocks a sequence run whose only BLAST is tiny/seed local DBs with no completed public search.
 Methods gate passes a sequence run with a completed remote (or full-local) search, even with zero hits.
 No duplicated remote-hit predicate: executor reuses novelty._is_publication_grade_hit.
 Updated + new tests pass; full suite for the three touched test modules is green.
Out of Scope (noted, not implemented)
Custom-panel BLAST tagging as diagnostic_panel_blast and top-level complete_report.md placement — no in-repo generator exists; these are run/automation artifacts to be handled separately.