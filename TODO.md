# TODO

## Current Priority: Evidence Connectors And Optional Executors

Godsgate now has trusted Galaxy execution plumbing. The next useful expansion is
not "run every biology model"; it is a disciplined evidence layer for sequence,
structure, function, variant, imaging, and workflow hypotheses.

Principle: model outputs are computational/theoretical evidence. Godsgate should
capture provenance, confidence, caveats, and disagreement rather than presenting
predictions as experimental truth.

## Product Principle

- Do not turn Godsgate into a giant ML repository.
- Add AlphaFold, ESM, GigaTIME, BioNeMo, Parabricks, BioClaw-style systems, and
  related tools as optional scientific executors that Godsgate can call through
  the tool registry.
- Every executor must produce normalized Godsgate artifacts: provenance,
  confidence, limitations, evidence claims, output paths, and validation caveats.
- Godsgate's job is to route the task, run the right tool, capture provenance,
  score evidence quality, detect unsupported claims, build the evidence graph,
  write the report, and package the run.
- The product is not the raw model output. The product is the ranked,
  evidence-backed biological explanation.

## Evidence Quality Backlog

- Improve evidence retrieval and topic decomposition so future runs reduce
  `source_topic_facets_missing`.
- Reduce placeholder-dominated evidence before treating raw Godsgate manuscripts
  as adequate final outputs.
- Preserve the core truth standard: Godsgate must not overclaim placeholder,
  literature-only, model-only, or partially executed workflows as fresh
  computational results.
- Before changing validation, execution routing, or manuscript-generation
  behavior, follow `AGENTS.md` and read `docs/codex-next-steps.md`.

## Build Order

1. Add low-risk read-only evidence connectors.
2. Add Biohub ESMC as the first model-backed executor.
3. Add structure comparison and ranked hypothesis generation.
4. Add optional structure/complex predictors for cross-checking.
5. Add AlphaFold 3 only as a terms-gated optional executor.
6. Keep protein design, binder design, and ligand screening behind explicit
   design-mode and safety gates.
7. Preserve exploratory tracks for GigaTIME, Parabricks, BioNeMo, and BioClaw so
   they can be researched and tried without being mistaken for already-supported
   Godsgate capabilities.

## Shared Evidence Contract

Add a shared `foundation_model_evidence` artifact for all model-backed outputs.

Required fields:

- `tool_name`
- `tool_version`
- `provider`
- `model_id`
- `model_version_or_ref`
- `source_urls`
- `license_or_terms_url`
- `usage_constraints`
- `input_type`
- `input_identifier`
- `input_hash`
- `parameters`
- `outputs`
- `confidence`
- `evidence_claims`
- `provenance`
- `limitations`
- `cache_key`

Every connector must record whether its evidence is:

- experimental
- curated database evidence
- computational prediction
- theoretical model output
- literature-backed
- unvalidated

Make these artifacts consumable by existing sources, claims, citations,
diagnostics, evidence graph, validation, reproducibility, manuscript, supplement,
and packaging flows.

## Target Biological Question

Test whether Godsgate can turn an unknown DNA, RNA, or protein input into a
ranked, evidence-backed biological hypothesis.

Target chain:

```text
sequence
-> baseline annotation
-> ESM representation
-> structure prediction
-> comparison
-> ranked function/process hypothesis
-> confidence + citations + caveats
```

The key evaluation question is: does model evidence add useful signal beyond
BLAST/Pfam/curated database evidence alone?

Useful signals:

- remote homology.
- confident folded domains.
- conserved pockets.
- mutation-sensitive residues.
- interaction confidence.
- model agreement.
- model disagreement.

## Phase 1: Read-Only Evidence Connectors

These should be first because they are high signal, cheaper than inference, and
reduce overclaiming.

### AlphaFold DB Lookup

- Add `tool.alphafold_db.lookup`.
- Use the AlphaFold Protein Structure Database before expensive prediction.
- Fetch existing predicted structures by UniProt accession when available.
- Use it to determine whether the exact UniProt target or a close homolog already
  has structure evidence.
- Capture whether homolog transfer is justified or whether the sequence is a
  divergent research target.
- Store pLDDT/PAE-style confidence fields when available.
- Record that AlphaFold DB structures are predictions, not experimental
  structures.
- Source: https://alphafold.ebi.ac.uk/api-docs

### RCSB PDB Evidence

- Audit and extend the existing RCSB connector in `bioagent/databases/structure/pdb.py`.
- Use RCSB Data API metadata for experimental structures, ligands, assemblies,
  citations, methods, and validation context.
- Prefer experimental structures over predicted structures when both are
  relevant.
- Source: https://data.rcsb.org/

### InterPro / Pfam / GO Annotation

- Add or harden an InterPro-backed domain/function connector.
- Capture InterPro entries, Pfam domains, PANTHER/CDD/Gene3D mappings, GO terms,
  catalytic sites, transmembrane/signal/disorder annotations where available.
- Use these as the baseline evidence that ESMC/structure models must improve on.
- Source: https://www.ebi.ac.uk/interpro/api/

### Foldseek Structure Search

- Add `tool.structure.foldseek_search`.
- Search predicted or experimental structures against PDB, AlphaFoldDB, and
  ESMAtlas-scale structure sets.
- Use for remote structural homology, fold comparison, clustering, and model
  disagreement analysis.
- Source: https://github.com/steineggerlab/foldseek

### ESM Atlas Lookup

- Add read-only ESM Atlas lookup before ESMFold2 prediction.
- Use it to find existing ESM-derived structure/context evidence.
- Keep separate from Biohub ESMC inference.
- Source: https://github.com/Biohub/esm

### Fast Structure Prediction

- Add `tool.esmfold.predict_structure` and `tool.esmfold2.predict_structure`
  aliases if both naming styles are useful.
- Track ESMFold or ESMFold2 as the fast single-sequence option.
- Consider OpenFold, ColabFold, Boltz-2, Chai-1, and Protenix as optional
  alternatives depending on the input type.
- Capture pLDDT, low-confidence regions, repeated domains, pockets/grooves, and
  fold-similarity evidence.

## Phase 2: Biohub ESMC Integration

ESMC through Biohub is the best first model-backed connector.

Feasibility notes:

- Biohub exposes ESMC/ESMFold2 through Biohub Platform APIs and local Hugging
  Face usage.
- Biohub API access uses developer-console tokens, credits, and rate limits.
- ESMC is useful for embeddings, sequence scoring, remote similarity, novelty,
  and functional evidence.
- ESMFold2 is useful for fast single-sequence structure prediction, but should be
  a separate optional structure executor.
- Biohub documents safety guardrails for controlled pathogens/toxins; Godsgate
  should preserve those restrictions.
- Source: https://github.com/Biohub/esm
- Platform: https://biohub.ai

Implementation tasks:

- Add `bioagent/integrations/biohub_esm.py`.
- Keep room for a higher-level `bioagent/integrations/esm.py` wrapper if the
  connector later supports Biohub, local Hugging Face, and other ESM-family
  backends behind one interface.
- Back the config with an `ESMSettings` or Biohub-specific settings dataclass in
  `bioagent/config.py`.
- Add config only to `bioagent/config.py` and `configs/system.example.toml`;
  do not edit `configs/system.toml`.
- Add settings:

```toml
[biohub]
enabled = false
base_url = "https://biohub.ai"
api_token_env = "BIOHUB_API_TOKEN"
default_esmc_model = "esmc-600m-2024-12"
default_hf_model = "biohub/ESMC-6B"
cache_dir = ".godsgate/cache/biohub"
```

- Add tools:
  - `tool.esmc.embed`
  - `tool.esmc.logits`
  - `tool.esmc.variant_score`
  - `tool.esm_atlas.lookup`
  - `tool.esmfold2.predict_structure`
- Add controller methods or tool wrappers:
  - `run_esm_profile(...)`
  - `run_esm_sae_features(...)`
  - `run_esmfold2_prediction(...)`
- Cache outputs by sequence hash, model id, and parameters.
- Mock the network boundary in tests.
- Add a doctor check that verifies configuration without printing tokens.
- Store embeddings, nearest-neighbor results, mutation scores, feature summaries,
  and model caveats as evidence nodes.

Pipeline placement:

```text
fetch_ncbi_data
run_blast
annotate_domains
run_esm_profile
summarize_function
```

Outputs to capture:

- protein embedding path.
- nearest known proteins or families.
- residue-level features.
- zero-shot mutation scores when requested.
- interpretable sparse-autoencoder feature summaries when available.
- functional similarity and novelty score.
- confidence and limitations.

## Phase 3: Structure Comparison And Hypothesis Ranking

- Add `tool.structure.compare`.
- Add `tool.hypothesis.rank`.
- Combine BLAST, UniProt, InterPro/Pfam, RCSB, AlphaFold DB, Foldseek, ESMC,
  ESM Atlas, and citations.
- Output ranked hypotheses with confidence and caveats.
- Never state "this protein is X" from one model alone.
- Compare predicted folds to known structures.
- Capture pLDDT, PAE, pTM, ipTM, pocket residues, conserved motifs, interface
  confidence, and model disagreement.
- For complexes, treat ipTM-like confidence bands carefully:
  - high confidence interaction evidence above strong thresholds.
  - likely failure below weak thresholds.
  - gray zone should remain uncertain.

Preferred wording pattern:

```text
The best-supported hypothesis is X because curated domains, sequence homology,
structure search, and ESMC similarity agree. Confidence is medium because the
substrate specificity and organism-level role remain unvalidated.
```

Validation benchmark:

- 5 well-known proteins such as GFP, hemoglobin, insulin receptor domain,
  lysozyme, and carbonic anhydrase.
- 5 proteins with known structures but weaker annotations.
- 5 unknown or hypothetical bacterial proteins.
- 5 proteins from real Godsgate workflows.

For each target, compare:

- BLAST/UniProt/InterPro baseline.
- RCSB and AlphaFold DB lookup.
- Foldseek structure search.
- ESMC embedding/logit evidence.
- Optional structure prediction.
- Final ranked hypothesis with citations and caveats.

Success metric: Godsgate identifies when model evidence improves, fails to
improve, or conflicts with baseline annotation.

## Phase 4: Optional Structure And Complex Predictors

These are useful, but they should be optional compute executors, not default
read-only connectors.

### AlphaFold 3

Recommendation: start with AlphaFold DB retrieval, not AlphaFold 3 generation.

- Add `bioagent/integrations/alphafold3.py` only when terms and runtime are
  explicitly configured.
- Do not automate or scrape the AlphaFold Server web UI.
- Use local AlphaFold 3 only when the user has model parameter access, compatible
  non-commercial use, Docker/CUDA, required databases, and suitable GPU capacity.
- Capture Google/DeepMind terms and output restrictions with every run.
- Add explicit non-clinical and theoretical-model caveats.
- Sources:
  - https://github.com/google-deepmind/alphafold3
  - https://github.com/google-deepmind/alphafold3/blob/main/WEIGHTS_TERMS_OF_USE.md
  - https://github.com/google-deepmind/alphafold3/blob/main/OUTPUT_TERMS_OF_USE.md

Potential tools:

- `tool.alphafold3.predict_complex`
- `tool.alphafold3.summarize_output`
- `run_alphafold3_prediction(input_json, output_dir)`
- `summarize_alphafold3_output(output_dir)`
- `extract_structure_confidence(output_dir)`

Expected output layout:

```text
analysis/structures/alphafold3/<target>/
  input.json
  model.cif
  confidence.json
  ranking_scores.json
  provenance.json
  structure_summary.json
  limitations.json
```

### Boltz-2

- Use for open biomolecular complex prediction and binding-affinity evidence.
- Stronger fit than AlphaFold 3 for commercial-compatible exploration because
  code and weights are MIT licensed.
- Treat affinity outputs as screening evidence, not lead-optimization truth.
- Source: https://github.com/jwohlwend/boltz

### Chai-1

- Use as an AF3-like cross-check for proteins, small molecules, DNA/RNA,
  glycosylations, and restrained prediction.
- Apache 2.0 code and weights make licensing friendlier than AlphaFold 3.
- Source: https://github.com/chaidiscovery/chai-lab

### Protenix

- Track as a newer open AF3-style biomolecular structure predictor.
- Apache 2.0 code and model parameters are attractive, but treat maturity as a
  review item before default routing.
- Source: https://github.com/bytedance/Protenix

### ColabFold / MMseqs2

- Use as a practical AF2-style local folding and MSA workhorse.
- Useful for batching, local execution, and AF3-compatible MSA JSON export.
- Source: https://github.com/sokrypton/ColabFold

### OpenFold

- Track as a trainable, PyTorch AlphaFold 2 reproduction and local research
  fallback.
- Source: https://github.com/aqlaboratory/openfold

## Phase 5: Design And Ligand Tools, Gated

These tools move Godsgate from interpretation into intervention/design. They
should be explicitly opt-in.

### RFdiffusion And ProteinMPNN

- RFdiffusion: de novo protein, motif scaffolding, and binder design.
- ProteinMPNN: sequence design/scoring for fixed or generated backbones.
- Require explicit design mode, safety review, provenance capture, and clear
  "not experimentally validated" language.
- Sources:
  - https://github.com/RosettaCommons/RFdiffusion
  - https://github.com/dauparas/ProteinMPNN

### Docking And Ligand Screening

- DiffDock: protein-small molecule pose prediction, not direct affinity.
- GNINA: docking with CNN scoring/optimization.
- AutoDock Vina: fast open-source docking and virtual screening baseline.
- Require ligand/protein input validation, scoring caveats, and no therapeutic
  claims without external validation.
- Sources:
  - https://github.com/gcorso/DiffDock
  - https://github.com/gnina/gnina
  - https://github.com/ccsb-scripps/AutoDock-Vina

### AlphaMissense

- Add only for human missense variant interpretation.
- Prefer lookup of precomputed predictions rather than attempting new inference;
  trained model weights are not released.
- Record that labels are computational predictions and not ACMG/AMP clinical
  classifications.
- Sources:
  - https://github.com/google-deepmind/alphamissense
  - https://alphamissense.hegelab.org/

## Phase 6: Other Executors To Try

These ideas are not stale. They should stay in the roadmap as exploratory
tracks, but each one needs a focused feasibility pass before implementation.

### GigaTIME Pathology Branch

- Goal: extend Godsgate's imaging branch into H&E/pathology-derived immune or
  spatial profiling research.
- Research first:
  - model access and license terms.
  - expected input image formats and preprocessing.
  - runtime requirements.
  - whether outputs are cell-level, patch-level, slide-level, channel-like, or
    summary-only.
- Potential module: `bioagent/integrations/gigatime.py`.
- Potential analysis subtypes:
  - `pathology_virtual_mif`
  - `tumor_microenvironment_modeling`
  - `virtual_spatial_proteomics`
- Potential tools:
  - `run_gigatime_virtual_mif`
  - `summarize_tme_profile`
- Expected output layout:

```text
analysis/pathology/gigatime/
  virtual_mif_channels.zarr
  cell_or_patch_scores.csv
  tme_summary.json
  model_provenance.json
  limitations.json
```

- Potential settings:

```toml
[gigatime]
enabled = false
env_name = "gigatime"
model_source = "prov-gigatime/GigaTIME"
hf_token_env = "HF_TOKEN"
output_root = "analysis/pathology/gigatime"
```

- Back this config with a `GigaTIMESettings` dataclass in `bioagent/config.py`
  if the integration moves past feasibility research.
- Add research-only and non-clinical caveats.
- Require runtime/model-access checks before execution.
- Do not imply clinical diagnostic validity without external validation.

### Parabricks Variant Calling Branch

- Goal: support GPU-accelerated WGS/WES secondary analysis and variant evidence
  reports when NVIDIA Parabricks is available.
- Research first:
  - license and installation requirements.
  - GPU/runtime requirements.
  - whether local Docker, NGC, or cloud execution is the right path.
  - expected FASTQ/BAM/CRAM/reference inputs.
- Potential module: `bioagent/integrations/parabricks.py`.
- Potential analysis subtypes:
  - `variant_calling_parabricks`
  - `genomics_secondary_analysis`
  - `wgs_wes_variant_calling`
- Potential tools:
  - `run_parabricks_germline`
  - `run_parabricks_deepvariant`
  - `summarize_variant_calling_outputs`
  - `run_parabricks_variant_calling`
- Expected inputs:
  - `--fastq-r1`
  - `--fastq-r2`
  - `--bam`
  - `--reference-fasta`
  - `--known-sites-vcf`
- Expected output layout:

```text
analysis/variant_calling/
  variants.vcf.gz
  qc_summary.json
  coverage_summary.json
  methods_provenance.json
  limitations.json
```

- Claims must remain computational unless independently validated.

### BioNeMo / NVIDIA NIM Model Service Layer

- Goal: optional remote or GPU-backed service layer for AI biology and drug
  discovery models.
- Research first:
  - currently available BioNeMo/NIM models.
  - pricing, rate limits, and account requirements.
  - local NIM versus hosted API behavior.
  - license and allowed-use terms for each model.
- Potential module: `bioagent/integrations/bionemo.py`.
- Keep disabled unless credentials and runtime are explicitly configured.
- Potential config:

```toml
[bionemo]
enabled = false
mode = "api" # api | local_nim
base_url = ""
api_key_env = "NVIDIA_API_KEY"
default_model = ""
```

- Potential tools:
  - `run_bionemo_model`
  - `run_bionemo_virtual_screening`
  - `run_bionemo_binder_design`
- Initial test set:
  - ESM2-style embeddings.
  - MSA search.
  - ESMFold/OpenFold-style structure prediction.
  - OpenFold3/Boltz-2-style complex prediction.
  - virtual screening.
- Avoid binder-design and virtual-screening workflows until Godsgate has safety
  rules, provenance capture, and validation gates for design/screening claims.
- Track Boltz-2, OpenFold-style, and OpenFold3-style alternatives for complex
  modeling, with license and maturity checks before routing user work to them.

### BioClaw-Style Skill Adapter

- Goal: safely consume external bioinformatics skill modules without letting
  them bypass Godsgate's provenance, sandboxing, and validation systems.
- Treat BioClaw and ClawBio-style systems as skill adapters, not as a hardwired
  external agent.
- Potential module: `bioagent/integrations/skills.py`.
- Potential skill layout:

```text
skills/
  blast_skill/
    SKILL.md
    manifest.json
    runner.py
  protein_rendering_skill/
    SKILL.md
    manifest.json
    runner.py
```

- Potential tools:
  - `list_installed_skills`
  - `list_external_skills`
  - `inspect_skill`
  - `inspect_external_skill`
  - `run_skill`
  - `run_external_skill`
- Guardrails:
  - skills must be allowlisted.
  - commands must run in a sandbox or container.
  - network access must be explicit.
  - file writes must stay inside the run directory.
  - outputs must become Godsgate artifacts.
  - untrusted skills trigger human review gates.

## Implementation Locations

- Read-only database connectors:
  - `bioagent/databases/structure/`
  - `bioagent/databases/protein/`
- Model/API integrations:
  - `bioagent/integrations/`
- Tool registration:
  - `bioagent/tools/registry.py`
- Controller methods:
  - `bioagent/controller.py`
- Config:
  - `bioagent/config.py`
  - `configs/system.example.toml`
- Tests:
  - `tests/test_*`

Do not store API keys in committed files. Do not print tokens in logs, doctor
checks, or review artifacts.

## Registry, Workflow, And Routing Updates

### Integration Modules

- Add or extend:
  - `bioagent/integrations/biohub_esm.py`
  - `bioagent/integrations/esm.py`
  - `bioagent/integrations/alphafold3.py`
  - `bioagent/integrations/gigatime.py`
  - `bioagent/integrations/bionemo.py`
  - `bioagent/integrations/parabricks.py`
  - `bioagent/integrations/skills.py`

### Controller

- Add methods to `AutonomousBioPipeline`:
  - `run_esm_profile(...)`
  - `run_esm_sae_features(...)`
  - `run_esmfold2_prediction(...)`
  - `run_alphafold3_prediction(...)`
  - `run_gigatime_virtual_mif(...)`
  - `run_bionemo_model(...)`
  - `run_parabricks_variant_calling(...)`
  - `run_skill(...)`

### Tool Registry

- Add `ToolSpec`s in `bioagent/tools/registry.py` for the new connectors and
  optional executors.
- Ensure all new tools appear in manifest export.
- Suggested tool ids:
  - `run_esm_profile`
  - `run_esm_sae_features`
  - `run_esmfold2_prediction`
  - `run_alphafold3_prediction`
  - `run_gigatime_virtual_mif`
  - `run_bionemo_model`
  - `run_parabricks_variant_calling`
  - `list_external_skills`
  - `run_external_skill`

### Hermes Workflow

- Update `configs/hermes_research_paper_workflow.yaml` with optional callables
  only after the corresponding tool is implemented and tested.
- Example callables from the original roadmap:

```json
{"name": "run_esm_profile", "callable": "bioagent.tools.registry:run_esm_profile"}
{"name": "run_alphafold3_prediction", "callable": "bioagent.tools.registry:run_alphafold3_prediction"}
{"name": "run_gigatime_virtual_mif", "callable": "bioagent.tools.registry:run_gigatime_virtual_mif"}
```

- Potential optional steps:
  - `protein_foundation_modeling`
  - `structure_prediction`
  - `pathology_virtual_profiling`
  - `model_output_validation`

### Execution Routing

- Update `bioagent/research/execution.py` once each branch has a real executor.
- Candidate executable non-sequence branches:

```python
EXECUTABLE_NONSEQUENCE_BRANCHES = {
    "pathology_virtual_mif": "nonsequence_pipeline_pathology_virtual_mif",
    "variant_calling_parabricks": "nonsequence_pipeline_variant_calling",
}
```

- Update project classification to recognize:
  - `alphafold`
  - `structure prediction`
  - `protein foundation model`
  - `esm`
  - `protein language model`
  - `virtual mif`
  - `tumor microenvironment`
  - `parabricks`
  - `variant calling`
  - `whole genome sequencing`

## Immediate Commands To Try

These are exploratory commands, not evidence that the optional executors are
already wired.

### Research-Only Comparison

```bash
python3 -m bioagent.cli research-paper \
  "Compare AlphaFold 3, Biohub ESM, GigaTIME, NVIDIA BioNeMo, and Parabricks as modular AI biology tools for a local research-paper agent" \
  --research-mode always \
  --pipeline-mode never
```

### Current Sequence Workflow

```bash
python3 -m bioagent.cli run "TP53 [Homo sapiens]" --config configs/system.toml
```

### Current RNA-Seq Or Imaging Routing

```bash
python3 -m bioagent.cli research-paper \
  "tomato root RNA-seq drought stress analysis" \
  --pipeline-mode always \
  --count-matrix path/to/counts.tsv \
  --sample-sheet path/to/samples.tsv
```

```bash
python3 -m bioagent.cli research-paper \
  "microscopy image segmentation and phenotyping" \
  --pipeline-mode always \
  --image-input path/to/image.tif
```

## Open Access Onboarding

- Add an `onboard` or `doctor --onboarding` command for first-time users.
- Detect available workflows and optional executors without implying they are
  configured.
- Check:
  - Python version and package install.
  - local configuration files.
  - Hermes bridge availability.
  - Galaxy configuration and trusted execution coverage.
  - optional Biohub/AlphaFold/structure executor settings without printing
    secrets.
  - writable output/archive directories.
- Provide starter workflows:
  - literature-only research brief.
  - sequence annotation demo.
  - small protein evidence workflow.
  - RNA-seq/count-matrix dry run.
  - imaging input dry run.
- Include sample data or small fixtures that run quickly and prove the system
  works without GPU, commercial APIs, or private datasets.
- Teach the truth model:
  - literature synthesis is not fresh computation.
  - placeholder-dominated evidence is not a final manuscript.
  - model predictions are computational/theoretical evidence.
  - clinical, diagnostic, therapeutic, and commercial-use claims require extra
    gates.
- Generate a first-run report that tells the user what is ready, what is missing,
  and what kind of scientific claims Godsgate can responsibly make on their
  machine.
- Add documentation for common paths:
  - "I only want a research brief."
  - "I have a protein sequence."
  - "I have RNA-seq counts."
  - "I have images."
  - "I want to connect Galaxy."
  - "I want to enable optional AI biology executors."
- Add tests that keep onboarding honest: no success state unless required checks
  actually pass, and no workflow should imply unsupported computation.

## Cross-Cutting Guardrails

- Default install stays lightweight.
- Heavy ML stacks remain optional, containerized, API-backed, or external-job
  backed.
- Every executor fails closed when credentials, model access, databases, GPU,
  Docker, or required inputs are missing.
- Every model run records source, model id, model version/ref, terms, inputs,
  parameters, output paths, confidence, and limitations.
- Every manuscript section using model evidence states whether the evidence is
  computational, theoretical, literature-backed, experimentally validated, or
  unvalidated.
- Clinical, diagnostic, therapeutic, pathogen/toxin, binder-design, ligand
  screening, and commercial-use claims require explicit validation and licensing
  review gates.
