# External Tool & Data Source Snapshot

**Purpose.** A durable, point-in-time record of the external tools, APIs, and data
sources godsgate integrates with or may integrate with. Per `TODO.md`, online tool
facts must be snapshotted **before** implementation so specs and integrations are
built against checked reality, not memory. Treat every entry here as **perishable**:
re-verify a source's row before writing or executing a spec that depends on it.

**Scope.** Three layers: (1) literature & citation APIs (godsgate's evidence layer),
(2) Galaxy execution sources, (3) bioinformatics tool runners that are current or
candidate local integrations. This file is reference/provenance only — it contains no
configuration consumed by code. A machine-readable `configs/external_tool_sources.toml`
may be introduced later **if and when** code needs to consume these facts (e.g. to
surface license/caveat/staleness in capability reporting); it does not exist yet
(YAGNI).

**Verification legend.**
- ✅ **verified** — confirmed this session against the cited URL (date noted).
- ⚠️ **discrepancy / partial** — sources disagree or only loosely confirmed; recheck.
- ❔ **unverified** — recorded from general knowledge or a single secondary source;
  **must** be re-checked before implementing against it.

**Snapshot dates.** Literature/Galaxy rows checked **2026-06-29**; tool-runner rows
checked **2026-06-28**. Re-verification cadence: before each dependent spec, and at
minimum quarterly.

---

## 1. Literature & Citation APIs (evidence layer — drives A1, A3)

### Crossref REST API
- **URL:** `https://api.crossref.org/works/{DOI}` · docs: https://www.crossref.org/documentation/retrieve-metadata/rest-api/
- **Use in godsgate:** citation metadata retrieval; **A3 automated citation verification**.
- **Auth:** none required. ✅ (2026-06-29)
- **Polite pool:** add a `mailto=` parameter (or contact info in `User-Agent`) for the
  reserved "polite" machine pool and higher, more stable limits. ✅ (2026-06-29)
- **Rate limits:** **revised 1 December 2025.** Current limits are returned per-response
  in the `x-rate-limit-limit` and `x-rate-limit-interval` headers and depend on the pool;
  do not hardcode a fixed number — read the headers. ✅ (2026-06-29)
  Source: https://www.crossref.org/blog/announcing-changes-to-rest-api-rate-limits/
- **License:** metadata is openly available and "may be cached and incorporated into the
  user's content and systems." Metadata Plus (paid) gives higher limits + an API token. ✅
  Source: https://www.crossref.org/documentation/retrieve-metadata/rest-api/rest-api-metadata-license-information/
- **Caveats:** be a polite-pool citizen (set `mailto`); honor the response headers;
  Metadata Plus token is optional, not required for `/works/{DOI}`.

### OpenAlex API
- **URL:** `https://api.openalex.org/` · docs: https://developers.openalex.org/
- **Use in godsgate:** literature discovery connector; **A1 query expansion**.
- **⚠️ MAJOR CHANGE (perishable):** **API keys are required as of Feb 13 2026.** After
  that date there is **no more polite pool and no more `mailto` parameter** — key-only.
  Without a key you get ~100 free testing credits, then `409` errors. ⚠️ (2026-06-29)
  Sources: https://developers.openalex.org/guides/authentication ·
  https://groups.google.com/g/openalex-users/c/rI1GIAySpVQ
- **Historical free tier:** 100,000 requests/user/day (pre-key era). ✅
- **License:** OpenAlex data is CC0. ❔ (not re-checked this session)
- **Caveats / action for A1:** godsgate's OpenAlex connector almost certainly needs an
  **API-key setting + env override** now; treat "no key" as a degraded/blocked source,
  consistent with the honesty gate. **This is a blocker to verify before A1.**

### Europe PMC RESTful Web Service
- **URL:** `https://www.ebi.ac.uk/europepmc/webservices/rest/` · docs: https://europepmc.org/RestfulWebService
- **Use in godsgate:** literature search/retrieval connector; **A1**.
- **Auth:** none required. ✅ (2026-06-29)
- **Rate limit:** ~10 requests/second (≈500/minute), applied **per IP**. ✅ (2026-06-29)
- **License:** abstracts/metadata via the open service; full-text subset under varying
  licenses (open-access subset only). ❔
- **Caveats:** per-IP limit means godsgate's single-user model is fine; back off on `429`.

### NCBI E-utilities / Entrez (PubMed, nucleotide/protein, gene)
- **URL:** `https://eutils.ncbi.nlm.nih.gov/entrez/eutils/` · docs: https://www.ncbi.nlm.nih.gov/books/NBK25497/
- **Use in godsgate:** PubMed literature + sequence/gene retrieval (existing
  `bioagent/integrations/ncbi.py`).
- **Rate limit:** **3 requests/second without an API key; 10/second with a key.** Higher
  by request. ✅ (2026-06-29) Source: https://support.nlm.nih.gov/kbArticle/?pn=KA-05317
- **Auth:** optional API key (NCBI account) — already modeled in godsgate via
  `GODSGATE_NCBI_API_KEY`. ✅
- **Caveats:** without a key, throttle to ≤3 rps or expect `429`.

### bioRxiv / medRxiv API
- **URL:** `https://api.biorxiv.org/` · docs: https://api.biorxiv.org/
- **Use in godsgate:** preprint discovery connectors.
- **Auth:** none. ❔ (not re-checked this session)
- **Caveats:** date-range/cursor based; no DOI-direct lookup like Crossref. **Re-verify
  endpoint shape before relying on it in A1.**

---

## 2. Galaxy Execution Sources (drives A6/A9)

### usegalaxy.org (public Galaxy server)
- **URL:** `https://usegalaxy.org` · API via BioBlend.
- **Use in godsgate:** the Galaxy server target (`galaxy_servers.base`).
- **Auth:** API key required for execution; godsgate already distinguishes
  `service_reachable` / `authenticated` / `work_executed`. ✅ (existing behavior)
- **Caveats:** shared public compute → queueing; upload-size limits; frequent `401/403`
  without a valid key; **"reachable" ≠ "runnable."** These limits are the stated
  motivation for non-Galaxy local runners.

### IWC — Intergalactic Workflow Commission (workflow catalog)
- **URLs:** catalog https://iwc.galaxyproject.org/ · repo https://github.com/galaxyproject/iwc · WorkflowHub project https://workflowhub.eu/projects/33
- **Use in godsgate:** source of trusted, tested Galaxy workflows for **A6/A9**.
- **⚠️ Workflow count discrepancy (record honestly):** iwc.galaxyproject.org cited at
  **121 workflows** (2026-06-24, per project owner); WorkflowHub project page shows
  **109**; repo last updated **2026-06-26**. Numbers differ by surface and date — **count
  live before quoting in a spec.** ⚠️ (2026-06-29)
- **Quality model:** workflows are reviewed + tested before publication and on every new
  Galaxy release; versioned via GitHub releases. ✅
- **License:** not confirmed this session (check the repo `LICENSE`; Galaxy ecosystem is
  typically MIT). ❔
- **Caveats (the A6/A9 discipline):** **"exists in IWC ≠ runnable on a given server."**
  The capability matrix must separate `trusted_source` / `registry_entry` /
  `planner_template` / `live_visible` / `smoke_tested` / `runnable`. IWC presence only
  establishes `trusted_source`.

---

## 3. Bioinformatics Tool Runners (current + candidate local integrations)

Researched 2026-06-28 as candidates for local, non-Galaxy-overlapping integration.
**All of section 3 is deferred work** (see `specs/phylogenetics-custom-hmm-pack.md` for
the first deferred pack); these rows exist so the facts are durable when that work
resumes.

### 3a. Runnable now (maintained, bioconda / stable API, low Galaxy overlap)

| Tool | Function | Interface | License | Maintenance | Verify |
|---|---|---|---|---|---|
| **IQ-TREE 3** | ML phylogenetic tree inference | local CLI (`iqtree3`/`iqtree2`/`iqtree`), bioconda | GPL-2 | v3.1.3; active (legacy 2.4.0 Feb 2025) | ✅ 06-28 |
| **GeneRax** (incl. SpeciesRax) | gene-tree/species-tree reconciliation (D/T/L) | local CLI, bioconda | GPL | active (BenoitMorel/GeneRax) | ✅ 06-28 |
| **HMMER `hmmbuild`/`hmmsearch`** | build/search custom profile HMMs | local CLI (already a dep via `hmmscan`) | BSD-3 | active | ❔ license not re-checked |
| **FastSpar** | SparCC correlation networks (compositional 16S) | local CLI, bioconda | GPL-3 | active (scwatts/fastspar); **use instead of dead Py2 SparCC** | ✅ 06-28 |
| **Foldseek** | fast structure search vs AFDB/PDB | local CLI **or** web API (≤1000 hits), bioconda | GPL-3 | active (steineggerlab) | ✅ 06-28; consumed by specs/structure-homology-foldseek-alphafold.md (re-verify remote API + AFDB JSON shape before executing) |
| **AlphaFold DB API** | lookup of precomputed structures | stable REST (EBI), no GPU | data CC-BY-4.0 | active | ❔ terms not re-checked; consumed by specs/structure-homology-foldseek-alphafold.md (re-verify remote API + AFDB JSON shape before executing) |
| **inStrain** | metagenomic strain microdiversity / detection | local CLI, bioconda | MIT | active (Banfield lab) | ❔ license not re-checked |
| **StrainPhlAn 4** | reference-marker strain tracking (bioBakery) | local CLI, bioconda | MIT | active | ❔ license not re-checked |

URLs: IQ-TREE https://github.com/iqtree/iqtree3 · GeneRax https://github.com/BenoitMorel/GeneRax ·
FastSpar https://github.com/scwatts/fastspar · Foldseek https://github.com/steineggerlab/foldseek ·
inStrain (Banfield lab) · StrainPhlAn (bioBakery/MetaPhlAn).

### 3b. License-gated, fragile, or BLOCKED-risk (do NOT wire the original blindly)

| Tool | Issue | Verdict | Verify |
|---|---|---|---|
| **DeepTMHMM** (transmembrane topology) | BioLib; **academic-license-gated** (email for license / commercial fee); local run via `pybiolib` | runnable-with-license — surface the gate | ✅ 06-28 |
| **SignalP 6.0 / DeepLoc 2.1** (sorting/localization) | DTU **academic license**, downloadable | runnable-with-license | ✅ 06-28 |
| **DeepCoil2** (coiled-coil) | pip; narrow `python>=3.7,<3.9` pin | runnable, install friction | ✅ 06-28 |
| **dbOTU3** (OTU calling) | pure-Python, runs on Py3 but **semi-dormant** (~last work 2022); partial QIIME2 overlap | low priority | ✅ 06-28 |
| **ESMFold / ESM Atlas API** (structure prediction) | public API SSL-broken/flaky; local needs GPU | **BLOCKED-risk** — prefer AFDB lookup + Foldseek | ✅ 06-28 |
| **original SparCC** | Python 2, repo gone | **dead** → use FastSpar | ✅ 06-28 |
| **Latent Strain Analysis, original AnGST** | Python 2 abandonware | **dead** → use inStrain / GeneRax | ✅ 06-28 |
| **ColabFold / AlphaFold local** | GPU required | BLOCKED on no-GPU hosts | ❔ |

---

## 4. Public model lookup contracts (re-verified 2026-07-13)

## Hosted model execution contracts (re-verified 2026-07-21)

### Biohub ESM

- **Provider/client:** `https://biohub.ai` through its versioned HTTPS JSON API;
  the Godsgate client installs no ESM or tensor runtime.
- **ESMC operation:** model ID `esmc-600m-2024-12`; Godsgate requests residue
  embeddings, removes BOS/EOS rows when present, verifies one row per input
  residue, and records the exact model ID and artifact hash.
- **ESMFold2 operation:** model ID `esmfold2-fast-2026-05`; Godsgate submits a
  sequence to the hosted `fold` endpoint, requires PDB/mmCIF coordinates,
  validates confidence bounds, and records the exact model ID.
- **Auth/readiness:** `GODSGATE_BIOHUB_API_TOKEN`. Biohub does not expose a
  documented zero-workload health contract through this SDK, so configuration
  alone is never reported as ready; readiness requires the opt-in workload smoke.
- **Execution:** the SDK is only a hosted API client. No ESM weights are loaded by
  Godsgate and local ESMFold/ColabFold routing is rejected by the remote-only policy.

### BioLib protein features

- **Published BioLib apps:** `DTU/DeepTMHMM` and `DTU/SignalP-6` are visible in
  BioLib's official catalog and execute as BioLib remote jobs via `pybiolib`.
- **DeepLoc:** the current official DTU service is DeepLoc 2.1, but no matching
  `DTU/DeepLoc-2.1` BioLib application was discoverable in the BioLib catalog on
  2026-07-21. Godsgate therefore does not invent that app ID; localization remains
  externally blocked until a live app is identified or the licensed model is
  deployed behind the managed hosted gateway.
- **Auth/license:** `GODSGATE_BIOLIB_TOKEN`, plus acceptance of the applicable
  provider/application terms. The local Python worker is an isolated API client;
  prediction runs in BioLib, not on the Godsgate host.

### NVIDIA BioNeMo NIMs

- NVIDIA documents independent prediction and readiness contracts for each NIM,
  including `/biology/mit/boltz2/predict`,
  `/biology/openfold/openfold3/predict`, and `/v1/health/ready` on a deployed NIM.
- Godsgate models Boltz-2, OpenFold3, Evo 2, RFdiffusion, ProteinMPNN, and DiffDock
  as separate endpoint objects. One operation's health can never make another
  operation ready. A catalog/downloadable NIM without a deployed HTTPS URL reports
  `managed_endpoint_missing`.
- `GODSGATE_NGC_API_KEY` authenticates NVIDIA-hosted trial endpoints. NGC pull or
  deployment credentials are not accepted by the Godsgate runtime.

### AlphaFold Protein Structure Database

#### Source

- Interactive API documentation: https://alphafold.ebi.ac.uk/api-docs
- Official programmatic-access guidance: https://www.ebi.ac.uk/training/online/courses/navigating-alphafold-database/what-is-the-afdb/accessing-searching-afdb/programmatic-access-api/
- Download and licensing page: https://alphafold.ebi.ac.uk/download

#### Contract

`GET https://alphafold.ebi.ac.uk/api/prediction/{identifier}` returns a JSON list.
A successful UniProt lookup currently contains an object with `entryId`,
`uniprotAccession`, `latestVersion`, `modelCreatedDate`, `globalMetricValue`, and
coordinate links including `cifUrl`, `pdbUrl`, and `bcifUrl`. Coordinate downloads are
plain mmCIF/PDB text. Godsgate uses only `cifUrl` or `pdbUrl` and validates the returned
coordinate syntax before accepting it.

#### Version provenance

Persist `entryId`, integer `latestVersion`, `modelCreatedDate`, selected coordinate URL,
and retrieved format. A live 2026-07-13 response for `P69905` reported `latestVersion=6`
and URLs ending in `model_v6`; version values must come from each response rather than a
hard-coded database release.

#### License

The official download page states that AlphaFold DB data is available for academic and
commercial use under CC BY 4.0 and is also subject to EMBL-EBI Terms of Use.

#### Absence behavior

A valid-shaped missing accession (`Q00000`, checked 2026-07-13) returned HTTP 404 with
`{}`. A malformed identifier returned HTTP 400 with an error object. Godsgate treats
404/empty-list as absence and malformed or incomplete successful responses as provider
contract errors.

#### Drift risks

The interactive schema and model release can change independently. No fixed numeric
rate limit is published on the checked API page; use bounded requests for occasional
lookups and bulk downloads for large jobs. Coordinate URL fields, confidence range, and
version fields must remain schema-validated.

### AlphaMissense precomputed amino-acid substitutions

#### Source

- DeepMind repository and dataset description: https://github.com/google-deepmind/alphamissense
- Public bucket: https://storage.googleapis.com/storage/v1/b/dm_alphamissense/o
- Canonical file: https://storage.googleapis.com/dm_alphamissense/AlphaMissense_aa_substitutions.tsv.gz

#### Contract

The canonical compressed object is `AlphaMissense_aa_substitutions.tsv.gz`. Its current
header, after three license-comment lines, is `uniprot_id`, `protein_variant`,
`am_pathogenicity`, and `am_class`. Godsgate requires a user-downloaded, decompressed TSV
and performs local indexed lookup; it does not silently download the multi-gigabyte
dataset or pretend the public bucket is a per-variant API.

#### Version provenance

The bucket does not expose a semantic dataset version in each row. Persist the configured
dataset version plus source file size, nanosecond mtime, header SHA-256, and index schema
version. Rebuild the index whenever any identity field changes.

#### License

The repository README says AlphaMissense predictions are CC BY 4.0, while the distributed
`AlphaMissense_aa_substitutions.tsv.gz` header currently says CC BY-NC-SA 4.0. Godsgate
records this discrepancy and applies the more restrictive file-embedded notice for
redistribution/commercial guidance pending owner or legal clarification. The predictions
are explicitly non-clinical.

#### Absence behavior

Missing local files or stale/invalid indexes block the capability. A well-formed index
with no matching accession/variant raises a not-found result. Invalid scores, labels,
headers, compression, or non-contiguous accession blocks are schema failures, never
not-found.

#### Drift risks

The upstream repository was archived on 2025-05-16 and the bucket has no row-level
version field. File names, embedded license text, column order, label vocabulary, and
threshold guidance can drift; parse by header name and pin local provenance.

### ESM Metagenomic Atlas

#### Source

- Official API and release page: https://esmatlas.com/about
- Official ESM repository license statement: https://github.com/facebookresearch/esm
- Documented structure endpoint: https://api.esmatlas.com/fetchPredictedStructure/{id}

#### Contract

`GET /fetchPredictedStructure/{id}` accepts an MGnify protein identifier beginning with
`MGYP` and returns PDB text. A live 2026-07-13 request for `MGYP002537940442` returned
HTTP 200, `Content-Type: chemical/x-pdb`, and recognizable `HEADER`, `TITLE`, and `ATOM`
records. The same official page documents `/fetchConfidencePrediction/{id}`, but the
lookup adapter does not need it to accept a structure.

#### Version provenance

The official page identifies Atlas releases `v0` and `v2023_02`; the live PDB title for
the checked record reported `ESMFOLD V0`. Persist the model/version parsed from the PDB
title when present, the MGYP identifier, source URL, retrieval time, and PDB format.

#### License

The official Meta ESM repository states that ESM Atlas data is CC BY 4.0 for academic
and commercial use, subject to Meta Open Source Terms of Use and Privacy Policy.

#### Absence behavior

The published contract documents HTTP 200 success but does not define a stable missing-ID
body. Godsgate treats only HTTP 404 as clean absence. Other 4xx responses, 5xx responses,
HTML, malformed payloads, and invalid PDB text remain provider/schema failures.

#### Drift risks

The API is explicitly rate limited without a published number and is described as a
shared resource unsuitable for bulk folding. Live missing-ID behavior was inconsistent
during verification, so absence must not be inferred from arbitrary 4xx responses. The
service remains best-effort and cannot be load-bearing for required execution.

---

## AlphaMissense

- **Access date:** 2026-07-04.
- **Official code README:** https://github.com/google-deepmind/alphamissense
- **Public prediction bucket:** https://console.cloud.google.com/storage/browser/dm_alphamissense
- **Bucket README:** https://storage.googleapis.com/dm_alphamissense/README.pdf
- **Public object listing checked with:** `curl -sSfL 'https://storage.googleapis.com/storage/v1/b/dm_alphamissense/o?fields=items(name,size,updated)'`
- **Use in godsgate:** local, precomputed human missense variant lookup for `predict_variant_effect`; no GPU and no automatic multi-GB download.
- **Hosting model:** precomputed predictions are hosted as downloadable GCS files in `gs://dm_alphamissense/`. The official README says the trained model weights are not provided, and the bucket exposes files, not a per-variant REST API. Godsgate should implement the local lookup path only and treat absent local data as `BLOCKED`.
- **License discrepancy:** the repository README says predictions are CC BY 4.0, while the current canonical TSV header says CC BY-NC-SA 4.0. Use the more restrictive file notice for redistribution/commercial guidance until clarified. The code license is Apache-2.0.
- **Non-clinical caveat:** the AlphaMissense database is not validated or approved for clinical use; emitted evidence must be labeled predicted and non-clinical.
- **Canonical amino-acid substitutions file:** `AlphaMissense_aa_substitutions.tsv.gz` (1,207,278,510 bytes; updated 2023-09-19T12:02:53.083Z). Bucket README describes it as predictions for all possible single amino-acid substitutions within 20k UniProt canonical isoforms, 216M protein variants, using UniProt accessions and no genomic coordinates.
- **Verified bucket file list:** `AlphaMissense_aa_substitutions.tsv.gz`, `AlphaMissense_gene_hg19.tsv.gz`, `AlphaMissense_gene_hg38.tsv.gz`, `AlphaMissense_hg19.tsv.gz`, `AlphaMissense_hg38.tsv.gz`, `AlphaMissense_isoforms_aa_substitutions.tsv.gz`, `AlphaMissense_isoforms_hg38.tsv.gz`, `README.pdf`.
- **Download command:** `gsutil cp gs://dm_alphamissense/AlphaMissense_aa_substitutions.tsv.gz .` or direct HTTPS `curl -O https://storage.googleapis.com/dm_alphamissense/AlphaMissense_aa_substitutions.tsv.gz`; then decompress to an uncompressed TSV and set `alphamissense.predictions_path`.
- **Verified header for `AlphaMissense_aa_substitutions.tsv.gz`:** `uniprot_id protein_variant am_pathogenicity am_class`.
- **Verified label set:** `likely_benign`, `likely_pathogenic`, `ambiguous`.
- **Verified class thresholds:** `likely_benign` when `am_pathogenicity < 0.34`; `likely_pathogenic` when `am_pathogenicity > 0.564`; `ambiguous` otherwise.
- **Fail-closed implementation note:** parse by column name from the header row, never fixed position. If `uniprot_id`, `protein_variant`, `am_pathogenicity`, or `am_class` is absent, block with a schema error instead of guessing.

---

## Protein Feature Pack (DeepTMHMM / SignalP 6.0 / DeepLoc 2.1)

- **Re-verified:** 2026-07-13.
- **Sources checked:** https://biolib.com/docs/using-applications/python/ · https://biolib.com/DTU/DeepTMHMM/ · https://biolib.com/DTU/SignalP-6/ · https://services.healthtech.dtu.dk/services/DeepLoc-2.1/
- **Use in godsgate:** topology, signal-peptide, and localization predictions behind `protein_features`.
- **SDK:** the PyPI distribution is `pybiolib` (verified current release `1.4.271`); the import is `biolib`. Authentication is supplied through `BIOLIB_TOKEN`. Godsgate resolves `GODSGATE_BIOLIB_TOKEN`, then `BIOLIB_TOKEN`, then the config value, and passes only the provider-native name to an isolated worker.
- **DeepTMHMM contract:** fixed app `DTU/DeepTMHMM`, CLI `--fasta <path>`, controlled result `predicted_topologies.3line`.
- **SignalP contract:** fixed app `DTU/SignalP-6`, CLI `--fastafile <path> --output_dir output --format all --organism eukarya --mode slow`, controlled result `prediction_results.txt`.
- **DeepLoc blocker:** `DTU/DeepLoc-2.1` was not published on BioLib when checked. Godsgate reports `unsupported_model_version` and does not substitute a different localization model automatically. The standalone DTU service/package remains a possible future backend, subject to its separate distribution and license terms.
- **License posture:** public web access and portable-package/commercial terms differ by tool. Godsgate therefore requires `protein_features.license_accepted=true` before invoking any runner and stores the license caveat in model evidence.
- **Fail-closed implementation note:** optional SDK imports are lazy. The subprocess accepts only the two fixed operation names above; missing credentials, license, SDK, successful exit, controlled output file, or parseable result blocks instead of emitting an empty prediction.

---

## 5. Hosted foundation-model contracts (verified 2026-07-13)

### Biohub ESM C and ESMFold2

- **Official source:** https://github.com/Biohub/esm
- **Client boundary:** `requirements-hosted-models.lock` excludes ESM, PyTorch, Triton, CUDA, JAX, weights, and model repositories. Godsgate uses a standard-library HTTPS adapter only.
- **Authentication/base URL:** Biohub developer token, sent only as a bearer header to `https://biohub.ai`. The former `forge.evolutionaryscale.ai` host is a legacy endpoint.
- **ESM C embedding contract:** call hosted `encode`, then `logits` with embeddings enabled. Godsgate validates a finite rank-2 residue tensor, mean-pools it, and stores little-endian float32 residue embeddings plus hashed JSON metadata.
- **ESMFold2 contract:** call hosted `fold`; Godsgate validates returned atom coordinates and confidence and emits a bounded PDB artifact.
- **Drift risks:** model IDs are dated and remote request/response schemas may change. Keep wire access inside `biohub.py` and reject malformed tensors or coordinates.

### NVIDIA NIM: Boltz-2

- **Official API:** https://docs.nvidia.com/nim/bionemo/boltz2/latest/inference.html · https://docs.api.nvidia.com/nim/reference/mit-boltz2-infer
- **Hosted endpoint:** `POST https://health.api.nvidia.com/v1/biology/mit/boltz2/predict`; synchronous Bearer-authenticated JSON.
- **Contract:** polymers contain `id`, `molecule_type`, and `sequence`; ligands contain `id`, `smiles` or `ccd`, and their own `predict_affinity`; request `output_format="mmcif"`. The response must contain `structures`, `confidence_scores`, and optional per-ligand `affinities` arrays. Godsgate records current model version `2.2.1` and validates coordinate syntax.

### NVIDIA NIM: OpenFold3

- **Official API:** https://docs.nvidia.com/nim/bionemo/openfold3/latest/example-requests.html · https://docs.api.nvidia.com/nim/reference/openfold-openfold3-infer
- **Hosted endpoint:** `POST https://health.api.nvidia.com/v1/biology/openfold/openfold3/predict`; synchronous Bearer-authenticated JSON.
- **Contract:** top-level `request_id` and exactly one `inputs` item containing `input_id`, a `molecules` array, and `output_format`. The response must contain `outputs[0].structures_with_scores`; Godsgate uses the first ranked structure and `complex_plddt_score`, validates CIF/PDB syntax, and records current NIM release `1.5.0`.

### NVIDIA NIM: Evo 2

- **Official endpoints:** https://docs.nvidia.com/nim/bionemo/evo2/2.0.0/endpoints.html
- **Verified limitation:** the documented `/generate` endpoint generates sequence and the `/forward` endpoint returns selected model-layer arrays. Neither defines the genomic variant score previously claimed by Godsgate's `score_genomic_variant` interface.
- **Verdict:** capability is blocked as `unsupported_model_version` and no request is sent. Enabling it requires choosing a scientifically defined score (for example, a reference/alternate log-likelihood comparison), specifying context construction and strand handling, and validating that method against the provider's forward outputs.

---

## 6. Local AI model contracts (verified 2026-07-13)

- **ESMFold v1:** Meta's official `facebookresearch/esm` contract uses `esm.pretrained.esmfold_v1()`, `eval()`, device selection, and `infer_pdb(sequence)`. Godsgate validates PDB coordinates and averages atomic B-factor pLDDT. The configured weights directory is used as the Torch hub cache. The newer Biohub `esm` SDK shares the Python import name but may not expose this legacy model; readiness fails as `unsupported_model_version` rather than guessing. Source: https://github.com/facebookresearch/esm
- **ColabFold:** the official batch entry point is `colabfold_batch INPUT OUTPUT`. Godsgate supports only explicit `--msa-mode single_sequence` for the fully local adapter, passes `--model-type`, selects the documented rank-001 PDB, and reads the matching pLDDT score artifact. Full local MMseqs2 databases or shared-server MSA modes require a separate verified configuration. Source: https://github.com/sokrypton/ColabFold
- **Boltz-2:** the official `boltz predict INPUT.yaml` schema uses typed `sequences` and `properties: [{affinity: {binder: ID}}]`. Godsgate uses the configured cache, accelerator, mmCIF output, and override flag; it pairs confidence metadata to model-indexed structures and keeps native `log10(IC50)`/binder-probability outputs distinct. Source: https://github.com/jwohlwend/boltz/blob/main/docs/prediction.md
- **Chai-1:** the official Python entry point is `chai_lab.chai1.run_inference` over typed FASTA headers such as `protein|name=A` and `ligand|name=L`. Godsgate selects the maximum aggregate-ranked CIF, points `CHAI_DOWNLOADS_DIR` at the configured local weights, and rejects affinity requests because Chai does not expose the Boltz affinity contract. Source: https://github.com/chaidiscovery/chai-lab
- **AlphaFold 3:** official input dialect `alphafold3`, version 4, requires `name`, non-empty `modelSeeds`, and typed `sequences`; the runner uses `--json_path`, `--model_dir`, `--db_dir`, and `--output_dir`. Godsgate accepts only unmodified protein/RNA/DNA and ligand/ion SMILES or CCD inputs, selects the highest `ranking_score`, and requires both weights terms and non-commercial acknowledgement. Source: https://github.com/google-deepmind/alphafold3/blob/main/docs/input.md
- **DeepFRI:** official sequence inference uses `predict.py --seq SEQUENCE -ont ONTOLOGY --model_config FILE --output_fn_prefix PREFIX`. Godsgate validates probability scores in `[0,1]` and exact GO/EC identifiers. Source: https://github.com/flatironinstitute/DeepFRI
- **CLEAN:** the official FASTA wrapper writes max-separation rows whose numeric values are pairwise distances to EC cluster centers; lower is better. The current Godsgate evidence schema assumes higher model scores mean higher confidence, so CLEAN is deliberately blocked pending an explicit lower-is-better score representation. No monotonic transformation is invented. Source: https://github.com/tttianhao/CLEAN

## Function Prediction (CLEAN / DeepFRI)

- **Access date:** 2026-07-05.
- **Sources checked:** https://github.com/tttianhao/CLEAN · https://github.com/flatironinstitute/DeepFRI
- **Use in godsgate:** EC/GO function prediction for sequences where homology is weak or absent.
- **License posture:** CLEAN includes a research-use license and large pretrained files; DeepFRI is BSD-3. The selected backend must be snapshotted and accepted via `function_prediction.license_accepted=true`.
- **Invocation model:** local backend only in this slice. Repos/weights are user-provided paths; Godsgate does not download model files.
- **Fail-closed implementation note:** missing repo/module, missing weights, unaccepted license, or GPU requirement becomes a capability blocker.

## NVIDIA BioNeMo NIM

- **Access date:** 2026-07-05.
- **Sources checked:** https://docs.nvidia.com/nim/bionemo/boltz2/latest/ · https://docs.nvidia.com/nim/bionemo/openfold3/latest/overview.html · https://build.nvidia.com/explore/biology
- **Use in godsgate:** hosted Boltz-2 complex/affinity, OpenFold3 structure prediction, and Evo 2 genomic scoring.
- **Auth:** NVIDIA/NGC API key, configured with `bionemo.api_key` or `GODSGATE_NGC_API_KEY`. HTTP 401/403 maps to `auth_required_401/403`.
- **Endpoint posture:** hosted base/path values are config fields. Local self-hosted Boltz-2 NIM documentation used `POST /biology/mit/boltz2/predict`; hosted paths may include `/v1` and must be rechecked before live use.
- **Observed response fields:** Boltz-2 affinity fields are preserved as `affinity_pred_value` and `affinity_probability_binary`; structures/confidence are parsed by field name.

## Structure Prediction (ESMFold2 / ColabFold / OpenFold3)

- **Access date:** 2026-07-05.
- **Sources checked:** https://github.com/Biohub/esm · https://docs.nvidia.com/nim/bionemo/openfold3/latest/overview.html · ColabFold project documentation should be rechecked before local execution.
- **Use in godsgate:** fold novel sequences only when AlphaFold DB lookup misses, then optionally hand predicted structure to Foldseek.
- **Auth / runner model:** Biohub token through `GODSGATE_BIOHUB_API_TOKEN` for remote ESM-style backends; local backends require user-provided weights/binaries/databases.
- **Fail-closed implementation note:** AFDB lookup remains preferred. Missing token, weights, license, or GPU blocks prediction.

## ESM Embeddings and ESM Atlas

- **Access date:** 2026-07-05.
- **Sources checked:** https://github.com/Biohub/esm · https://www.evolutionaryscale.ai/policies/cambrian-open-license-agreement · https://esmatlas.com
- **Use in godsgate:** ESM C/ESM3 embeddings as hypothesis-tier sequence representations; ESM Atlas as best-effort predicted metagenomic structure lookup.
- **Auth / license:** Biohub token via `GODSGATE_BIOHUB_API_TOKEN`; legacy `GODSGATE_ESM_FORGE_TOKEN` is accepted. ESM C/ESMC 300M license terms must be checked before local/commercial use.
- **Fail-closed implementation note:** embeddings write vector artifacts to disk and do not assert function by themselves. ESM Atlas remains disabled by default and never load-bearing.

## Boltz-2 (local) and Chai-1

- **Access date:** 2026-07-05.
- **Sources checked:** https://github.com/jwohlwend/boltz · https://pypi.org/project/boltz/ · https://github.com/chaidiscovery/chai-lab
- **Use in godsgate:** local/air-gapped complex structure and affinity prediction.
- **License posture:** Boltz-2 code and weights are MIT per current sources. Chai README currently says Apache-2.0 for code and weights, but Godsgate keeps `chai1_license_accepted=false` by default until the exact README/LICENSE and any conflicting issue context are snapshotted for the install.
- **Invocation model:** local binaries/modules only; user provides weights. CPU may be explicitly selected but GPU is the default readiness gate.

## Design Mode (RFdiffusion / ProteinMPNN / DiffDock)

- **Access date:** 2026-07-05.
- **Sources checked:** https://github.com/RosettaCommons/RFdiffusion · https://github.com/dauparas/ProteinMPNN
- **Use in godsgate:** de-novo design and docking hypotheses only.
- **License / safety posture:** RFdiffusion is BSD-style/free for nonprofit and for-profit use; ProteinMPNN is MIT. Execution is hard-gated behind `design_mode.biosecurity_ack=true`.
- **Fail-closed implementation note:** all design/docking outputs are forced to `hypothesis` tier with explicit non-validation language.

## AlphaFold 3 (weights)

- **Access date:** 2026-07-05.
- **Source checked:** https://github.com/google-deepmind/alphafold3/blob/main/WEIGHTS_TERMS_OF_USE.md
- **Use in godsgate:** local AlphaFold 3 complex prediction only as a gated-last option.
- **Terms posture:** weights are request-only, non-commercial-only, and may not be shared. Godsgate requires both `weights_terms_accepted=true` and `non_commercial_ack=true`, plus user-provided weights/databases/GPU.
- **Preference note:** prefer Boltz-2, Chai-1, or OpenFold3 NIM when license and mission fit.

## Track-only AI Model Rows

- **Access date:** 2026-07-05.
- **Tools tracked:** GigaTIME, Parabricks/DeepVariant, Evo 2 beyond lookup.
- **Use in godsgate:** none. They are visible in capability reporting as `off_mission_track_only` so Godsgate is honest about not executing off-mission modalities.

---

## Caveats & Review Notes

1. **Perishable facts flagged above** (re-verify before any dependent spec):
   OpenAlex key requirement (Feb 2026), Crossref rate-limit change (Dec 2025), IWC
   workflow count (121 vs 109), ESM Atlas API reliability, Foldseek Search Server
   API shape, and AlphaFold DB prediction JSON field names.
2. **Honesty discipline.** Every `❔` row is unverified and must not be quoted as fact in
   a spec without a fresh check. License rows marked `❔` especially — confirm before
   advertising any tool as integrable.
3. **No code consumes this file yet.** If a future capability-matrix feature needs these
   facts structured, add `configs/external_tool_sources.toml` then, mirroring this doc.
4. **Provenance.** Web-verified rows cite their source URL inline. Unverified rows are
   marked and carry no authority.
