# Galaxy Trusted Tools & Sources — Plan Overview

## Summary

Godsgate enforces a trusted-workflow contract for Galaxy execution but has **no
trusted-tool contract**. As a result the capability planner can auto-run a merely
*discovered* DESeq2 Galaxy tool (see
[planner.py](../bioagent/galaxy_capabilities/planner.py) `_plan_deseq2_tool`,
which sets `auto_run_eligible=True` from input metadata alone) and the candidate
model hardcodes `source="galaxy_tool"`
([models.py](../bioagent/galaxy_capabilities/models.py) `from_tool`) so trust
cannot be represented. This plan adds a trusted **tool** registry, a committed
**trusted-source catalog** that delegates trust to authoritative Galaxy curators
(IWC, IUC, WorkflowHub, Dockstore, GTN), and brings the existing **workflow**
registry to the same tiered-trust model.

The work is split into three independently shippable slices. **Codex executes one
slice at a time and must verify the previous slice (its full test command passes)
before starting the next.** This document defines the shared trust model, the
sequencing, and the verification gate between slices. Each slice file is
self-contained and is the authoritative source for its own implementation.

- `specs/galaxy-trusted-tools-slice-1-tool-registry.md`
- `specs/galaxy-trusted-tools-slice-2-source-refresh.md`
- `specs/galaxy-trusted-tools-slice-3-workflow-tier-parity.md`

## The Trust Model (shared across all slices)

Trust is **not** a judgment Godsgate computes. It is delegated to authoritative
Galaxy curators and then locked locally:

1. **Authoritative source.** A workflow/tool is a trust *candidate* only because a
   community curator published it: IWC (workflows), IUC / `tools-iuc` (tool
   wrappers), WorkflowHub / Dockstore (versioned registries), GTN (training).
2. **Committed source catalog.** `configs/galaxy_trusted_sources.toml` is the
   version-controlled source of truth. Each entry records provider, source repo +
   path, a pinned git ref, a content hash, and the declared input/output role
   bindings. Slice 1 seeds it with stable public identifiers and leaves the
   live-fetched `source_ref` / `content_sha256` empty; Slice 2's `galaxy-sources
   refresh` fills those online. The catalog is read offline on the promote/run
   path — no network call ever runs during promotion or execution.
3. **Local promotion.** `galaxy-tools promote --source-id <id>` reads the catalog
   entry and writes a registry entry into `configs/galaxy_tools.toml`, binding it
   to a server tool id. Promotion records provenance; it does not invent trust.
4. **Tiered status.** Registry entries carry a tier:
   - `trusted_provenance` — sourced from the catalog + bound to a server tool id.
   - `trusted_validated` — additionally has a recorded successful run as evidence.
5. **Auto-run rule (decided permissive).** A tool/workflow candidate that matches a
   trusted registry entry of **either** tier is `auto_run_eligible`. A
   discovered-only candidate (no matching registry entry) is **never** auto-run; it
   resolves to `tool_review_required` / `workflow_review_required`. The
   `trusted_validated` tier is recorded for trust/reporting but is **not** an
   auto-run gate by default. A default-OFF config knob
   (`require_validation_for_result_roles`) can make result-bearing roles require
   `trusted_validated`; it is `false` by default so default behavior is permissive.

This dissolves the "how do we verify trustworthiness?" problem: we record that an
entry is exactly what an authoritative curator published, pinned and unchanged, and
bound to a concrete server id.

## Slice Sequencing & Dependencies

| Slice | Delivers | Depends on |
|-------|----------|------------|
| 1 | Trusted **tool** registry, tiered status, committed source catalog (seeded), manifest-backed promotion, planner gating that stops unsafe discovered-tool auto-run, `GalaxyToolReviewRequired` + artifacts, `galaxy-tools` CLI, a unified `galaxy.trusted_execution` doctor check (workflow OR tool coverage), agent tools, test rewrite. | nothing (foundation) |
| 2 | `galaxy-sources` CLI with online `refresh` that fetches IWC/IUC/WorkflowHub/Dockstore, computes `content_sha256` + resolves `source_ref`, and writes a **proposed** catalog diff that a human applies offline. Network quarantined to `refresh`. | Slice 1's `TrustedSourceCatalog` schema |
| 3 | Tier parity for the **workflow** registry: add `trusted_provenance` / `trusted_validated` status, provenance fields, validation evidence, and the same permissive auto-run rule + optional gate; wire the IWC `iwc_rnaseq_de` catalog entry into workflow promotion. | Slice 1's tier model + catalog |

## Verification Gate Between Slices

Before starting slice N+1, Codex MUST confirm slice N is green:

```bash
python3 -m pytest -q
```

The full suite must pass (the project baseline is a green suite; see the project's
memory note that the suite was 318 passed at last audit). Each slice file lists the
**new/changed** test files it adds and the focused command to run them; the full
suite is the gate.

## Global Constraints (apply to every slice)

- **Portability / no device hardcoding.** Committed code must run for any cloner.
  No absolute paths, no machine-specific values, no secrets. Tests must be
  hermetic: no live network, no live Galaxy server. This is enforced by
  `tests/test_portability.py`; do not break it. (Online behavior in Slice 2 is
  exercised only through a mocked HTTP boundary.)
- **Honest status.** A tool/workflow that cannot be bound to a trusted registry
  entry must be reported as review-required / blocked — never silently auto-run and
  never labeled "completed". Preserve the existing
  `classify_galaxy_execution_status` semantics in
  [galaxy.py](../bioagent/integrations/galaxy.py).
- **Mirror existing patterns.** The tool registry mirrors
  [bioagent/galaxy_workflows/registry.py](../bioagent/galaxy_workflows/registry.py);
  the `galaxy-tools` CLI mirrors the `galaxy-workflows` CLI
  ([cli.py:129-321](../bioagent/cli.py#L129-L321)); the tool review artifacts mirror
  the workflow review artifacts
  ([controller.py:794-876](../bioagent/controller.py#L794-L876),
  [executor.py:1198-1258](../bioagent/workflow/executor.py#L1198-L1258)). Match the
  surrounding code's style, naming, and helper conventions (`_string_dict`,
  `_string_list`, `_normalize_choice`, `_toml_value`, `_safe_identifier`).
- **No behavior change outside the Galaxy subsystem.** Do not touch BLAST, DIAMOND,
  domains, alignment, retrieval, or Hermes code paths.
