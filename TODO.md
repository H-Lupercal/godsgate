# TODO

## Current Handoff: Honest Preprint Gate

- Status: active branch context.
- Before changing validation, execution routing, or manuscript-generation behavior, read `docs/codex-next-steps.md`.
- Preserve the current priority: Godsgate must not overclaim placeholder, literature-only, or partially executed workflows as fresh computational results.

## Orphan Crop Climate Pangenomics Run

- Status: `CAN_RUN_PARTIALLY`
- Archive: `/home/neil/godsgate_results/orphan-crop-climate-pangenomics`
- Best report to read: `/home/neil/godsgate_results/orphan-crop-climate-pangenomics/supplemental_evidence_review.md`
- Raw Godsgate manuscript: `/home/neil/godsgate_results/orphan-crop-climate-pangenomics/godsgate_output/final_research_paper.md`

### Truth Preflight

- Verified: Godsgate ran against the active local repo, the Hermes inference bridge on `127.0.0.1:8000` was up, doctor passed, and the raw output was archived.
- Not verified: No new pangenome assembly, structural variant calling, methylome analysis, GWAS, or field phenotype analysis was executed.
- Inference risk: The biological answer is a literature/database synthesis, not a fresh computational result.
- Caveat: Godsgate's raw `evidence_quality.json` says `passed: false`, `result_mode: placeholder_dominated_evidence`, with blockers `source_topic_facets_missing` and `placeholder_dominated_evidence`.

### Use Guidance

- Treat `supplemental_evidence_review.md` as the grounded deliverable.
- Treat the raw Godsgate manuscript as provenance plus a partial workflow artifact.
- Do not present this run as a fresh pangenomic, structural-variant, epigenomic, GWAS, or field-phenotyping analysis.

### Next Engineering Target

- Improve evidence retrieval and topic decomposition so future runs reduce `source_topic_facets_missing`.
- Reduce placeholder-dominated evidence before treating raw Godsgate manuscripts as adequate final outputs.

## AI Biology Executor Roadmap

### Product Principle

- Do not turn Godsgate into a giant ML repository.
- Add AlphaFold, ESM, GigaTIME, BioNeMo, Parabricks, and BioClaw-style systems as optional scientific executors that Hermes can call through Godsgate's tool registry.
- Every executor must produce normalized Godsgate artifacts: provenance, confidence, limitations, evidence claims, output paths, and validation caveats.
- Godsgate's job is to route the task, run the right tool, capture provenance, score evidence quality, detect unsupported claims, build the evidence graph, write the report, and package the run.
- The product is not the raw model output. The product is the ranked, evidence-backed biological explanation.

### Shared Evidence Contract

- Add a shared `foundation_model_evidence` artifact format for model outputs.
- Required fields:
  - `tool_name`
  - `tool_version`
  - `input_type`
  - `input_identifier`
  - `input_hash`
  - `parameters`
  - `outputs`
  - `confidence`
  - `evidence_claims`
  - `provenance`
  - `limitations`
- Treat all model outputs as computational/theoretical evidence unless supported by experimental data.
- Make these artifacts consumable by existing sources, claims, citations, diagnostics, evidence graph, validation, reproducibility, manuscript, supplement, and packaging flows.

### Target Biological Question

- Test whether Godsgate can turn an unknown DNA, RNA, or protein input into a ranked, evidence-backed biological hypothesis.
- Target chain:

```text
sequence
-> baseline annotation
-> ESM representation
-> structure prediction
-> comparison
-> ranked function/process hypothesis
-> confidence + citations + caveats
```

- The key evaluation question is: does the model add useful evidence beyond BLAST/Pfam alone?
- Useful signals: remote homology, confident folded domains, conserved pockets, mutation-sensitive residues, interaction confidence, model agreement, and model disagreement.

## Phase 1: ESM Protein Foundation Modeling

- Goal: improve unknown-protein interpretation inside the existing sequence-function workflow.
- Build first because it is the easiest high-value integration and does not require the full AlphaFold 3, GigaTIME, or NVIDIA runtime burden.

### Scope

- Add `bioagent/integrations/esm.py`.
- Add optional config in `bioagent/config.py`:

```python
@dataclass
class ESMSettings:
    enabled: bool = False
    mode: str = "local"  # local | biohub
    model: str = "biohub/ESMC-6B"
    api_token_env: str = "BIOHUB_API_TOKEN"
```

- Add controller methods:
  - `run_esm_profile(...)`
  - `run_esm_sae_features(...)`
  - `run_esmfold2_prediction(...)`
- Register tools:
  - `tool.esm.embed`
  - `tool.esm.variant_score`
  - `run_esm_profile`
  - `run_esm_sae_features`
  - `run_esmfold2_prediction`
- Store embeddings, nearest-neighbor results, mutation scores, feature summaries, and model caveats as evidence nodes.

### Pipeline Placement

```text
fetch_ncbi_data
run_blast
annotate_domains
run_esm_profile
summarize_function
```

### Outputs To Capture

- Protein embedding path.
- Nearest known proteins or families.
- Residue-level features.
- Zero-shot mutation scores when requested.
- Interpretable sparse-autoencoder feature summaries when available.
- Functional similarity and novelty score.
- Confidence and limitations.

## Phase 2: Structure Evidence

### AlphaFold DB Lookup

- Add `tool.alphafold_db.lookup`.
- Check AlphaFold DB before expensive prediction.
- Use it to determine whether the exact UniProt target or a close homolog already has structure evidence.
- Capture whether homolog transfer is justified or whether the sequence is a divergent research target.

### Fast Structure Prediction

- Add `tool.esmfold.predict_structure`.
- Track ESMFold or ESMFold2 as the fast single-sequence option.
- Consider OpenFold2 or ColabFold-style execution as optional alternatives.
- Capture pLDDT, low-confidence regions, repeated domains, pockets/grooves, and fold-similarity evidence.

### AlphaFold 3

- Add `bioagent/integrations/alphafold3.py`.
- Keep AlphaFold 3 as a separate optional executor, not a core dependency.
- Expose:
  - `run_alphafold3_prediction(input_json, output_dir)`
  - `summarize_alphafold3_output(output_dir)`
  - `extract_structure_confidence(output_dir)`
- Register:
  - `tool.alphafold3.predict_complex`
  - `run_alphafold3_prediction`
- Store:

```text
analysis/structures/alphafold3/<target>/
  input.json
  model.cif
  confidence.json
  ranking_scores.json
  provenance.json
  structure_summary.json
```

- Use AlphaFold 3 as a gold-standard experimental reference for serious non-commercial complex experiments, especially proteins, DNA, RNA, ligands, ions, and modifications.
- Do not make it the default local Godsgate engine because local setup can require large databases, high RAM, Docker/CUDA, and serious GPU capacity.
- Add explicit non-clinical and theoretical-model caveats.
- Respect model parameter and output usage restrictions, including non-commercial constraints where applicable.

### Structure Comparison

- Add `tool.structure.compare`.
- Compare predicted folds to known structures.
- Capture pLDDT, PAE, pTM, ipTM, pocket residues, conserved motifs, interface confidence, and model disagreement.
- For complexes, treat ipTM-like confidence bands carefully:
  - high confidence interaction evidence above strong thresholds.
  - likely failure below weak thresholds.
  - gray zone should remain uncertain.

## Phase 3: Ranked Hypothesis Generation

- Add `tool.hypothesis.rank`.
- Combine BLAST, UniProt, Pfam/HMMER, ESM, structure, conserved residues, AlphaFold DB, and citations.
- Output ranked hypotheses with confidence and caveats.
- Never state "this protein is X" based on one model.
- Preferred wording pattern:

```text
The best-supported hypothesis is X because BLAST, Pfam, ESM, structure,
and conserved residues agree. Confidence is medium because substrate and
organism-level role are still unvalidated.
```

### Validation Experiment

- Run a 20-protein benchmark:
  - 5 well-known proteins such as GFP, hemoglobin, insulin receptor domain, lysozyme, and carbonic anhydrase.
  - 5 proteins with known structures but weaker annotations.
  - 5 unknown or hypothetical bacterial proteins.
  - 5 proteins from real Godsgate workflows.
- For each protein:
  - BLAST, UniProt, and Pfam baseline.
  - ESM embedding and nearest known proteins.
  - ESMFold/OpenFold structure.
  - AlphaFold DB lookup.
  - Fold comparison.
  - Ranked hypotheses with confidence, citations, and caveats.
- Success metric: Godsgate identifies when model evidence improves, fails to improve, or conflicts with baseline annotation.

## Phase 4: GigaTIME Pathology Branch

- Goal: extend the existing imaging branch into H&E to virtual immune/spatial profiling research.
- Add `bioagent/integrations/gigatime.py`.
- Extend `imaging_segmentation` with:
  - `pathology_virtual_mif`
  - `tumor_microenvironment_modeling`
  - `virtual_spatial_proteomics`
- Expose:
  - `run_gigatime_virtual_mif(image_input, output_dir)`
  - `summarize_tme_profile(gigatime_output_dir)`
- Output:

```text
analysis/pathology/gigatime/
  virtual_mif_channels.zarr
  cell_or_patch_scores.csv
  tme_summary.json
  model_provenance.json
  limitations.json
```

- Add settings:

```python
@dataclass
class GigaTIMESettings:
    enabled: bool = False
    env_name: str = "gigatime"
    model_source: str = "prov-gigatime/GigaTIME"
    hf_token_env: str = "HF_TOKEN"
    output_root: str = "analysis/pathology/gigatime"
```

- Add research-only and non-clinical caveats.
- Require runtime/model-access checks before execution.

## Phase 5: Parabricks Variant Calling Branch

- Goal: support WGS/WES secondary analysis and variant evidence reports.
- Add `bioagent/integrations/parabricks.py`.
- Add analysis subtypes:
  - `variant_calling_parabricks`
  - `genomics_secondary_analysis`
  - `wgs_wes_variant_calling`
- Add dedicated inputs or map through current Galaxy-style inputs:
  - `--fastq-r1`
  - `--fastq-r2`
  - `--reference-fasta`
  - `--known-sites-vcf`
- Expose:
  - `run_parabricks_germline(fastq_r1, fastq_r2, reference_fasta, output_dir)`
  - `run_parabricks_deepvariant(bam_or_fastq, reference_fasta, output_dir)`
  - `summarize_variant_calling_outputs(vcf, qc_files)`
- Register `run_parabricks_variant_calling`.
- Output:

```text
analysis/variant_calling/
  variants.vcf.gz
  qc_summary.json
  coverage_summary.json
  methods_provenance.json
  limitations.json
```

- Claims must remain computational unless independently validated.

## Phase 6: BioNeMo / NVIDIA NIM Model Service Layer

- Goal: optional remote or GPU-backed service layer for AI biology and drug discovery models.
- Add `bioagent/integrations/bionemo.py`.
- Keep disabled unless credentials and runtime are explicitly configured.
- Add config:

```toml
[bionemo]
enabled = false
mode = "api" # api | local_nim
base_url = ""
api_key_env = "NVIDIA_API_KEY"
default_model = ""
```

- Expose:
  - `run_bionemo_model(model_name, payload)`
  - `run_bionemo_virtual_screening(target_structure, ligand_library)`
  - `run_bionemo_binder_design(target_sequence_or_structure)`
- Initial test set:
  - ESM2 embeddings.
  - ESMFold or OpenFold2.
  - OpenFold3 or Boltz-2 for complexes.
  - MSA search.
- Avoid binder-design workflows until Godsgate has safety rules, provenance capture, and validation gates for design/screening claims.
- Track Boltz-2 and OpenFold3 as possible alternatives for complex modeling, with license and maturity checks before routing user work to them.

## Phase 7: BioClaw-Style Skill Adapter

- Goal: safely consume external bioinformatics skill modules without letting them bypass Godsgate's provenance and validation system.
- Add `bioagent/integrations/skills.py`.
- Treat BioClaw and ClawBio-style systems as skill adapters, not as a hardwired external agent.
- Support skill layout:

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

- Expose:
  - `list_installed_skills()`
  - `inspect_skill(skill_name)`
  - `run_skill(skill_name, payload, sandbox=True)`
- Register:
  - `list_external_skills`
  - `run_external_skill`
- Guardrails:
  - skills must be allowlisted.
  - commands must run in a sandbox or container.
  - network access must be explicit.
  - file writes must stay inside the run directory.
  - outputs must become Godsgate artifacts.
  - untrusted skills trigger human review gates.

## Registry, Workflow, And Routing Updates

### Integration Modules

- Add:
  - `bioagent/integrations/esm.py`
  - `bioagent/integrations/alphafold3.py`
  - `bioagent/integrations/gigatime.py`
  - `bioagent/integrations/bionemo.py`
  - `bioagent/integrations/parabricks.py`
  - `bioagent/integrations/skills.py`

### Controller

- Add methods to `AutonomousBioPipeline`:
  - `run_esm_profile(...)`
  - `run_alphafold3_prediction(...)`
  - `run_gigatime_virtual_mif(...)`
  - `run_bionemo_model(...)`
  - `run_parabricks_variant_calling(...)`
  - `run_skill(...)`

### Tool Registry

- Add `ToolSpec`s in `bioagent/tools/registry.py`:
  - `run_esm_profile`
  - `run_alphafold3_prediction`
  - `run_gigatime_virtual_mif`
  - `run_bionemo_model`
  - `run_parabricks_variant_calling`
  - `list_external_skills`
  - `run_external_skill`
- Ensure all new tools appear in manifest export.

### Hermes Workflow

- Update `configs/hermes_research_paper_workflow.yaml` with optional callables:

```json
{"name": "run_esm_profile", "callable": "bioagent.tools.registry:run_esm_profile"}
{"name": "run_alphafold3_prediction", "callable": "bioagent.tools.registry:run_alphafold3_prediction"}
{"name": "run_gigatime_virtual_mif", "callable": "bioagent.tools.registry:run_gigatime_virtual_mif"}
```

- Add optional steps:
  - `protein_foundation_modeling`
  - `structure_prediction`
  - `pathology_virtual_profiling`
  - `model_output_validation`

### Execution Routing

- Update `bioagent/research/execution.py`.
- Add executable non-sequence branches:

```python
EXECUTABLE_NONSEQUENCE_BRANCHES = {
    "pathology_virtual_mif": "nonsequence_pipeline_pathology_virtual_mif",
    "variant_calling_parabricks": "nonsequence_pipeline_variant_calling",
}
```

- Update `_classify_project()` to recognize:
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

## Build Order

1. Fix current evidence retrieval and placeholder dominance issues.
2. Add shared model-evidence artifact contract.
3. Add ESM profile integration.
4. Add AlphaFold DB lookup and fast structure prediction.
5. Add ranked hypothesis generation and 20-protein benchmark.
6. Add AlphaFold 3 optional executor.
7. Add GigaTIME pathology branch.
8. Add Parabricks variant-calling branch.
9. Add BioNeMo/NIM optional model service layer.
10. Add BioClaw-style skill adapter.

## Open Access Onboarding

- Before Godsgate becomes an open access repository, add a Hermes-style onboarding process for first-time users.
- The onboarding should feel like a guided research assistant, not a pile of commands: ask what the user is trying to study, identify the input type, explain which workflows are available, and recommend a truthful first run.
- Add an `onboard` or `doctor --onboarding` command that checks:
  - Python version and package install.
  - local configuration files.
  - Hermes bridge availability.
  - optional Galaxy configuration.
  - available credentials without printing secrets.
  - writable output/archive directories.
  - whether heavyweight optional executors are disabled, configured, or unavailable.
- Provide safe starter workflows:
  - literature-only research paper.
  - sequence annotation demo.
  - small local protein workflow.
  - RNA-seq/count-matrix dry run.
  - imaging input dry run.
- Include sample data or small fixtures that run quickly and prove the system works without GPU, commercial APIs, or private datasets.
- Make onboarding explicitly teach Godsgate's truth model:
  - literature synthesis is not fresh computation.
  - placeholder-dominated evidence is not a final manuscript.
  - model predictions are computational/theoretical evidence.
  - clinical, diagnostic, therapeutic, and commercial-use claims require extra gates.
- Generate a first-run report that tells the user what is ready, what is missing, and what kind of scientific claims Godsgate can responsibly make on their machine.
- Add documentation for common paths:
  - "I only want a research brief."
  - "I have a protein sequence."
  - "I have RNA-seq counts."
  - "I have images."
  - "I want to connect Galaxy."
  - "I want to enable optional AI biology executors."
- Add tests that keep onboarding honest: no success state unless required checks actually pass, and no workflow should imply unsupported computation.

## Cross-Cutting Guardrails

- Heavy ML stacks must remain optional, containerized, or API-backed.
- Default install should stay lightweight.
- Every executor must fail closed when credentials, model access, databases, GPU, Docker, or required inputs are missing.
- Every manuscript section using model evidence must state whether evidence is computational, theoretical, literature-backed, experimentally validated, or unvalidated.
- Clinical, diagnostic, therapeutic, or commercial-use claims require explicit validation and licensing review gates.
