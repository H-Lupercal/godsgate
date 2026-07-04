# A1 — Topic-Facet Query Expansion & Per-Facet Retrieval

## Summary

Attack godsgate's top evidence blocker — *sparse or missing topic-specific literature*
— by making retrieval **facet-driven**: for each evidence facet of a topic, generate
multiple query variants, retrieve per facet, retry an under-covered facet with the next
variant, and emit an **honest per-facet coverage report** that distinguishes a facet
with genuinely no evidence (`uncovered`) from one whose sources failed
(`blocked_by_source`).

This is *not* a new manuscript layer and *not* a new relevance scorer. It upgrades the
existing retrieval orchestrator. The codebase already has the two halves this connects:

- **Facets already exist for scoring.** An `EvidenceContract`
  (`bioagent/research/evidence_contract.py`) decomposes a topic into `evidence_roles`
  (each role = a facet with `required_terms`), and `assess_source_against_contract`
  audits each source, writing `matched_topic_facets` / `covered_evidence_roles` and
  flagging `source_topic_facets_missing` (`bioagent/research/source_relevance.py:158`).
- **But retrieval doesn't use them.** `build_literature_sources`
  (`bioagent/research/sources.py:81`) runs **one query per role** (`build_query_plan`),
  once, with no variant expansion and no retry. So a topic gets a single phrasing per
  facet and is then *blamed at validation* for missing facets it never searched properly.

A1 makes the facets that are used to *judge* evidence also *drive* its retrieval.

It depends on `specs/literature-connector-hardening.md` landing first: that change makes a
source failure surface as `resolution_status="unavailable"` (with `connector_failure`)
instead of a silent placeholder, which is exactly the signal A1 needs to mark a facet
`blocked_by_source` rather than falsely `uncovered`.

## Constraints & Assumptions

1. **Planner role only / Codex executes.** This file is the complete instruction set.

2. **Depends on connector hardening.** Assumes `specs/literature-connector-hardening.md`
   is implemented: connector payloads carry `metadata.resolution_status` ∈
   {`resolved`, `placeholder`, `unavailable`} and, when `unavailable`,
   `metadata.connector_failure` ∈ {`access_denied`, `rate_limited`, `http_error`,
   `connection_failed`} (plus optional `key_required`). A1 reads these; it does not modify
   the connectors.

3. **Scope fence.** A1 adds: (a) a deterministic query-variant generator, (b) a
   per-facet retrieval-with-retry loop inside `build_literature_sources`, (c) a coverage
   diagnostic. A1 does **not** change: `EvidenceContract` construction, the relevance
   scorer (`source_relevance.py`), `assess_source_against_contract`, the dedup logic,
   the readiness gate, or any manuscript code.

4. **Feature-flagged + backward compatible.** New behavior is gated by
   `RetrievalSettings.facet_expansion_enabled` (default `True`). When `False`,
   `build_literature_sources` behaves exactly as today (one query per role). The function
   signature and return type (`list[SourceRecord]`) are unchanged; callers
   (`controller.search_literature`) are unaffected.

5. **Deterministic, no new network primitives.** Variant generation is pure and
   deterministic (no LLM, no `Math.random`). Retrieval still goes through the existing
   `fetch_literature_sources` → connector path; A1 only changes *which queries* run and
   *how many times*. Per-host rate limiting and retry remain the connectors' job.

6. **Bounded fan-out.** Total connector calls per run are capped: at most
   `max_query_variants_per_facet` variants per facet, and a facet stops early once it has
   `facet_target_resolved` resolved sources. Coverage diagnostics must record any variant
   not run due to early-stop (no silent truncation).

7. **Diagnostics follow the existing convention.** Coverage is exposed via a new
   `build_facet_coverage_diagnostics(sources)` that aggregates from per-source metadata,
   mirroring the existing `build_source_diagnostics` / `build_query_plan_diagnostics`
   (`sources.py:291`, `:329`). `build_literature_sources` tags each source with its
   facet/variant so this is reconstructable.

8. **Python / style.** `from __future__ import annotations`, type hints, no comments
   unless matching local density. Python 3.11+.

**Open questions:** none.

## Affected Files

Create:
- `bioagent/research/query_expansion.py` — deterministic per-facet variant generator +
  coverage classification helpers.
- `tests/test_query_expansion.py` — unit tests for variant generation + classification.
- `tests/test_faceted_retrieval.py` — tests for the per-facet loop + coverage diagnostic
  (connectors mocked; no network).

Modify:
- `bioagent/config.py` — add three `RetrievalSettings` fields (auto round-trips).
- `bioagent/research/sources.py` — facet-driven retrieval loop in
  `build_literature_sources`; add `build_facet_coverage_diagnostics`.

Do **not** modify connectors, the relevance scorer, or the gate.

## Public Interfaces

### `bioagent/config.py` — `RetrievalSettings` additions

Add after `openalex_api_key` (introduced by the hardening spec; if that field is not yet
present, add it too per that spec):

```python
    facet_expansion_enabled: bool = True
    facet_target_resolved: int = 2        # resolved sources per facet before early-stop
    max_query_variants_per_facet: int = 4  # includes the primary query
```

No other config edits (round-trips via `_filter_known_keys` + `settings.retrieval.__dict__`).

### `bioagent/research/query_expansion.py`

```python
from __future__ import annotations

import re

# Intentionally small, curated, and case-insensitive. This is the documented extension
# point for recall — add domain synonyms here, do not scatter them elsewhere.
LITERATURE_SYNONYMS: dict[str, list[str]] = {
    "antiphage": ["anti-phage", "phage defense", "phage resistance"],
    "anti-phage": ["antiphage", "phage defense"],
    "defense": ["defence"],
    "defence": ["defense"],
    "bacteriophage": ["phage"],
    "phage": ["bacteriophage"],
    "rna-seq": ["transcriptome", "rna sequencing"],
    "transcriptome": ["rna-seq"],
    "knockout": ["knock-out", "deletion mutant"],
}


def expand_facet_queries(
    primary_query: str,
    required_terms: list[str],
    *,
    max_variants: int = 4,
) -> list[str]:
    """Return an ordered, deduplicated list of query strings for one facet.

    Order (highest precision first): [primary, hyphenation variants, synonym
    substitutions, one broadened variant]. Length is capped at max_variants (>=1);
    the primary is always element 0 and never dropped."""
    ...
```

`expand_facet_queries` behavior (deterministic; all comparisons case-insensitive on a
normalized lowercase copy, but preserve the primary's original casing for element 0):

1. **Primary** — `primary_query` verbatim is always variant 0.
2. **Hyphenation variants** — if the primary contains any hyphenated token (`r"\w+-\w+"`),
   emit up to two variants: one with hyphens replaced by spaces, one with hyphens
   removed (joined). E.g. `"anti-phage system"` → `"anti phage system"`, `"antiphage system"`.
3. **Synonym substitutions** — for each token in the primary that is a key in
   `LITERATURE_SYNONYMS`, emit one variant per synonym, substituting that single token
   (first occurrence) with the synonym. Iterate tokens left-to-right, synonyms in listed
   order. (One substitution per variant; do not combine.)
4. **Broadened** — if the primary has ≥ 3 whitespace tokens, emit one variant that drops
   the **last** token (a low-salience trailing descriptor) to broaden recall.
5. Deduplicate while preserving order (case-insensitive de-dupe; keep first/original
   casing). Truncate to `max_variants`. Always keep element 0.

Also provide the coverage classifier (pure):

```python
def classify_facet_coverage(
    resolved_count: int,
    blocked_connectors: list[dict],
    *,
    target_resolved: int,
) -> str:
    if resolved_count >= target_resolved:
        return "covered"
    if resolved_count > 0:
        return "sparse"
    if blocked_connectors:
        return "blocked_by_source"
    return "uncovered"
```

### `bioagent/research/sources.py` — faceted retrieval

Rewrite the retrieval section of `build_literature_sources` (lines ~90–106). Keep the
signature and `list[SourceRecord]` return. New logic:

```python
    query_plan = build_literature_query_plan(normalized, context=context, evidence_contract=contract)
    runnable = [item for item in query_plan if item.get("query") and not item.get("broad")]
    identity = NetworkIdentity.from_settings(settings)
    target = int(getattr(getattr(settings, "retrieval", None), "facet_target_resolved", 2) or 2)
    max_variants = int(getattr(getattr(settings, "retrieval", None), "max_query_variants_per_facet", 4) or 4)
    expansion_on = bool(getattr(getattr(settings, "retrieval", None), "facet_expansion_enabled", True))

    collected: list[SourceRecord] = []
    if not expansion_on:
        # legacy path (unchanged behavior)
        primary_query = str(runnable[0]["query"]) if runnable else normalized
        for item in runnable or [{"query": primary_query, "role_id": "role-1"}]:
            q = str(item["query"])
            for source in fetch_literature_sources(q, max_results_per_connector=3, identity=identity):
                source.metadata["connector_query"] = q
                source.metadata["query_role_id"] = str(item.get("role_id", "role-1"))
                source.metadata["query_variant"] = q
                collected.append(source)
    else:
        facets = runnable or [{"query": normalized, "role_id": "role-1", "required_terms": contract.required_terms[:8]}]
        for item in facets:
            role_id = str(item.get("role_id", "role-1"))
            primary = str(item["query"])
            req_terms = [str(t) for t in list(item.get("required_terms", []) or [])]
            variants = expand_facet_queries(primary, req_terms, max_variants=max_variants)
            resolved_count = 0
            tried: list[str] = []
            blocked: list[dict] = []
            facet_sources: list[SourceRecord] = []
            for variant in variants:
                tried.append(variant)
                fetched = fetch_literature_sources(variant, max_results_per_connector=3, identity=identity)
                for source in fetched:
                    source.metadata["connector_query"] = variant
                    source.metadata["query_role_id"] = role_id
                    source.metadata["query_variant"] = variant
                    status = str(source.metadata.get("resolution_status") or "")
                    if status == "resolved":
                        resolved_count += 1
                    elif status == "unavailable":
                        blocked.append({
                            "connector": source.database_name,
                            "failure": str(source.metadata.get("connector_failure") or "unknown"),
                            "http_status": source.metadata.get("http_status"),
                        })
                    facet_sources.append(source)
                if resolved_count >= target:
                    break
            facet_status = classify_facet_coverage(resolved_count, blocked, target_resolved=target)
            untried = [v for v in variants if v not in tried]
            for source in facet_sources:
                source.metadata["facet_status"] = facet_status
                source.metadata["facet_variants_tried"] = list(tried)
                source.metadata["facet_variants_untried"] = list(untried)
            collected.extend(facet_sources)

    sources = _deduplicate_sources(collected)
```

The existing post-loop metadata block (`original_prompt`, `derived_literature_queries`,
`query_plan`, `relevance_query`, `evidence_contract`) is preserved as-is.

Add the coverage diagnostic (mirroring `build_query_plan_diagnostics`):

```python
def build_facet_coverage_diagnostics(sources: list[SourceRecord]) -> dict[str, object]:
    by_role: dict[str, dict[str, object]] = {}
    for source in sources:
        role_id = str(source.metadata.get("query_role_id") or "")
        if not role_id:
            continue
        entry = by_role.setdefault(role_id, {
            "role_id": role_id,
            "status": str(source.metadata.get("facet_status") or "uncovered"),
            "variants_tried": list(source.metadata.get("facet_variants_tried", []) or []),
            "variants_untried": list(source.metadata.get("facet_variants_untried", []) or []),
            "resolved_count": 0,
            "blocked_connectors": [],
        })
        status = str(source.metadata.get("resolution_status") or "")
        if status == "resolved":
            entry["resolved_count"] = int(entry["resolved_count"]) + 1
        elif status == "unavailable":
            entry["blocked_connectors"].append({
                "connector": source.database_name,
                "failure": str(source.metadata.get("connector_failure") or "unknown"),
            })
    facets = list(by_role.values())
    summary = {
        "target_per_facet": None,
        "covered": sum(1 for f in facets if f["status"] == "covered"),
        "sparse": sum(1 for f in facets if f["status"] == "sparse"),
        "uncovered": sum(1 for f in facets if f["status"] == "uncovered"),
        "blocked_by_source": sum(1 for f in facets if f["status"] == "blocked_by_source"),
    }
    return {"facets": facets, "summary": summary}
```

(The `status` per facet is authoritative from the loop, written onto every source of that
facet; the diagnostic aggregates resolved/blocked detail for reporting.)

### SourceRecord metadata added by A1

Per source: `query_role_id`, `query_variant`, `connector_query` (already existed),
`facet_status`, `facet_variants_tried`, `facet_variants_untried`. These are additive;
nothing is removed or renamed.

## Implementation Plan

1. `config.py` — add the three `RetrievalSettings` fields (independent).
2. `query_expansion.py` — `LITERATURE_SYNONYMS`, `expand_facet_queries`,
   `classify_facet_coverage` (independent).
3. `sources.py` — import the two new functions; rewrite the retrieval loop behind the
   flag; add `build_facet_coverage_diagnostics` (depends on 1, 2).
4. Tests (depends on 1–3).

## Error Handling

| Situation | Behavior |
|---|---|
| Facet gets ≥ `facet_target_resolved` resolved sources | `status="covered"`; remaining variants not run (recorded in `variants_untried`). |
| Facet gets 1..target-1 resolved | `status="sparse"`. |
| Facet gets 0 resolved, ≥1 connector `unavailable` | `status="blocked_by_source"` (honest — not "no evidence"); `blocked_connectors` lists the failures. |
| Facet gets 0 resolved, no connector failures | `status="uncovered"` (genuinely no evidence found across all variants). |
| `facet_expansion_enabled=False` | Legacy one-query-per-role behavior; sources still tagged `query_role_id`/`query_variant` for diagnostic parity. |
| Empty/whitespace topic | `build_literature_query_plan` returns `[]`; the loop uses the single fallback facet `{normalized}`; coverage reflects it. |
| A variant equals the primary after normalization | De-duplicated by `expand_facet_queries`; not re-run. |

## Test Plan

`tests/test_query_expansion.py` (pure, always run):
- `expand_facet_queries("anti-phage defense system", ["anti-phage","defense","system"], max_variants=4)`
  returns the primary first, includes a hyphenation variant (`"anti phage ..."` or
  `"antiphage ..."`) and a synonym variant (`"defence"`), is deduped, length ≤ 4, element
  0 unchanged.
- A single-token primary yields just `[primary]` (no broadening, no crash).
- `max_variants=1` returns only the primary.
- `classify_facet_coverage`: (3, [], target=2)→"covered"; (1, [], 2)→"sparse";
  (0, [{...}], 2)→"blocked_by_source"; (0, [], 2)→"uncovered".

`tests/test_faceted_retrieval.py` (connectors mocked; no network):
- Monkeypatch `bioagent.research.sources.fetch_literature_sources` to return scripted
  `SourceRecord`s keyed by query string. Build a topic whose contract yields ≥2 roles.
- **Covered/early-stop:** make facet A's primary return 2 resolved sources; assert only
  the primary variant ran for A (others in `variants_untried`), `facet_status=="covered"`.
- **Retry-then-cover:** make facet B's primary return 0 resolved but variant 2 return 2
  resolved; assert ≥2 variants ran and `facet_status=="covered"`.
- **blocked_by_source vs uncovered:** make facet C return only `unavailable` sources
  across all variants → `facet_status=="blocked_by_source"` with `blocked_connectors`
  populated; make facet D return only `placeholder` sources → `facet_status=="uncovered"`.
- **Diagnostic:** call `build_facet_coverage_diagnostics(result)`; assert the `summary`
  counts match and each facet entry has the right `status` and `resolved_count`.
- **Flag off:** with `facet_expansion_enabled=False`, assert one query per role ran
  (legacy behavior) and the function still returns deduped sources.
- **Fan-out bound:** assert total `fetch_literature_sources` calls ≤
  `sum over facets of max_query_variants_per_facet`, and that an early-stopped facet
  recorded its untried variants.

Run the full existing suite; confirm no regression in `sources.py` consumers
(`controller.search_literature`, any sources/relevance tests).

## Acceptance Criteria

- [ ] `RetrievalSettings` has `facet_expansion_enabled` (default `True`),
      `facet_target_resolved` (2), `max_query_variants_per_facet` (4); they round-trip
      through `Settings.load`/`settings_to_toml` with no extra edits.
- [ ] `bioagent/research/query_expansion.py` exists with `LITERATURE_SYNONYMS`,
      `expand_facet_queries` (primary always element 0; ordered precision→recall; deduped;
      capped), and `classify_facet_coverage` matching the four-status rule.
- [ ] `build_literature_sources` retrieves per facet with variant expansion and
      early-stop at `facet_target_resolved`, tags each source with
      `query_role_id`/`query_variant`/`facet_status`/`facet_variants_tried`/`facet_variants_untried`,
      and still returns a deduped `list[SourceRecord]` with all prior metadata intact.
- [ ] A facet with zero resolved sources is `blocked_by_source` iff a connector returned
      `unavailable`, else `uncovered` — the two are never conflated.
- [ ] `build_facet_coverage_diagnostics(sources)` returns `{facets, summary}` with correct
      per-status counts.
- [ ] With `facet_expansion_enabled=False`, behavior matches the current one-query-per-role
      path; no caller changes required.
- [ ] Connector fan-out is bounded by `max_query_variants_per_facet` per facet, with any
      unrun variants recorded (no silent truncation).
- [ ] All new tests pass; the full existing suite passes with no regressions.
- [ ] No changes to connectors, the relevance scorer, the dedup logic, or the gate.
