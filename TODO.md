# Godsgate Roadmap

A complete, evidence-backed roadmap of what needs to get done. Code status claims
should be grounded in the current codebase (cited as `path:line` or `path`).
External-tool claims should cite official source URLs plus the verification date;
where a fact could not be verified, it is flagged `UNVERIFIED — confirm before
routing user work`.

Before handing a track to a blind executor, preserve its external-source evidence
in a durable snapshot such as `docs/external-tool-sources.md` or
`configs/external_tool_sources.toml` with URL, access date, checked fields,
server-specific notes, and license/terms caveats.

## How To Read This Roadmap

- **Evidence** lines cite the code that makes a claim true (what already exists,
  what is missing, why a thing is needed).
- **External docs** lines cite the tool's official documentation with the verified
  license, access model, and runtime, so an executor (Codex) does not have to
  re-research before implementing.
- **External docs are advisory until snapshotted.** If a source URL, license,
  server tool id, endpoint, or model access term is not recorded in a durable
  source snapshot, re-check it before implementation.
- **Acceptance** lines are verifiable checks, not prose intent.
- Tracks are ordered by return on investment and dependency. Track A unblocks the
  most real runs and should land before the science-executor expansion in
  Tracks B–F.

---

## Current State (Evidence-Backed)

### What actually executes today

- Agent-callable tools registered in `bioagent/tools/registry.py`:
  `fetch_ncbi_data`, `run_blast`, `run_alignment`, `annotate_domains`,
  `search_databases`, `search_literature`, `summarize_function`,
  `route_analysis_workflow`, `resolve_pipeline_inputs`,
  `discover_public_datasets`, `stage_public_dataset`, plus the Galaxy
  orchestration set (`discover_galaxy_capabilities`, `discover_galaxy_workflows`,
  `list_galaxy_tools`, `list_galaxy_workflows`, `plan_galaxy_execution`,
  `validate_galaxy_tool_registry`, `validate_galaxy_workflow_registry`,
  `validate_galaxy_capability_plan`, `submit_galaxy_job`, `poll_galaxy_job`,
  `download_galaxy_artifact`, `inspect_galaxy_histories`).
- Local scientific tools that genuinely run: BLAST+ (`bioagent/integrations/blast.py`),
  DIAMOND (`bioagent/integrations/diamond.py`), MAFFT/Clustal Omega alignment
  (`bioagent/integrations/alignment.py`), and Pfam `hmmscan` domain annotation
  (`bioagent/datasets/pfam.py`). No structure prediction, protein language model,
  variant calling, or imaging executor runs today.
- A rich **read-only routed database connector layer** already exists under
  `bioagent/databases/`: structure (`structure/pdb.py` = RCSB, plus `cath.py`,
  `scop.py`, `superfamily.py`), domains (`domains/pfam.py`, `cdd.py`, `prosite.py`,
  `smart.py`, `tigrfams.py`), UniProt (`uniprot/client.py`), Ensembl, NCBI
  (gene/protein/refseq/genbank/ena/ddbj/blast), pathways (KEGG/Reactome/PANTHER/
  BioCyc/BRENDA/CAZy/MEROPS), orthology (eggNOG/OMA/OrthoDB), interactions
  (STRING/BioGRID), ncRNA (Rfam/miRBase/NONCODE), expression (GEO/ArrayExpress),
  and genome browsers (UCSC). A connector existing in this layer does **not** mean
  the connector is live-quality, endpoint-current, or manuscript-ready; each
  connector still needs a readiness check before being promoted as active evidence.
- Multi-source literature retrieval exists in
  `bioagent/research/literature_connectors.py`: PubMed, Europe PMC, Crossref,
  OpenAlex, bioRxiv, medRxiv.
- Galaxy plumbing is BioBlend-first with an honest auth probe
  (`bioagent/integrations/galaxy.py:102` `authenticated_probe` returns
  `service_reachable` / `authenticated` / `blocker` where a 401 maps to
  `auth_required_401` and a missing key maps to `api_key_missing`). Execution is
  gated on a real API key plus an activated account.
- Galaxy trusted tool state is mixed and must stay precise:
  `configs/galaxy_tools.toml:4` has DESeq2 as `trusted_validated`, and
  `configs/galaxy_tools.toml:19` / `:34` have edgeR and limma-voom as
  `trusted_provenance`; `configs/galaxy_workflows.toml:1` still contains only the
  registry header and commented examples, so there are no active trusted workflows
  yet. Trusted source/catalog presence is not the same thing as a runnable
  workflow or a live smoke-tested capability.
- Local dataset management exists for BLAST, DIAMOND, and Pfam
  (`bioagent/datasets/{blast,diamond,pfam}.py`), including a publication-ready vs
  seed-only check (`bioagent/datasets/blast.py:62` `_publication_ready`).
- Post-run verification already exists
  (`bioagent/research/post_run_verification.py:118`
  `build_post_run_verification_plan`, surfaced via the `verify-run` CLI command at
  `bioagent/cli.py:95`); it classifies blocked checks and feasible next checks.
- The honest preprint readiness gate is implemented
  (`bioagent/workflow/executor.py:1859` emits `# Preprint Readiness Blocked`) and
  is the intended output when evidence/execution is insufficient
  (`docs/codex-next-steps.md`).

### What is aspirational (must be classified BLOCKED, never silently "done")

- No `bioagent/integrations/` modules exist for ESM/ESMC, AlphaFold 3, GigaTIME,
  BioNeMo, Parabricks, or external skills. Present integrations are only
  `alignment.py`, `blast.py`, `diamond.py`, `ensembl.py`, `galaxy.py`,
  `http_client.py`, `local_mirror.py`, `ncbi.py`, `uniprot.py`.
- No config dataclasses exist for any model executor. `bioagent/config.py`
  defines only `Pipeline/Retrieval/Database/DatasetAcquisition/
  GalaxyWorkflowRegistry/GalaxyToolRegistry/Novelty/Blast/Diamond/Domain/
  Alignment/Hermes/Galaxy/GalaxyServer/Settings`.
- Branches such as topology, coiled-coil, phylogeny, synteny, and custom-HMM have
  no real executor and must be reported BLOCKED rather than feasible.

### The blockers that actually fail runs today (from the run audit)

`docs/codex-next-steps.md` reports the top blockers across 2160 audited runs are
evidence/execution quality, not manuscript formatting:

- insufficient relevant resolved sources / `source_topic_facets_missing`
  (`bioagent/research/validators.py:200`)
- placeholder-dominated evidence
- seed-only / non-publication BLAST databases
- Galaxy API/workflow/tool mapping unavailable or unauthenticated
- citation truth still needs manual audit

**Implication:** the highest-ROI work is Track A (operational honesty and evidence
quality), not adding more science models. Models add signal only after a run can
reliably gather relevant evidence and execute at least one real pipeline.

---

## Guiding Principles (Do Not Regress)

- Do not turn Godsgate into a giant ML repository. Add models as optional
  executors behind the tool registry, not as the product.
- Model outputs are computational/theoretical evidence. Capture provenance,
  confidence, caveats, and disagreement; never present predictions as experimental
  truth.
- The product is the ranked, evidence-backed biological explanation, not the raw
  model output.
- Every executor fails closed when credentials, model access, databases, GPU,
  Docker, or required inputs are missing.
- An honest `# Preprint Readiness Blocked` is the correct output when evidence is
  sparse, placeholder-dominated, seed-only, unexecuted, or when scaffold text
  would leak. Do not relax the gate to produce a manuscript
  (`docs/codex-next-steps.md`).
- Default install stays lightweight; heavy ML stacks remain optional,
  containerized, API-backed, or external-job backed.
- Clinical, diagnostic, therapeutic, pathogen/toxin, binder-design, ligand-
  screening, and commercial-use claims require explicit validation and licensing
  review gates.

---

## Shared Evidence Contract (Prerequisite For Model-Backed Evidence)

Before any model-backed connector lands, add a shared `foundation_model_evidence`
artifact so every executor produces normalized Godsgate artifacts. Read-only
database hardening in Track B can proceed before this contract when it only
improves curated metadata, but any predicted-structure/model-derived evidence
that flows into claims must use the contract.

Required fields: `tool_name`, `tool_version`, `provider`, `model_id`,
`model_version_or_ref`, `source_urls`, `license_or_terms_url`,
`usage_constraints`, `input_type`, `input_identifier`, `input_hash`, `parameters`,
`outputs`, `confidence`, `evidence_claims`, `provenance`, `limitations`,
`cache_key`.

Every connector records its evidence class: experimental, curated database,
computational prediction, theoretical model output, literature-backed, or
unvalidated.

These artifacts must be consumable by the existing sources, claims, citations,
diagnostics, evidence-graph, validation, reproducibility, manuscript, supplement,
and packaging flows.

- **Affected files:** new `bioagent/research/evidence_contract.py` extension (a
  `foundation_model_evidence` schema; the module already exists and defines
  blockers at `bioagent/research/evidence_contract.py:265`), consumed by
  `bioagent/research/{sources,claims,citations,evidence_graph}.py`.
- **Acceptance:** a connector can emit a `foundation_model_evidence` record that
  round-trips through evidence-graph and validation without being mistaken for
  experimental evidence; a test asserts the evidence class is preserved end to end.

---

## Track A — Operational Honesty, Evidence Quality & Galaxy Capability (highest ROI)

These items attack the blockers that actually fail runs today. None of them
require GPUs, commercial APIs, or new science models. Land Track A first.

### A1. Topic-facet query expansion (attack `source_topic_facets_missing`) — TOP RECOMMENDATION

- **Goal:** raise relevant-source recall by expanding a query into topic facets
  (synonyms, MeSH-style terms, organism/context, sub-questions) before calling the
  existing literature/database connectors, so runs fill facets instead of blocking.
- **Evidence:** the facet logic currently *measures* matched facets
  (`bioagent/research/source_relevance.py:158` `matched_topic_facets`) and *blocks*
  on missing ones (`bioagent/research/validators.py:200` raises
  `source_topic_facets_missing`). There is already a basic deterministic query
  planner (`bioagent/research/sources.py:90` builds a literature query plan;
  `bioagent/research/sources.py:114` defines `build_literature_query_plan`), but it
  is not yet driven by missing-facet yield, synonym expansion, MeSH-style terms, or
  per-facet retry feedback. The connectors already exist and are broad
  (`bioagent/research/literature_connectors.py`: PubMed/Europe PMC/Crossref/
  OpenAlex/bioRxiv/medRxiv); the only synonym handling is UniProt-specific
  (`bioagent/integrations/uniprot.py:56`). This is retrieval orchestration, not a
  new connector. `source_topic_facets_missing` is the #1 audited blocker
  (`docs/codex-next-steps.md`).
- **Implementation shape:** extend/wrap the existing literature query planner with a
  `topic_facet_query_expander` that consumes the evidence contract, required
  facets, organisms, entities, methods, and missing-facet diagnostics, then
  generates bounded query variants per facet (exact phrase; entity + organism;
  entity + method; synonym/alias; MeSH-style phrase; focused sub-question). Route
  expanded queries through existing connectors. Store `derived_literature_queries`,
  `facet_query_map`, `query_expansion_reason`, and per-query source yield in source
  metadata; deduplicate across queries and record which query recovered each source.
- **Affected files:** new `bioagent/research/topic_facets.py`, plus targeted changes
  to `bioagent/research/sources.py` and `bioagent/research/literature_review.py`
  before connector fan-out.
- **Acceptance:** a topic with missing facets gets expanded queries; resolved
  relevant sources can clear the facet blocker without weakening the validator; if
  expanded retrieval still cannot cover the facets, the run remains blocked. Test
  compares pre/post recall on a recorded fixture with mocked connectors.

### A2. Per-run "explain the block → shortest path to unblock"

- **Goal:** turn a `# Preprint Readiness Blocked` run into a single, prioritized
  remediation checklist (which evidence is sparse, which DBs are seed-only, what to
  install/configure, what to re-run). This is per-run triage, distinct from
  first-run onboarding (G1).
- **Evidence:** remediation today is partially built but scattered —
  `bioagent/research/post_run_verification.py:118` already classifies
  `blocked_checks` and `feasible_next_checks`, with ad-hoc `next_steps` strings in
  `bioagent/workflow/executor.py:2560` and `bioagent/pipeline/inference.py:125`,
  and novelty remediation in `bioagent/research/novelty.py:161`. No single surface
  maps readiness-block reasons to concrete user actions.
- **Affected files:** extend `bioagent/research/post_run_verification.py` (centralize
  next-step generation); surface through `verify-run` / `inspect-run`
  (`bioagent/cli.py:95`, `bioagent/cli.py:87`).
- **Acceptance:** `verify-run`/`inspect-run` on a blocked run prints an ordered
  list naming the exact blocker, the exact fix, and the re-run command; a test
  asserts each known blocker reason yields a non-empty actionable step.

### A3. Automated citation verification (live DOI/PMID resolution)

- **Goal:** resolve every cited reference, confirm title/author/year, and flag
  fabricated, mismatched, unresolved, duplicate, or off-topic citations into the
  existing `citation_errors.json` artifact. Keep citation truth as a
  scientific-integrity gate, not formatting.
- **Evidence:** `bioagent/research/citations.py` has only `build_citations` and
  `write_citation_outputs` — no live resolution. `docs/codex-next-steps.md` states
  "citation truth still needs manual audit." Resolvers already exist
  (`bioagent/research/literature_connectors.py`).
- **External docs (verified 2026-06-21):** Crossref REST
  `https://api.crossref.org/works/{doi}` and Europe PMC
  `https://www.ebi.ac.uk/europepmc/webservices/rest/search` are public no-auth JSON
  APIs already used by the connectors.
- **Acceptance:** a fabricated DOI and a real-but-mismatched title are both flagged
  in `quality_checks/citation_errors.json`; a verified citation passes; resolver
  calls are cached/rate-limited and fail closed to an explicit `citation_unverified`
  warning when the network/API is unavailable; tests mock the resolver boundary.

### A4. Bare-symbol / organism disambiguation at input

- **Goal:** detect a bare gene/protein symbol with no organism (`TP53`, `BRCA1`,
  `APOE`, `CFTR`) and return guided disambiguation (offer `TP53 [Homo sapiens]`, or
  default-with-warning recorded in provenance) instead of an ambiguous/failed run.
- **Evidence:** `docs/codex-next-steps.md` names this as a recurring *class* of
  avoidable failures. The retrieval layer already has an organism-hint guard
  (`bioagent/pipeline/retrieval.py:25` `OrganismHintRequiredError`, raised at
  `bioagent/pipeline/retrieval.py:93`), so this work should make that behavior
  consistent, user-facing, and artifactized rather than adding a parallel parser.
  Input parsing coverage lives in `tests/test_input_parser.py`.
- **Affected files:** input parser/retrieval UX plus `run`/`research-paper` CLI entry
  points (`bioagent/cli.py:55`, `bioagent/cli.py:71`).
- **Acceptance:** bare `TP53` yields a guided message (or labeled default), not a
  traceback or silent wrong route; new case in `tests/test_input_parser.py`.

### A5. Promote the run-audit script to a first-class CLI

- **Goal:** expose `scripts/audit_godsgate_runs.py` as `bioagent.cli audit` with a
  compact "top blockers across run roots" rollup and trend view, used as a
  regression dashboard while A1–A4 land.
- **Evidence:** the script exists (`scripts/audit_godsgate_runs.py`, 16993 bytes)
  but is not a subcommand — `bioagent/cli.py` has no `audit` parser. It already
  writes `docs/run-audit.{md,json}` (`docs/codex-next-steps.md`).
- **Acceptance:** `python3 -m bioagent.cli audit --root outputs` prints the blocker
  histogram and writes the same artifacts; smoke test against a tiny fixture tree.

### A6. Finish trusted Galaxy execution (bulk RNA-seq count-matrix first)

- **Goal:** complete the trusted Galaxy capability path so the bulk
  RNA-seq-from-count-matrix contract runs end to end (stage → bind → run → poll →
  download → normalize), with honest blocking when no safe route exists.
- **Evidence:** active plan in `docs/codex-next-steps.md` ("Current Galaxy
  Handoff"). Plumbing, trusted registries, the auth probe
  (`bioagent/integrations/galaxy.py:102`), and capability/tool/workflow CLIs
  (`bioagent/cli.py:136`, `:155`, `:174`) exist. Current state is mixed:
  `configs/galaxy_tools.toml` contains DESeq2 (`trusted_validated`) plus edgeR and
  limma-voom (`trusted_provenance`) tool entries, while
  `configs/galaxy_workflows.toml` has no active promoted workflows. The near-term
  target is not "Galaxy exists"; it is "each advertised bulk RNA-seq route is
  either end-to-end runnable and artifact-normalized, or it blocks with the exact
  missing trust/planner/auth/live-smoke reason." Single-cell, raw FASTQ,
  microbiome, assembly, and imaging follow one contract at a time after bulk
  RNA-seq is real.
- **External docs (verified 2026-06-21):** public Galaxy `https://usegalaxy.org`
  via BioBlend; a per-server API key (or `GODSGATE_GALAXY_BASE_API_KEY`) plus an
  activated account are required (`README.md`).
- **Acceptance:** with a key, a count matrix + sample sheet runs through a trusted
  Galaxy route (tool or workflow) to terminal success and downloads outputs;
  without a key it blocks with `api_key_missing`/`auth_required_401` and fabricates
  nothing. Covered by `tests/test_galaxy_capabilities.py`,
  `tests/test_galaxy_workflow_selector.py`, `tests/test_research_workflow_executor.py`
  with the network boundary mocked.

### A7. File-type and role detector (one half of the highest-impact short-term pair)

- **Goal:** identify input roles — genome FASTA, protein FASTA, FASTQ, BAM, GFF/GTF,
  count matrix, sample sheet, image, VCF, AnnData/h5ad — and use detected roles to
  say which local, Galaxy, or optional-executor routes are eligible. Store
  role-detection provenance and confidence.
- **Evidence:** routing today depends on explicit CLI flags
  (`--count-matrix`, `--sample-sheet`, `--image-input`, `--galaxy-input role=...`,
  `README.md`); there is no automatic role detector to drive eligibility.
- **Acceptance:** a directory of mixed inputs yields a role→route eligibility map
  with confidence; ambiguous files are flagged, not guessed; covered by a new test.

### A8. Galaxy tool templates for genome annotation (the other half of the pair)

- **Goal:** add runnable single-tool templates for Bakta, Prokka, and BUSCO so the
  path "genome FASTA → Galaxy tool → GFF/protein/summary → honest report" works.
  Keep eukaryotic tools (BRAKER3, Maker, Funannotate) as *workflow candidates*
  until their single-tool input/output contracts are tested.
- **Evidence:** the trusted Galaxy tool registry and planner templates exist
  (`bioagent/galaxy_tools/`, `configs/galaxy_tools.toml`, CLIs at
  `bioagent/cli.py:155`), but no annotation tool is wired as runnable.
- **External docs (verified 2026-06-21):**
  - Bakta — bacterial/MAG/plasmid annotation, **GPL-3.0**, FASTA in →
    GFF3/GenBank/protein FASTA/TSV/JSON out, available in the Galaxy Toolshed,
    requires a downloaded DB (light 1.3 GB / full 30 GB), CPU-only (~10 min/genome).
    Repo: `https://github.com/oschwengers/bakta`.
  - Prokka — bacterial/archaeal/viral annotation wrapper (Aragorn, RNAmmer,
    Prodigal, BLAST/SwissProt, HMMER/TIGR+Pfam, SignalP). Galaxy wrapper licensing
    and exact `tool_id` are server-specific; verify the target server
    (`usegalaxy.org` for this machine) before promotion. Docs:
    `https://training.galaxyproject.org/training-material/topics/genome-annotation/tutorials/annotation-with-prokka/tutorial.html`.
  - BUSCO — genome/gene-set/transcriptome completeness QC via conserved single-copy
    orthologs. License `UNVERIFIED — confirm at https://busco.ezlab.org`.
- **Acceptance:** with a configured Galaxy key, a bacterial genome FASTA runs Bakta
  (or Prokka) and BUSCO to success and produces normalized Godsgate artifacts;
  without the DB/key it blocks honestly; the eukaryotic tools remain candidates.

### A9. Galaxy "trusted but not runnable" report + run capability matrix

- **Goal:** a CLI/doctor view that lists trusted tools, cataloged sources, pinned
  workflows, and exactly *why* each cannot run yet, distinguishing states:
  `trusted_source`, `trusted_registry_entry`, `planner_template`, `live_visible`,
  `workflow_imported`, `end_to_end_smoke_tested`. Surface a compact capability
  matrix and reuse it in doctor/onboarding and block explanations (A2):

```text
Task                         Local   Galaxy   Trusted   Runnable
Bulk RNA-seq DESeq2          no      yes      yes       planner-ready; smoke pending
Bulk RNA-seq edgeR/limma     no      yes      yes       no live-smoke parity yet
Genome annotation Bakta      no      yes      source    no
BUSCO assembly QC            maybe   yes      source    no
Image segmentation           no      source   source    no
```

- **Evidence:** trusted-source vs registry vs live-visible are already distinct
  concepts in the Galaxy code (`bioagent/galaxy_sources/`, `bioagent/galaxy_tools/`,
  `bioagent/galaxy_capabilities/`) but are not surfaced as one honest readiness
  matrix. A 401 must read as BLOCKED, not "supported."
- **Acceptance:** the report classifies each capability into exactly one state and
  never shows `runnable=yes` for a trusted-but-unimported tool; covered by a test.

### A10. Workflow import/promote helper + tool-promotion safety checklist

- **Goal:** add a command to import a pinned IWC workflow into the user's Galaxy
  account, capture the real server-bound `workflow_id`, validate input/output role
  mappings, and promote only after import + validation succeed:

```bash
python3 -m bioagent.cli galaxy-workflows import-source --source-id iwc_genome_annotation_braker3
```

  Before any tool is promoted, verify: source provenance, content hash, live tool
  visibility, input names, output names, test-fixture availability, and planner
  template support. A trusted tool without a planner template is reported
  "trusted but not runnable" (A9).
- **Evidence:** discover/validate/promote already exist for workflows and tools
  (`bioagent/cli.py:143-146`, `:165-171`), but there is no account-bound
  import-source step capturing the real `workflow_id`.
- **External docs (verified 2026-06-21):** IWC (Intergalactic Workflow Commission,
  `https://iwc.galaxyproject.org`) is a curated, peer-reviewed, versioned library
  (121 workflows across 20+ categories incl. genome annotation); workflows are
  under their respective open-source licenses and are also on Dockstore/WorkflowHub.
- **Acceptance:** import binds a real `workflow_id`, validation checks roles, and
  promotion is refused if any checklist item fails; mocked in
  `tests/test_galaxy_workflow_registry.py`.

### A11. Small live Galaxy smoke runs (optional integration tests)

- **Goal:** tiny known-good inputs for DESeq2, Bakta/Prokka, BUSCO, and image
  segmentation that prove upload → execution → polling → download → normalization.
  Keep optional and clearly marked live/integration.
- **Evidence:** current Galaxy tests mock the boundary
  (`tests/test_galaxy_integration.py`); there is no opt-in live smoke path.
- **Acceptance:** a marked live test runs end to end against a configured server and
  is skipped by default when no key is present.

### A12. Per-run artifact browser/index

- **Goal:** produce a clean `index.json` / `index.html` per run listing inputs,
  tools, Galaxy jobs, downloaded outputs, evidence claims, warnings, blockers, and
  next actions.
- **Evidence:** runs already emit many artifacts (`README.md` "Core Run Outputs",
  `bioagent/export/`) but no single navigable index ties them together with the
  blockers/next-actions from A2.
- **Acceptance:** every run directory gets an `index.json` enumerating artifacts +
  blockers + next actions; `inspect-run` can render it; covered by a test.

---

## Track B — Phase 1: Read-Only Evidence Connectors

High-signal, cheap, reduce overclaiming. Read-only public APIs (no GPU). Land
before any model inference. Baseline question they answer: *does model evidence add
signal beyond BLAST/Pfam/curated database evidence alone?*

### B1. AlphaFold DB lookup — `tool.alphafold_db.lookup` (NEW)

- **Goal:** fetch existing predicted structures by UniProt accession before
  expensive prediction; record they are predictions, not experimental structures;
  store pLDDT/PAE confidence.
- **Evidence:** no AlphaFold connector exists; `bioagent/databases/structure/` has
  only `pdb.py`, `cath.py`, `scop.py`, `superfamily.py`.
- **External docs (verified 2026-06-21):** public REST, no auth.
  `GET https://alphafold.ebi.ac.uk/api/prediction/{uniprot_accession}` returns JSON
  with `entryId` (e.g. `AF-P00520-F1`), `cifUrl`/`pdbUrl`/`bcifUrl`,
  `paeImageUrl`/`paeDocUrl`, `globalMetricValue` (overall pLDDT 0–100),
  `fractionPlddtVeryHigh/Confident/Low/VeryLow`, `modelCreatedDate`,
  `latestVersion`, sequence + organism fields. Data CC-BY-4.0. Docs:
  `https://alphafold.ebi.ac.uk/api-docs`.
- **Affected files:** new `bioagent/databases/structure/alphafold.py`, routed via
  `bioagent/databases/router.py`; `ToolSpec` in `bioagent/tools/registry.py`.
- **Acceptance:** known accession returns pLDDT + structure URLs tagged
  `computational prediction`; missing accession fails closed; mocked in
  `tests/test_alphafold_db.py`.

### B2. RCSB PDB evidence — extend existing connector

- **Goal:** prefer experimental over predicted structures; capture method,
  resolution, ligands, assemblies, citations.
- **Evidence:** connector already exists at `bioagent/databases/structure/pdb.py` —
  audit/extend, do not recreate.
- **External docs (verified 2026-06-21):** public, no auth, no rate limit (batch
  ≤1000 IDs). REST base `https://data.rcsb.org/rest/v1/core/entry/{pdb_id}`,
  `.../polymer_entity/{id}/{entity_id}`,
  `.../polymer_entity_instance/{id}/{chain_id}`; GraphQL at
  `https://data.rcsb.org/graphql`. Metadata: method, citations, sequences/taxonomy,
  ligands, domain assignments. Docs: `https://data.rcsb.org/`.
- **Acceptance:** an entry returns method + resolution + ligands + primary citation;
  predicted-vs-experimental preference asserted in a test.

### B3. InterPro / Pfam / GO connector — unify existing domain connectors (NEW unified surface)

- **Goal:** one InterPro-backed connector capturing InterPro entries, Pfam domains,
  PANTHER/CDD/Gene3D/SMART mappings, and GO terms — the baseline ESMC/structure
  models must beat.
- **Evidence:** member-database connectors exist
  (`bioagent/databases/domains/{pfam,cdd,smart,prosite,tigrfams}.py`,
  `bioagent/databases/pathways/panther.py`) but no unified InterPro connector.
- **External docs (verified 2026-06-21):** public REST
  `https://www.ebi.ac.uk/interpro/api/` with endpoints `entry`, `protein`,
  `structure`, `taxonomy`, `proteome`, `set`, `utils`; JSON/TSV. Integrates Pfam
  38.2, PANTHER 19.0, CDD 3.21, CATH-Gene3D 4.3.0, SMART 9.0, GO. No auth
  documented.
- **Affected files:** new `bioagent/databases/domains/interpro.py`, routed in
  `bioagent/databases/router.py`.
- **Acceptance:** a UniProt accession returns InterPro entries + Pfam domains + GO
  terms in one normalized record; mocked in a new `tests/test_interpro.py`.

### B4. Foldseek structure search — `tool.structure.foldseek_search` (NEW)

- **Goal:** remote structural homology / fold comparison / clustering /
  model-disagreement analysis against PDB, AlphaFoldDB, and ESMAtlas-scale sets.
- **Evidence:** no Foldseek integration exists.
- **External docs (verified 2026-06-21):** **GPL-3.0** (keep it an optional local
  tool; do not vendor). Install `conda install -c conda-forge -c bioconda foldseek`
  or static binaries at `https://mmseqs.com/foldseek`. Searches PDB,
  AlphaFold/UniProt+Proteome+Swiss-Prot, ESMAtlas30. CLI: `easy-search`,
  `easy-cluster`, `easy-multimersearch`, `createdb`, `databases`. Web search at
  `search.foldseek.com` (no documented programmatic API). CPU with optional GPU.
  Repo: `https://github.com/steineggerlab/foldseek`.
- **Affected files:** new `bioagent/integrations/foldseek.py`; `ToolSpec` in
  registry; doctor binary check.
- **Acceptance:** with Foldseek installed, a query structure returns ranked hits
  tagged `computational prediction`; without the binary it fails closed; mocked in
  tests.

### B5. ESM Atlas lookup — read-only, before any ESMFold inference (NEW)

- **Goal:** find existing ESM-derived structure/context evidence before running
  ESMFold; keep separate from EvolutionaryScale ESMC inference (C1).
- **Evidence:** no ESM integration exists in `bioagent/integrations/`.
- **External docs (verified 2026-06-21):** the ESM Metagenomic Atlas is a Meta AI
  resource at `https://esmatlas.com` covering hundreds of millions of predicted
  metagenomic structures with a fold/search interface. Programmatic API surface and
  data-use terms are `UNVERIFIED — confirm at https://esmatlas.com before routing`
  (the `/about` page is JS-rendered).
- **Acceptance:** lookup returns predicted-structure evidence tagged `computational
  prediction` with the Atlas as provenance; fails closed when unreachable; mocked.

---

## Track C — Phase 2–3: Model-Backed Executors & Hypothesis Ranking

The first model-backed connector, then structure comparison and ranked hypotheses.
Requires the Shared Evidence Contract.

### C1. EvolutionaryScale ESM (ESMC) integration

> **Naming correction.** The earlier roadmap called this "Biohub ESMC." The models
> are developed by the **EvolutionaryScale** team. The platform/API is now at
> `biohub.ai` (migrated from `forge.evolutionaryscale.ai`); the canonical repo is
> `github.com/evolutionaryscale/esm` (the `Biohub/esm` path redirects there). Keep
> the `biohub.ai` endpoint but attribute the models to EvolutionaryScale.

- **Goal:** add ESMC as the first model-backed connector for embeddings, sequence
  scoring, remote similarity, novelty, and functional evidence; keep ESMFold2 as a
  separate optional structure executor (C2).
- **Evidence:** no ESM module or config exists.
- **External docs (verified 2026-06-21):** code and weights are **MIT**. Access via
  the Biohub platform (`https://biohub.ai`, developer-console API token,
  credits/rate limits), Hugging Face weights, or local install. ESMC = embeddings +
  logits; ESM3 = multimodal generative model. The platform enforces an Acceptable
  Use Policy with guardrails that "detect and restrict the use of keywords and
  sequences corresponding to controlled pathogens and toxins" — Godsgate must
  preserve those restrictions. Repo: `https://github.com/evolutionaryscale/esm`.
- **Affected files:** new `bioagent/integrations/biohub_esm.py` (leave room for a
  higher-level `bioagent/integrations/esm.py` wrapper over Biohub + local HF), an
  `ESMSettings`/`BiohubSettings` dataclass in `bioagent/config.py`, config in
  `configs/system.example.toml` only (never `configs/system.toml`), tools
  `tool.esmc.embed`/`tool.esmc.logits`/`tool.esmc.variant_score`, controller
  methods `run_esm_profile(...)`/`run_esm_sae_features(...)`, and a token-safe
  doctor check. Cache by `(sequence_hash, model_id, parameters)`.

```toml
[biohub]
enabled = false
base_url = "https://biohub.ai"
api_token_env = "BIOHUB_API_TOKEN"
default_esmc_model = "esmc-600m-2024-12"
default_hf_model = "evolutionaryscale/esmc-6b"   # was "biohub/ESMC-6B"
cache_dir = "data/cache/biohub"
```

- **Cache hygiene:** use an ignored cache location such as `data/cache/biohub`
  unless `.godsgate/` is explicitly added to `.gitignore`; model artifacts,
  embeddings, and remote API responses must never appear as source-control changes.

- **Pipeline placement:** `fetch_ncbi_data -> run_blast -> annotate_domains ->
  run_esm_profile -> summarize_function`.
- **Acceptance:** with a token, `run_esm_profile` returns an embedding path,
  nearest-neighbor families, residue features, novelty score, confidence, and
  limitations as a `foundation_model_evidence` record; a controlled-pathogen
  keyword is refused; without a token it fails closed; mocked in
  `tests/test_biohub_esm.py`.

### C2. Fast structure prediction — ESMFold / ESMFold2 (NEW, optional)

- **Goal:** fast single-sequence structure prediction as an optional executor,
  capturing pLDDT, low-confidence regions, repeated domains, pockets/grooves, and
  fold-similarity evidence.
- **Evidence:** no structure-prediction executor exists.
- **External docs (verified 2026-06-21):** ESMFold2 ships through the same
  EvolutionaryScale ESM channels (Biohub/HF, MIT). Optional alternatives by input
  type: OpenFold, ColabFold, Boltz-2, Chai-1, Protenix (Track D).
- **Affected files:** `tool.esmfold2.predict_structure` (and a
  `tool.esmfold.predict_structure` alias if useful), controller
  `run_esmfold2_prediction(...)`.
- **Acceptance:** prediction returns a structure file + pLDDT tagged `computational
  prediction`; GPU/credentials absent ⇒ fails closed; mocked.

### C3. Structure comparison & hypothesis ranking — `tool.structure.compare`, `tool.hypothesis.rank` (NEW)

- **Goal:** combine BLAST, UniProt, InterPro/Pfam, RCSB, AlphaFold DB, Foldseek,
  ESMC, ESM Atlas, and citations into ranked hypotheses with confidence and
  caveats. Never state "this protein is X" from one model alone.
- **Evidence:** ranking/novelty scaffolding exists
  (`bioagent/research/novelty.py`, `bioagent/research/source_ranker.py`) but no
  cross-evidence structural comparison or multi-tool ranker.
- **Capture:** pLDDT, PAE, pTM, ipTM, pocket residues, conserved motifs, interface
  confidence, model agreement/disagreement. For complexes treat ipTM bands
  carefully: strong → confident interaction, weak → likely failure, gray zone →
  uncertain.
- **Validation benchmark (15 targets):** 5 well-known (GFP, hemoglobin, insulin
  receptor domain, lysozyme, carbonic anhydrase), 5 known-structure/weak-annotation,
  5 unknown/hypothetical bacterial. Success metric: Godsgate correctly identifies
  when model evidence improves, fails to improve, or conflicts with baseline.
- **Acceptance:** for a benchmark target the ranker emits a best-supported
  hypothesis with an explicit confidence band and a model-agreement summary; a
  single-model claim never produces a definitive identity statement (test-asserted).

---

## Track D — Phase 4: Optional Structure & Complex Predictors (gated, GPU)

Optional compute executors, not default read-only connectors. Start with AlphaFold
DB *retrieval* (B1), not AF3 *generation*. License/maturity gates matter.

### D1. Boltz-2 (recommended first complex predictor — permissive license)

- **External docs (verified 2026-06-21):** **MIT** code and weights (academic +
  commercial OK). Predicts complex structures and binding affinity
  (`affinity_pred_value` for relative strength, `affinity_probability_binary` for
  binder detection — different datasets/contexts). Install `pip install
  boltz[cuda]`; run `boltz predict <input.yaml> --use_msa_server`; GPU recommended.
  Treat affinity as screening evidence, not lead-optimization truth. Repo:
  `https://github.com/jwohlwend/boltz`.

### D2. Chai-1 (AF3-like cross-check — permissive license)

- **External docs (verified 2026-06-21):** **Apache-2.0** code and weights.
  Multi-modal: proteins, small molecules, DNA/RNA, glycosylations, restraints,
  templates/covalent bonds. Install `pip install chai_lab`; run `chai-lab fold
  input.fasta out/` (optionally `--use-msa-server`). Needs Linux + Python 3.10+ +
  CUDA/bfloat16 GPU (A100/H100/L40S; A10/RTX-4090 for small complexes). Hosted
  server `lab.chaidiscovery.com`. Repo: `https://github.com/chaidiscovery/chai-lab`.

### D3. AlphaFold 3 (terms-gated, last)

- **External docs (verified 2026-06-21):** source code **Apache-2.0**; model
  parameters governed by a separate **Model Parameters Terms of Use** obtained only
  via a request form (`https://forms.gle/svvpY4u2jsHEwWYS6`, approval at DeepMind's
  discretion, weights only from Google), **non-commercial** intent, outputs
  restricted to theoretical modeling (explicitly **not clinical**). Runtime: GPU +
  Docker + mirrored DBs (BFD, PDB, MGnify, UniProt, UniRef90, NT, RFam, RNACentral).
  Publications must cite Abramson et al., 2024. Do not automate/scrape the AlphaFold
  Server web UI. Repos: `https://github.com/google-deepmind/alphafold3`
  (+ `WEIGHTS_TERMS_OF_USE.md`, `OUTPUT_TERMS_OF_USE.md`).
- **Affected files (only when terms+runtime configured):**
  `bioagent/integrations/alphafold3.py`; tools `tool.alphafold3.predict_complex`,
  `tool.alphafold3.summarize_output`; controller `run_alphafold3_prediction(...)`.
- **Output layout:** `analysis/structures/alphafold3/<target>/` with `input.json`,
  `model.cif`, `confidence.json`, `ranking_scores.json`, `provenance.json`,
  `structure_summary.json`, `limitations.json`.

### D4. Protenix / ColabFold / OpenFold (track, verify before routing)

- **Protenix** — AF3-style open predictor; `UNVERIFIED — confirm Apache-2.0 and
  maturity at https://github.com/bytedance/Protenix`.
- **ColabFold + MMseqs2** — practical AF2-style local folding + MSA workhorse,
  AF3-compatible MSA JSON export; `UNVERIFIED — confirm MIT at
  https://github.com/sokrypton/ColabFold`.
- **OpenFold** — trainable PyTorch AF2 reproduction / local fallback; `UNVERIFIED —
  confirm Apache-2.0 at https://github.com/aqlaboratory/openfold`.

- **Acceptance (Track D):** each predictor is opt-in, records license/terms and
  evidence class per run, captures pLDDT/PAE/pTM/ipTM, fails closed without
  GPU/weights, and never emits a definitive identity or therapeutic claim from a
  single model.

---

## Track E — Phase 5: Design & Ligand Tools (explicit design-mode + safety gates)

These move Godsgate from interpretation into intervention/design. Keep behind an
explicit design mode with safety review, provenance capture, and "not
experimentally validated" language.

### E1. RFdiffusion + ProteinMPNN (protein/binder design)

- **External docs (verified 2026-06-21):**
  - RFdiffusion — de novo generation, motif scaffolding, binder design, symmetric
    oligomers. **BSD** (free for non-profit and for-profit). GPU/CUDA 11.1; run via
    `scripts/run_inference.py`; Docker available. The repo provides no explicit
    dual-use safety guidance — Godsgate must add its own gate. Repo:
    `https://github.com/RosettaCommons/RFdiffusion`.
  - ProteinMPNN — sequence design/scoring for fixed/generated backbones. **MIT**.
    Run `protein_mpnn_run.py` on a PDB backbone → designed sequences with
    per-residue scores; GPU expected. Repo:
    `https://github.com/dauparas/ProteinMPNN`.

### E2. Docking & ligand screening

- **External docs (verified 2026-06-21):**
  - DiffDock — protein-ligand blind docking **poses only**; **MIT**. It does **not**
    predict binding affinity — only poses + a confidence score (>0 high, −1.5..0
    moderate, <−1.5 low; shift down for large ligands/complexes). GPU recommended,
    CPU possible. Repo: `https://github.com/gcorso/DiffDock`.
  - AutoDock Vina — fast open-source docking + virtual screening baseline;
    **Apache-2.0**; CPU; Python bindings; v1.2.7. Repo:
    `https://github.com/ccsb-scripps/AutoDock-Vina`.
  - GNINA — docking with CNN scoring; `UNVERIFIED — confirm component licenses at
    https://github.com/gnina/gnina`.
- **Gate:** require ligand/protein input validation, scoring caveats, no therapeutic
  claims without external validation.

### E3. AlphaMissense (human missense interpretation — lookup only)

- **External docs (verified 2026-06-21):** trained **weights are NOT released**; use
  **precomputed predictions** only (Google Cloud Storage `dm_alphamissense`, or the
  Ensembl VEP AlphaMissense plugin). Code Apache-2.0; predictions CC-BY-4.0.
  Human-only. Authors: **not validated for and not approved for any clinical use**,
  not an ACMG/AMP classification. Repo:
  `https://github.com/google-deepmind/alphamissense`.
- **Acceptance:** Godsgate looks up precomputed scores, labels them computational
  predictions (not clinical classifications), refuses ACMG/AMP framing, and rejects
  non-human input.

---

## Track F — Phase 6: Exploratory Executors (feasibility pass before each)

Keep these as researched, license-gated exploratory tracks. Each needs a focused
feasibility pass; none must be presented as already-supported.

### F1. GigaTIME pathology branch (verified real)

- **External docs (verified 2026-06-21):** GigaTIME is a real multimodal model from
  **Microsoft Research + Providence + University of Washington** that translates
  routine H&E slides into virtual multiplex immunofluorescence across 21 protein
  channels (trained on ~40M cells; applied to 14,256 patients / 24 cancer types).
  Weights on Hugging Face at `prov-gigatime/GigaTIME`; also Microsoft Foundry Labs;
  code on GitHub; runs on Linux/WSL. Nature paper:
  `https://www.nature.com/articles/s41392-026-02643-2`. Model-card data/use terms
  `UNVERIFIED — confirm at https://huggingface.co/prov-gigatime/GigaTIME`.
- **Potential module/tools:** `bioagent/integrations/gigatime.py`;
  `run_gigatime_virtual_mif`, `summarize_tme_profile`; output under
  `analysis/pathology/gigatime/` (`virtual_mif_channels.zarr`,
  `cell_or_patch_scores.csv`, `tme_summary.json`, `model_provenance.json`,
  `limitations.json`); `GigaTIMESettings` dataclass. Research-only, non-clinical.

```toml
[gigatime]
enabled = false
env_name = "gigatime"
model_source = "prov-gigatime/GigaTIME"
hf_token_env = "HF_TOKEN"
output_root = "analysis/pathology/gigatime"
```

### F2. NVIDIA Parabricks variant-calling branch

- **External docs (verified 2026-06-21):** GPU-accelerated secondary analysis
  (germline `haplotypecaller`/`deepvariant`, somatic `mutectcaller`, `fq2bam`,
  `minimap2`, RNA `rna_fq2bam`/`starfusion`, long-read `ont_germline`/
  `pacbio_germline`). Requires an NVIDIA GPU + Docker/NGC. License cost/EULA
  `UNVERIFIED — confirm at https://docs.nvidia.com/clara/parabricks` (distributed
  free for use; confirm current EULA before routing).
- **Potential module/tools:** `bioagent/integrations/parabricks.py`;
  `run_parabricks_germline`, `run_parabricks_deepvariant`,
  `summarize_variant_calling_outputs`. Inputs `--fastq-r1/-r2`, `--bam`,
  `--reference-fasta`, `--known-sites-vcf`; outputs under
  `analysis/variant_calling/` (`variants.vcf.gz`, `qc_summary.json`,
  `coverage_summary.json`, `methods_provenance.json`, `limitations.json`). Claims
  remain computational unless independently validated.

### F3. NVIDIA BioNeMo / NIM model service layer

- **External docs (verified 2026-06-21):** BioNeMo is "a collection of programming
  tools, libraries, and models for computational drug discovery" including ESM-2,
  Evo2, Geneformer, and Amplify, available as a **free community resource** or under
  enterprise license; NIMs served via `build.nvidia.com` (hosted) or local NIM
  containers (NGC, NVIDIA API key). Per-model license/allowed-use `UNVERIFIED —
  confirm at https://docs.nvidia.com/bionemo-framework/latest`.
- **Potential module:** `bioagent/integrations/bionemo.py`, disabled unless
  credentials+runtime are configured. Avoid binder-design / virtual-screening until
  Godsgate has safety, provenance, and validation gates for design claims.

```toml
[bionemo]
enabled = false
mode = "api"            # api | local_nim
base_url = ""
api_key_env = "NVIDIA_API_KEY"
default_model = ""
```

### F4. BioClaw-style skill adapter

- **Goal:** safely consume external bioinformatics skill modules without bypassing
  Godsgate provenance, sandboxing, and validation.
- **Potential module:** `bioagent/integrations/skills.py`; tools
  `list_external_skills`, `inspect_external_skill`, `run_external_skill`.
- **Guardrails:** skills must be allowlisted; commands run sandboxed/containerized;
  network access explicit; file writes stay inside the run directory; outputs become
  Godsgate artifacts; untrusted skills trigger human-review gates.

---

## Track G — Onboarding & Cross-Cutting Guardrails

### G1. Fresh-clone onboarding wizard (`onboard` / `doctor --onboarding`)

- **Evidence:** partial onboarding exists: `init` creates a starter config
  (`bioagent/cli.py:110`, `bioagent/onboarding.py:11`), `doctor` validates config
  and local toolchain (`bioagent/cli.py:114`, `bioagent/onboarding.py:75`),
  `quickstart` prints suggested commands (`bioagent/cli.py:122`,
  `bioagent/onboarding.py:56`), and `serve-hermes` starts the Godsgate Hermes bridge
  (`bioagent/cli.py:105`). This is not yet a complete fresh-clone setup wizard that
  asks for required information, writes safe local config, verifies Hermes, and
  proves a first run.
- **Goal:** add an interactive and scriptable setup flow for users who just cloned
  from GitHub. It should ask for or confirm: config path, Conda/env setup, output
  and cache directories, Hermes host/port or whether to start the local bridge,
  Galaxy base URL and API-key source, optional NCBI email/API key, BLAST mode
  (`remote_mode = "always"` when no local nt/nr mirrors are present), optional
  executor tokens disabled by default, and whether to run live checks. It must keep
  secrets out of tracked files unless the user explicitly chooses a local ignored
  config path, and it must never print tokens.
- **Hermes connection behavior:** if Hermes is offline, onboarding should show and
  optionally run the exact bridge command
  `python3 -m bioagent.cli serve-hermes --config configs/system.toml`, then poll the
  configured `[hermes].base_url` until ready or report a clear blocker. Paper-producing
  workflows should not be marked ready until Hermes readiness passes.
- **Starter validation:** after setup, run the same checks as `doctor`, show the A9
  capability matrix, then offer tiny starter flows (literature-only brief, sequence
  annotation demo, small protein evidence workflow, RNA-seq/count-matrix dry run,
  imaging dry run) that prove the system works without GPU or commercial APIs.
  Generate a first-run report stating what is ready, what is missing, and what
  scientific claims Godsgate can responsibly make on this machine.
- **Acceptance:** a clean clone can run one command and end with either
  `ready_for_first_run=true` plus exact next commands, or a prioritized blocker list
  naming missing Hermes/Galaxy/BLAST/NCBI/env requirements. No success state unless
  required checks pass; no starter flow implies unsupported computation; covered by
  `tests/test_onboarding.py` plus CLI parser tests for interactive and `--non-interactive`
  modes.

### G2. Standing guardrails (apply to every track)

- Default install stays lightweight; heavy ML stacks remain optional/containerized/
  API-backed/external-job backed.
- Every executor fails closed when credentials, model access, databases, GPU,
  Docker, or required inputs are missing.
- Every model run records source, model id, version/ref, terms, inputs, parameters,
  output paths, confidence, and limitations (the Shared Evidence Contract).
- Every manuscript section using model evidence states the evidence class
  (computational, theoretical, literature-backed, experimentally validated, or
  unvalidated).
- Keep API keys out of committed files; never print tokens in logs, doctor checks,
  or review artifacts.

---

## Build Order (sequenced by ROI and dependency)

1. **Track A** — operational honesty, evidence quality, and Galaxy capability.
   A1 (facet expansion) first; A2–A5 in parallel-friendly order; A6 + A7/A8
   (file-role detector + Bakta/Prokka/BUSCO templates = the highest-impact
   short-term pair) next; A9–A12 round out honest capability reporting.
2. **Shared Evidence Contract** — prerequisite for all model-backed work and for
   any predicted/model-derived evidence that flows into claims. Simple curated
   metadata hardening in Track B does not have to wait on this.
3. **Track B** (B1 AlphaFold DB, B2 RCSB extend, B3 InterPro, B4 Foldseek, B5 ESM
   Atlas) — cheap read-only signal.
4. **Track C** (C1 ESMC, C2 ESMFold2, C3 compare/rank).
5. **Track D** (D1 Boltz-2 → D2 Chai-1 → D3 AF3 → D4 track-only) — permissive
   licenses first.
6. **Track E** (E3 AlphaMissense lookup is lowest-risk; E1/E2 design/docking gated).
7. **Track F** (feasibility pass each: F1 GigaTIME, F2 Parabricks, F3 BioNeMo, F4
   skills).
8. **Track G** runs alongside everything.

---

## Implementation Locations

- Read-only database connectors: `bioagent/databases/structure/`,
  `bioagent/databases/domains/`, `bioagent/databases/uniprot/`.
- Model/API integrations: `bioagent/integrations/`.
- Galaxy capability/registry: `bioagent/galaxy_sources/`, `bioagent/galaxy_tools/`,
  `bioagent/galaxy_capabilities/`, `bioagent/galaxy_workflows/`.
- Tool registration: `bioagent/tools/registry.py` (export every new tool in the
  manifest).
- Controller methods: `bioagent/controller.py` / `AutonomousBioPipeline`.
- Config: `bioagent/config.py` and `configs/system.example.toml` only — never
  `configs/system.toml`.
- Execution routing: `bioagent/research/execution.py` (update branch
  classification only once a real executor exists; topology/coiled-coil/phylogeny/
  synteny/custom-HMM stay BLOCKED until then).
- Hermes workflow: `configs/hermes_research_paper_workflow.yaml` (add optional
  callables only after the tool is implemented and tested).
- Tests: `tests/test_*` (mock every network/model boundary).

Do not store API keys in committed files. Do not print tokens in logs, doctor
checks, or review artifacts.

---

## Tool Documentation Reference (source snapshot required before implementation)

Last checked 2026-06-21 unless marked `UNVERIFIED`. Copy the checked fields into
`docs/external-tool-sources.md` or `configs/external_tool_sources.toml` before a
track becomes an implementation spec.

| Tool | Provides | Access | License (code / weights) | GPU | Source |
|------|----------|--------|---------------------------|-----|--------|
| AlphaFold DB | Predicted structures + pLDDT/PAE by UniProt acc | Public REST `/api/prediction/{acc}`, no auth | Data CC-BY-4.0 | No | `https://alphafold.ebi.ac.uk/api-docs` |
| RCSB PDB Data API | Experimental structure metadata, ligands, citations | REST `data.rcsb.org/rest/v1/core/...` + GraphQL, no auth/rate limit | Public | No | `https://data.rcsb.org` |
| InterPro API | Families/domains/GO via Pfam/PANTHER/CDD/Gene3D/SMART | REST `ebi.ac.uk/interpro/api/{entry,protein,...}`, JSON/TSV | Public | No | `https://www.ebi.ac.uk/interpro/api` |
| Foldseek | Fast structure search vs PDB/AFDB/ESMAtlas30 | Local CLI (conda/static) + web search.foldseek.com | **GPL-3.0** | Optional | `https://github.com/steineggerlab/foldseek` |
| ESM Atlas | Metagenomic predicted structures + fold/search | Web/API esmatlas.com (Meta AI) | Terms UNVERIFIED | Hosted | `https://esmatlas.com` |
| ESMC / ESM3 | Embeddings/logits (ESMC); multimodal gen+structure (ESM3) | Biohub platform biohub.ai (token) / HF / local | **MIT** code+weights; AUP pathogen/toxin guardrails | Yes (local) | `https://github.com/evolutionaryscale/esm` |
| ESMFold2 | Fast single-sequence structure | Biohub / HF | MIT | Yes | `https://github.com/evolutionaryscale/esm` |
| Boltz-2 | Complex structure + binding affinity | Local `pip install boltz` | **MIT** code+weights (commercial OK) | Yes | `https://github.com/jwohlwend/boltz` |
| Chai-1 | Multimodal complex (protein/SM/NA/glyco/restraints) | Local `pip install chai_lab` + web | **Apache-2.0** code+weights | Yes (A100/H100/L40S) | `https://github.com/chaidiscovery/chai-lab` |
| AlphaFold 3 | Biomolecular complex structure | Local; weights via DeepMind request form | Code Apache-2.0; weights separate ToU (non-commercial, non-clinical output) | Yes (+ mirrored DBs, Docker) | `https://github.com/google-deepmind/alphafold3` |
| Protenix | AF3-style complex | Local | Apache-2.0 UNVERIFIED | Yes | `https://github.com/bytedance/Protenix` |
| ColabFold | AF2-style folding + MMseqs2 MSA | Local/Colab | MIT UNVERIFIED | Yes | `https://github.com/sokrypton/ColabFold` |
| OpenFold | Trainable AF2 reproduction | Local | Apache-2.0 UNVERIFIED | Yes | `https://github.com/aqlaboratory/openfold` |
| RFdiffusion | De novo / motif / binder design | Local | **BSD** (non-profit + for-profit) | Yes (CUDA 11.1) | `https://github.com/RosettaCommons/RFdiffusion` |
| ProteinMPNN | Sequence design for backbones | Local `protein_mpnn_run.py` | **MIT** | Yes | `https://github.com/dauparas/ProteinMPNN` |
| DiffDock | Protein-ligand docking **poses only** (no affinity) | Local CLI/Docker + HF Space | **MIT** | Recommended (CPU ok) | `https://github.com/gcorso/DiffDock` |
| AutoDock Vina | Docking + virtual screening | Local + Python bindings | **Apache-2.0** | CPU | `https://github.com/ccsb-scripps/AutoDock-Vina` |
| GNINA | Docking + CNN scoring | Local | Components UNVERIFIED | Optional | `https://github.com/gnina/gnina` |
| AlphaMissense | Human missense pathogenicity | Precomputed predictions only (GCS / Ensembl VEP); **weights not released** | Code Apache-2.0; predictions CC-BY-4.0; non-clinical, human-only | No (lookup) | `https://github.com/google-deepmind/alphamissense` |
| GigaTIME | H&E → virtual mIF (21 channels), TME | HF `prov-gigatime/GigaTIME` + MS Foundry Labs | Model-card terms UNVERIFIED; research-only/non-clinical | Yes | `https://huggingface.co/prov-gigatime/GigaTIME` |
| Parabricks | GPU germline/somatic/DeepVariant variant calling | Docker/NGC, NVIDIA GPU | EULA UNVERIFIED (distributed free) | Yes (NVIDIA GPU) | `https://docs.nvidia.com/clara/parabricks` |
| BioNeMo / NIM | ESM-2, Evo2, Geneformer, Amplify, etc. | Hosted build.nvidia.com + local NIM (NGC, API key) | Free community + enterprise | Yes/Hosted | `https://docs.nvidia.com/bionemo-framework` |
| Bakta (Galaxy) | Bacterial/MAG/plasmid annotation FASTA→GFF3/GBK/protein | Galaxy Toolshed tool; needs 1.3–30 GB DB | **GPL-3.0** | No (CPU) | `https://github.com/oschwengers/bakta` |
| Prokka (Galaxy) | Prokaryotic/viral annotation wrapper | Galaxy wrapper; exact tool id must be verified on the target server before promotion | Wrapper/license server-specific, verify before use | No (CPU) | `https://training.galaxyproject.org/training-material/topics/genome-annotation/tutorials/annotation-with-prokka/tutorial.html` |
| BUSCO (Galaxy) | Assembly/gene-set completeness QC | Galaxy tool | UNVERIFIED | No (CPU) | `https://busco.ezlab.org` |
| IWC | Curated peer-reviewed versioned Galaxy workflows | iwc.galaxyproject.org / Dockstore / WorkflowHub | Per-workflow OSS licenses | n/a | `https://iwc.galaxyproject.org` |

---

## Immediate Commands To Try (exploratory, not proof of support)

```bash
# Research-only modular-tool comparison
python3 -m bioagent.cli research-paper \
  "Compare AlphaFold 3, EvolutionaryScale ESM, GigaTIME, NVIDIA BioNeMo, and Parabricks as modular AI biology tools for a local research-paper agent" \
  --research-mode always --pipeline-mode never

# Current sequence workflow
python3 -m bioagent.cli run "TP53 [Homo sapiens]" --config configs/system.toml

# Current RNA-seq / imaging routing
python3 -m bioagent.cli research-paper "tomato root RNA-seq drought stress analysis" \
  --pipeline-mode always --count-matrix path/to/counts.tsv --sample-sheet path/to/samples.tsv

# Environment + Galaxy snapshot
python3 -m bioagent.cli doctor --config configs/system.toml \
  --workflow configs/hermes_research_paper_workflow.yaml

# Regenerate the run audit (until promoted to `bioagent.cli audit`, Track A5)
python3 scripts/audit_godsgate_runs.py --root outputs --root debug_loops
```
