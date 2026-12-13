# AI Model Phase 1: Public and Precomputed Lookups Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make AlphaFold DB, AlphaMissense, and ESM Atlas trustworthy low-cost model sources with versioned provenance, deterministic fixtures, offline behavior, and honest absence states.

**Architecture:** Keep the three clients independent. Add strict response/file contracts and dataset status metadata, then prove the public tool registry preserves prediction-only evidence semantics.

**Tech Stack:** Python, `urllib`, indexed TSV, JSON fixtures, unittest/pytest.

---

## File map

- Modify `bioagent/integrations/alphafold.py` and `tests/test_structure_controllers.py`.
- Modify `bioagent/integrations/alphamissense.py`, `bioagent/cli.py`, and `tests/test_integration_alphamissense.py`.
- Modify `bioagent/integrations/esm_atlas.py`; create `tests/test_esm_atlas.py`.
- Create sanitized fixtures under `tests/fixtures/model_lookups/`.
- Modify `docs/external-tool-sources.md`, `docs/tool-inventory.md`, `README.md`.

### Task 1: Re-verify and snapshot lookup contracts

**Files:**
- Modify: `docs/external-tool-sources.md`

- [ ] **Step 1: Verify primary sources**

Open the current AlphaFold DB API documentation, AlphaMissense repository/dataset metadata, and ESM Atlas API/documentation. Record access date, exact endpoints, response/file schema, version fields, licenses, expected absence response, and any rate limits. Do not copy request shapes from the old implementation without confirmation.

- [ ] **Step 2: Write the snapshot**

Add three access-dated subsections containing these fixed headings: `Source`, `Contract`, `Version provenance`, `License`, `Absence behavior`, and `Drift risks`. Every URL must be a primary source.

- [ ] **Step 3: Commit**

```bash
git add docs/external-tool-sources.md
git commit -m "docs: verify public model lookup contracts"
```

### Task 2: Harden AlphaFold DB result validation

**Files:**
- Modify: `bioagent/integrations/alphafold.py`
- Modify: `tests/test_structure_controllers.py`
- Create: `tests/fixtures/model_lookups/alphafold_prediction.json`
- Create: `tests/fixtures/model_lookups/alphafold_structure.cif`

- [ ] **Step 1: Add failing fixture tests**

Test a valid metadata list plus mmCIF, an empty list, missing structure URL, non-finite `globalMetricValue`, and structure text lacking recognizable PDB/mmCIF records. Assert absence uses `AlphafoldNotFoundError` and malformed provider output uses a request/schema error rather than not-found.

- [ ] **Step 2: Verify red**

Run: `python3 -m pytest tests/test_structure_controllers.py -q`

Expected: malformed structure/confidence cases fail under the current permissive parser.

- [ ] **Step 3: Implement strict parsing**

Add pure helpers `parse_alphafold_metadata(payload, accession, preferred_format)` and `validate_structure_text(text, format)`; require a list containing an object, a supported structure URL, a finite optional confidence in `[0, 100]`, and recognizable `_atom_site.`/`data_` mmCIF or `ATOM`/`HETATM` PDB content. Preserve `entryId`, `latestVersion`, model date, source URL, and retrieved format.

- [ ] **Step 4: Run tests and commit**

```bash
python3 -m pytest tests/test_structure_controllers.py tests/test_integration_alphafold.py -q
git add bioagent/integrations/alphafold.py tests/test_structure_controllers.py tests/fixtures/model_lookups
git commit -m "fix: validate AlphaFold DB lookup artifacts"
```

### Task 3: Version and validate AlphaMissense indexes

**Files:**
- Modify: `bioagent/integrations/alphamissense.py`
- Modify: `bioagent/cli.py`
- Modify: `tests/test_integration_alphamissense.py`

- [ ] **Step 1: Add failing index-integrity tests**

Build a tiny TSV, create the index, mutate the TSV header/content, and assert the stale index is rejected/rebuilt. Assert invalid score range, unknown class, unsorted repeated accessions, compressed input, and missing required columns fail closed.

- [ ] **Step 2: Verify red**

Run: `python3 -m pytest tests/test_integration_alphamissense.py -q`

Expected: stale-file and repeated-accession tests fail because the current index stores offsets only.

- [ ] **Step 3: Replace the index envelope**

Store `schema_version`, source file size, source mtime nanoseconds, SHA-256 of the header, required-column mapping, dataset version, and accession block map. Reject scores outside `[0, 1]` and classes outside `likely_benign`, `likely_pathogenic`, and `ambiguous`. Detect non-contiguous accession blocks during index construction and raise `AlphaMissenseUnavailableError` rather than returning incomplete results.

- [ ] **Step 4: Add CLI status output**

Extend the existing dataset/status surface to report configured path, exists, uncompressed, schema valid, index valid, dataset version, file size, and source/license without reading the whole dataset during normal `doctor`.

- [ ] **Step 5: Run and commit**

```bash
python3 -m pytest tests/test_integration_alphamissense.py tests/test_ai_model_tools.py -q
git add bioagent/integrations/alphamissense.py bioagent/cli.py tests/test_integration_alphamissense.py
git commit -m "fix: version AlphaMissense lookup indexes"
```

### Task 4: Make ESM Atlas best-effort but schema-strict

**Files:**
- Modify: `bioagent/integrations/esm_atlas.py`
- Create: `tests/test_esm_atlas.py`
- Create: `tests/fixtures/model_lookups/esm_atlas_structure.json`

- [ ] **Step 1: Write failing tests**

Test the verified primary endpoint, a valid structure response, 404, provider unavailability, malformed JSON, unexpected HTML, invalid structure text, and a legacy endpoint only if the source snapshot confirms it remains supported.

- [ ] **Step 2: Verify red**

Run: `python3 -m pytest tests/test_esm_atlas.py -q`

Expected: invalid responses are currently conflated with not-found or accepted too broadly.

- [ ] **Step 3: Implement one verified contract**

Remove speculative endpoint fallback unless verified. Translate 404 to `ModelServiceNotFoundError`, network/5xx to provider unavailable, and schema/structure failures to response-schema/output-invalid errors. Preserve provider model/version and source URL. `available()` remains configuration readiness only and never claims live reachability.

- [ ] **Step 4: Run and commit**

```bash
python3 -m pytest tests/test_esm_atlas.py tests/test_ai_model_tools.py -q
git add bioagent/integrations/esm_atlas.py tests/test_esm_atlas.py tests/fixtures/model_lookups/esm_atlas_structure.json
git commit -m "fix: validate ESM Atlas lookup responses"
```

### Task 5: Registry and scientific-policy regression

**Files:**
- Modify: `tests/test_ai_model_tools.py`
- Modify: `tests/test_model_evidence.py`
- Modify: `README.md`
- Modify: `docs/tool-inventory.md`

- [ ] **Step 1: Add end-to-end fixture tests**

Call AlphaFold DB, AlphaMissense, and ESM Atlas through their controller/tool entry points with fixtures. Assert model/version, input identity, source URL, confidence, artifact format, and prediction claim tier survive serialization. Assert AlphaMissense notes remain non-clinical and ESM Atlas cannot satisfy a required structure execution when unavailable.

- [ ] **Step 2: Update user documentation**

Document no-key requirements, local AlphaMissense storage/versioning, remote data transmission for AlphaFold/ESM Atlas, offline behavior, and exact status commands.

- [ ] **Step 3: Verify Phase 1**

```bash
python3 -m pytest tests/test_structure_controllers.py tests/test_integration_alphamissense.py tests/test_esm_atlas.py tests/test_ai_model_tools.py tests/test_model_evidence.py -q
python3 -m pytest -q
```

Expected: focused and full suites pass; default network tests remain skipped.

- [ ] **Step 4: Commit**

```bash
git add tests/test_ai_model_tools.py tests/test_model_evidence.py README.md docs/tool-inventory.md
git commit -m "docs: complete public model lookup workflow"
```
