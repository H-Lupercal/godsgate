# Godsgate Bioinformatics Pipeline Blockers Report

Generated: 2026-06-14

Repository: `/home/neil/VSproj/godsgate`

Report scope: exhaustive review of reasons Godsgate may fail to conduct a real bioinformatics pipeline, based on the current working tree, recent run artifacts, configuration, and execution code paths.

Secret handling: configuration files were inspected, but no API key or environment secret value is copied into this report.

## Executive Summary

Godsgate is not failing for only one reason. The current system has several honest execution gates, and the most important current blocker is that Godsgate can route a request into a bioinformatics branch but cannot bind that branch to a trusted, executable analysis backend unless the required inputs, trusted workflow, capability metadata, network access, and execution policy all line up.

The latest forced pipeline run did reach the bioinformatics execution path. It did not silently become literature. It routed as `nonsequence_pipeline_bulk_rnaseq` and then blocked because no trusted Galaxy workflow or supported Galaxy single-tool plan could be safely bound.

The broad failure class has these major causes:

1. Intent or runtime options can suppress pipeline execution before it starts.
2. Required study inputs may be missing, ambiguous, or not mapped into a contract.
3. The requested analysis subtype may not have a first-class execution branch.
4. Galaxy workflows are not trusted/configured in the current registry.
5. Galaxy discovery/capability lookup can fail because of network/API/server issues.
6. The capability planner supports only a narrow single-tool fallback surface.
7. Hermes may be unavailable for paper/manuscript workflows.
8. Local scientific databases may be smoke-test databases, not publication-grade databases.
9. Evidence/readiness gates may correctly block downstream claims even after partial execution.
10. Prior artifacts can look like a manuscript/report even when execution was blocked, which creates user-facing confusion.

## Current Bottom Line

Godsgate can identify that a bioinformatics pipeline is needed and can enter the pipeline path. In the latest concrete test, it could not execute the pipeline because the execution backend was not trusted and bound.

Most precise status:

`CAN_ROUTE_TO_PIPELINE_BUT_BLOCKED_BEFORE_REAL_GALAXY_EXECUTION`

This means:

- The prompt/runtime did request a pipeline.
- Godsgate recognized the request as a pipeline-capable bulk RNA-seq style analysis.
- No Galaxy jobs were submitted.
- No DE/QC/enrichment result was produced by Godsgate.
- The block was intentional and came from safety/execution-contract checks.

## Key Evidence From The Latest Forced Pipeline Run

Latest inspected output directory:

`/home/neil/VSproj/godsgate/outputs/execute-a-real-bulk-rna-seq-bioinformatics-pipel-20260614T001147Z`

The run was launched with explicit pipeline-forcing runtime options:

- `--agent hermes`
- `--pipeline-mode always`
- `--work-mode pipeline_only`
- `--research-mode never`
- `--primary-output analysis_run`
- count/sample inputs under `/tmp/godsgate-bioinformatics-inputs`

The run entered the pipeline path:

- `analysis/pipeline_state.json`
  - `skipped: false`
  - `branch: nonsequence_pipeline_bulk_rnaseq`
  - `route: galaxy_pipeline`
  - `analysis_subtype: bulk_rnaseq_count_matrix`
  - `execution_contract_status: not_executable`
  - `violated_execution_contracts: ["bulk_rnaseq_count_matrix"]`

The exact blocker was:

`No trusted workflow or supported single-tool Galaxy capability could be bound safely.`

The execution summary agreed:

- `analysis/execution_summary.json`
  - `execution_mode: blocked`
  - `needs_pipeline: true`
  - `executable: false`
  - `result_mode: validation_blocked`
  - `blocking_issues` included `pipeline_blocked_missing_prerequisites`

Galaxy did not run:

- `analysis/galaxy_jobs.json`
  - `[]`

Workflow discovery/configuration did not produce a runnable trusted workflow:

- `analysis/galaxy_workflows/selected_workflow.json`
  - `selection_mode: fallback_configured_mapping`
  - `selected_workflow_id: ""`
  - `fallback_reason: workflow_discovery_failed:Galaxy request failed: [Errno -2] Name or service not known`
  - `input_bindings: {}`
  - `output_bindings: {}`

- `analysis/galaxy_workflows/candidates.json`
  - `count: 0`

- `analysis/galaxy_workflows/registry_validation.json`
  - `ok: false`
  - `entry_count: 0`
  - `error: Galaxy request failed: [Errno -2] Name or service not known`

Capability planning did not produce a viable fallback:

- `analysis/galaxy_capabilities/selected_plan.json`
  - `execution_kind: blocked`
  - `blocking_issues: ["no_viable_capability"]`
  - workflow plan reason: `No workflow candidate had complete safe bindings.`

- `analysis/galaxy_capabilities/candidates.json`
  - `count: 0`

The CLI registry view also showed no trusted workflows:

```json
{
  "server_name": "base",
  "registry_path": "configs/galaxy_workflows.toml",
  "entries": [],
  "legacy_entries": []
}
```

## Evidence From Current Configuration

### Galaxy Workflow Registry Is Empty

`configs/galaxy_workflows.toml` contains only a registry header and commented guidance. It has no active trusted workflow entries.

Relevant file:

- `configs/galaxy_workflows.toml:1`
- `configs/galaxy_workflows.toml:4`

This means there is no durable local declaration saying:

- this Galaxy workflow ID is trusted;
- this workflow is allowed for a given analysis subtype;
- these input roles map to these workflow inputs;
- these output roles map to these workflow outputs;
- this workflow has been reviewed or promoted.

### Legacy Workflow Mappings Are Blank In The Example

`configs/system.example.toml` contains workflow mapping keys, but the example values are blank.

Blank workflow IDs are treated as placeholders, not trusted executable workflows.

### Galaxy API Key Is Configured But Not Sufficient

The local config contains a Galaxy API key value. This report intentionally does not copy it.

Having an API key is not enough to execute a workflow. The current run still failed because discovery/capability lookup did not produce a trusted workflow or a safe single-tool execution plan.

Required additional conditions include:

- reachable Galaxy server;
- usable Galaxy API session;
- discoverable workflow or tool catalog;
- trusted workflow registry entry or supported single-tool template;
- complete input bindings;
- complete output bindings;
- passing review/trust policy.

### Seed Fallback Is Disabled

The current config has `seed_fallback = false`.

This is generally good for honesty because it prevents fake seed evidence from being accepted as real analysis. It also means Godsgate must have real data/backend access when a pipeline is required.

## Code Path Evidence

### Intent Inference Can Allow Or Suppress Pipelines

File: `bioagent/research/execution.py`

Important current behavior:

- Explicit `work_mode` wins.
- `research_mode=never` forces `pipeline_only`.
- `pipeline_mode=never` forces `research_only`.
- `pipeline_mode=always` forces `research_and_pipeline`.
- Concrete computational inputs force `research_and_pipeline`.
- Mixed workflow/execution terms plus literature/review terms force `research_and_pipeline`.
- Pure literature/review prompts remain `research_only`.

Relevant code:

- `bioagent/research/execution.py:77`
- `bioagent/research/execution.py:81`
- `bioagent/research/execution.py:83`
- `bioagent/research/execution.py:85`
- `bioagent/research/execution.py:87`

Current interpretation: the earlier mixed-prompt over-trigger has been addressed in the working tree, but historical runs may still show the old behavior.

### Executor Skips Or Blocks Before Running Galaxy

File: `bioagent/workflow/executor.py`

Important behavior:

- If the intent profile says `needs_pipeline` is false, the executor writes a skipped pipeline state and does not run analysis.
- If execution mode is blocked, it writes a blocked pipeline state.
- If the branch is a nonsequence pipeline, it attempts the nonsequence pipeline path.

Relevant code:

- `bioagent/workflow/executor.py:1039`
- `bioagent/workflow/executor.py:1040`
- `bioagent/workflow/executor.py:1050`
- `bioagent/workflow/executor.py:1058`
- `bioagent/workflow/executor.py:1095`

Current interpretation: a pipeline can be stopped before Galaxy for valid contract reasons.

### Galaxy Execution Requires A Trusted Workflow Or Safe Capability Plan

File: `bioagent/controller.py`

Important behavior:

- Workflow discovery is attempted.
- Registry entries are loaded and validated.
- Workflow candidates are selected.
- Capability discovery is attempted.
- A Galaxy execution plan is built.
- Review-required plans do not auto-run.
- Non-eligible plans write blocking artifacts and raise a Galaxy integration error.
- Only auto-run-eligible plans reach Galaxy submission.

Relevant code:

- `bioagent/controller.py:471`
- `bioagent/controller.py:509`
- `bioagent/controller.py:538`
- `bioagent/controller.py:555`
- `bioagent/controller.py:578`
- `bioagent/controller.py:606`

Current interpretation: Godsgate is intentionally conservative. It will not submit arbitrary or untrusted Galaxy actions merely because a user asked for a pipeline.

### Capability Planner Has A Narrow Single-Tool Fallback

File: `bioagent/galaxy_capabilities/planner.py`

Important behavior:

- The supported single-tool template surface is currently limited to `bulk_rnaseq_count_matrix` with `deseq2`.
- Unsupported analysis subtypes block unless a workflow plan can run or review.
- Bulk RNA-seq can auto-run only if a safe workflow plan exists or a supported DESeq2 tool candidate is discoverable and bindable.
- If neither trusted workflow nor supported tool plan is available, the planner blocks.

Relevant code:

- `bioagent/galaxy_capabilities/planner.py:8`
- `bioagent/galaxy_capabilities/planner.py:20`
- `bioagent/galaxy_capabilities/planner.py:30`
- `bioagent/galaxy_capabilities/planner.py:44`
- `bioagent/galaxy_capabilities/planner.py:46`
- `bioagent/galaxy_capabilities/planner.py:74`
- `bioagent/galaxy_capabilities/planner.py:110`
- `bioagent/galaxy_capabilities/planner.py:141`

Current interpretation: even a valid bulk RNA-seq input pair can block if Galaxy workflow/tool discovery does not return a bindable DESeq2 plan.

### Workflow Registry Requires Trust

File: `bioagent/galaxy_workflows/registry.py`

Important behavior:

- Valid statuses are `trusted`, `candidate`, and `disabled`.
- A registry entry is trusted only when status is `trusted` and the workflow ID is non-placeholder.
- Candidate entries do not auto-run unless promoted or included by an explicit review flow.
- Legacy mappings only become usable when they contain non-placeholder workflow IDs.

Relevant code:

- `bioagent/galaxy_workflows/registry.py:8`
- `bioagent/galaxy_workflows/registry.py:49`
- `bioagent/galaxy_workflows/registry.py:121`
- `bioagent/galaxy_workflows/registry.py:140`
- `bioagent/galaxy_workflows/registry.py:197`

Current interpretation: the current registry does not give Godsgate a trusted executable workflow.

### Pipeline Contracts Require Specific Inputs

File: `bioagent/pipeline/galaxy_contracts.py`

Important behavior:

- `bulk_rnaseq_count_matrix` requires a count matrix and sample sheet.
- Generic Galaxy requires explicit Galaxy input role mappings.
- A contract can load only when required input roles are present and paths exist.

Relevant code:

- `bioagent/pipeline/galaxy_contracts.py:13`
- `bioagent/pipeline/galaxy_contracts.py:69`
- `bioagent/pipeline/galaxy_contracts.py:85`

Current interpretation: a prompt alone is not enough. The system must have accessible files and role mappings.

## Exhaustive Blocker Categories

### 1. Runtime Mode Suppresses Pipeline Execution

A pipeline will not execute if runtime options say the work is research-only.

Known suppressors:

- `work_mode=research_only`
- `pipeline_mode=never`
- pure literature/review/survey prompt classification
- paper/manuscript-first flow with no computational inputs
- old mixed-prompt bug in historical runs where "literature" could dominate "workflow/pipeline"

Symptoms:

- `needs_pipeline: false`
- `pipeline_state.skipped: true`
- `analysis/galaxy_jobs.json: []`
- artifacts contain manuscript/review output but no execution artifacts

Important nuance: in the current working tree, mixed workflow plus literature prompts should route to `research_and_pipeline`, not `research_only`. Historical archives created before the fix can still show the old failure mode.

### 2. Launch Provenance Was Missing In Historical Archives

Older artifacts did not always preserve the exact launch command, argv, cwd, config path, workflow path, agent, and runtime options.

Consequence:

- When an old run shows `work_mode=research_only` or `pipeline_mode=never`, it may be impossible to prove whether the user requested that mode, a launcher injected it, a default produced it, or inference selected it.

Current status:

- The working tree now includes launch provenance changes so future archives can record the source of runtime options.

Remaining risk:

- Historical reports can identify the mechanical reason execution did not happen, but cannot always prove who or what supplied the decisive runtime option.

### 3. Missing Study-Specific Inputs

Many bioinformatics pipelines require actual data files, not only a scientific question.

Common missing inputs:

- count matrix;
- sample sheet;
- raw reads;
- assemblies;
- variant call files;
- methylation calls;
- genotype matrix;
- phenotype table;
- accession list;
- organism/taxon;
- contrasts;
- condition labels;
- replicate labels;
- batch/covariate definitions.

For bulk RNA-seq count matrix analysis specifically, Godsgate needs:

- count matrix path;
- sample sheet path;
- matching sample identifiers;
- valid condition column;
- valid contrast, for example drought versus control.

Without those, a real DE/QC/enrichment run cannot be truthfully executed.

### 4. Inputs Exist But Are Not Bound To Contract Roles

Even when files exist, Godsgate must know what each file means.

Examples:

- A TSV could be counts, metadata, annotation, or results.
- A FASTA could be genome, transcriptome, protein set, or query sequence.
- A CSV could be phenotype data, sample metadata, or already summarized statistics.

Failure mode:

- files are accessible;
- execution contract still fails;
- no workflow is run because required roles are missing.

For generic Galaxy workflows, explicit `role=path` style mappings are required so Godsgate can bind local files to Galaxy workflow inputs.

### 5. Sample Or Contrast Validation Fails

Bioinformatics execution should block if the data do not support the requested contrast.

Potential failures:

- sample IDs in sample sheet do not match count matrix columns;
- condition labels do not match requested contrast labels;
- no replicates per group;
- duplicate sample IDs;
- missing values in condition column;
- non-integer count data where integer counts are required;
- malformed delimiter or header;
- compressed file unsupported by the selected tool;
- empty rows or zero-count-only matrices;
- conflicting batch/covariate names.

Godsgate should block these rather than producing misleading results.

### 6. Analysis Subtype Is Not Implemented As A First-Class Pipeline

Godsgate can discuss many biological workflows, but that is not the same as executing all of them.

Currently risky or underimplemented as first-class execution branches:

- haplotype-resolved pangenome assembly;
- structural variant calling;
- methylome analysis;
- GWAS/QTL analysis;
- panomics multi-layer integration;
- climate-adaptation ML prediction;
- orphan-crop reference construction;
- field phenotype modeling;
- allele-specific methylation/expression;
- pangenome graph construction;
- read-backed haplotype phasing;
- variant effect prediction across orphan crop genomes.

For those topics, Godsgate may be able to create a literature-grounded workflow design. That is not the same as running the underlying computational biology.

### 7. Galaxy Workflow Registry Has No Trusted Entries

The current `configs/galaxy_workflows.toml` has no active trusted workflow entries.

Consequences:

- no reviewed workflow ID;
- no workflow-specific input mapping;
- no workflow-specific output mapping;
- no local trust decision;
- no auto-run path through a trusted workflow.

This is the single most concrete current Galaxy blocker.

### 8. Blank Or Placeholder Workflow IDs Are Ignored

Legacy workflow mappings with blank IDs or placeholder values do not become trusted execution targets.

This prevents accidental execution of a placeholder workflow, which is correct for safety. It also means the system needs real workflow IDs before it can run.

### 9. Galaxy Discovery Failed

The latest inspected run recorded:

`Galaxy request failed: [Errno -2] Name or service not known`

This indicates DNS/network/server reachability failure in that context.

Consequences:

- no remote workflow catalog;
- no remote tool catalog;
- no candidate workflows;
- no DESeq2 tool candidate;
- no executable Galaxy plan.

### 10. Galaxy API Key Alone Does Not Make A Pipeline Runnable

A configured API key is necessary for private Galaxy access, but not sufficient.

Godsgate still needs:

- server reachability;
- valid API auth;
- user permission to run workflows/tools;
- installed workflow/tool availability;
- matching datatype support;
- complete input bindings;
- output collection mapping;
- trust/review approval.

If any of these fail, no real Galaxy execution should occur.

### 11. Untrusted Galaxy Workflows Require Review

Godsgate distinguishes trusted workflows from candidate/untrusted workflows.

Potential block:

- workflow exists on Galaxy;
- workflow appears relevant;
- but it is not in the trusted local registry;
- review policy requires human promotion;
- Godsgate writes review artifacts instead of running it.

This is expected behavior for safety and reproducibility.

### 12. Workflow Candidate Lacks Complete Bindings

Even a trusted workflow cannot be run safely if Godsgate cannot bind inputs and outputs.

Potential missing bindings:

- count matrix input;
- sample sheet input;
- contrast parameter;
- organism annotation parameter;
- output count table;
- output DE table;
- QC report;
- plots;
- logs;
- collection outputs.

If bindings are incomplete, Godsgate should block or require review.

### 13. Workflow Candidate Metadata Is Too Weak

Workflow selection depends on metadata quality.

Potential failures:

- workflow name does not match analysis subtype;
- workflow tags are missing;
- workflow input labels are generic;
- output names cannot be inferred;
- subtype confidence is low;
- workflow is not runnable;
- owner/source is not trusted;
- imported workflow lacks verification.

This produces review-required or blocked execution.

### 14. Single-Tool Galaxy Fallback Is Narrow

The current single-tool fallback surface is very small.

Known supported template:

- `bulk_rnaseq_count_matrix` with DESeq2.

Not generally covered by the current single-tool fallback:

- pangenome graph construction;
- SV calling;
- methylation analysis;
- GWAS;
- ML training;
- enrichment pipelines beyond what is explicitly implemented;
- multi-step RNA-seq from raw reads;
- variant calling from FASTQ/BAM;
- assembly and annotation pipelines.

So even when Galaxy has relevant tools, Godsgate may not auto-run them unless a trusted workflow exists.

### 15. DESeq2 Fallback Requires Discoverable Tool Metadata

For the bulk RNA-seq fallback, Godsgate must discover a Galaxy DESeq2-like tool and infer bindable inputs.

Potential failures:

- Galaxy tool catalog unreachable;
- DESeq2 not installed on the target Galaxy;
- tool ID/name not recognized;
- count matrix input field not inferable;
- sample sheet input field not inferable;
- contrast/condition fields not inferable;
- required output fields not inferable.

The latest run had zero capability candidates, so the fallback could not be used.

### 16. Network Restrictions Block Remote Services

The current execution environment has restricted network access. Recent run artifacts also recorded DNS failure for Galaxy.

Services affected:

- Galaxy;
- NCBI;
- Europe PMC;
- Semantic Scholar;
- Crossref;
- remote BLAST;
- public dataset downloads;
- workflow imports;
- package/tool metadata endpoints.

Network failure can turn a valid pipeline request into:

- discovery failure;
- no candidate workflows;
- no candidate tools;
- no public data staging;
- placeholder-dominated literature evidence;
- blocked execution.

### 17. Hermes May Be Down

Hermes is expected at:

`http://127.0.0.1:8000`

Prior doctor output showed Hermes inference failing at that endpoint.

Impact:

- paper/manuscript-producing workflows may fail or degrade;
- intent classification may lose model-backed behavior;
- validation/report synthesis may be blocked or fallback-driven;
- pipeline-only deterministic paths can still classify some work, but full research-paper workflows rely more heavily on Hermes.

Hermes being down is not the direct blocker in the latest forced pipeline run. The direct blocker there was Galaxy trust/capability binding.

### 18. Local BLAST Databases Are Smoke Databases

Doctor output previously showed local `nt` and `nr` as seed/smoke databases:

- `nt`: 1 sequence, 39 bases;
- `nr`: 1 sequence, 11 residues;
- `looks_like_smoke_test: true`;
- `publication_ready: false`.

Impact:

- sequence searches can technically run against smoke data;
- results are not scientifically meaningful;
- publication-grade novelty/homology claims should block unless real local databases or successful remote BLAST are available.

### 19. Local Tools May Exist But Still Be Insufficient

Presence of binaries is not enough.

Potential blockers:

- missing database files;
- stale database indexes;
- incompatible database format;
- missing HMM libraries;
- missing organism annotation resources;
- missing reference genome;
- missing GTF/GFF;
- missing aligner index;
- missing variant annotation cache;
- missing conda/container environment;
- incompatible CLI versions;
- unsupported input compression.

Godsgate must verify both tool presence and scientific resource adequacy.

### 20. Generated Code Is Not An Approved Pipeline Substitute

The repo config has code generation disabled for execution-style fallback.

This is appropriate for safety, but it means Godsgate cannot simply generate an ad-hoc Python/R pipeline and present it as an official Godsgate pipeline unless that mode is explicitly implemented, reviewed, and allowed.

Impact:

- local scripted fallback may be possible as a manual assistant action;
- it is not automatically equivalent to a Godsgate-validated pipeline;
- Godsgate may correctly block rather than inventing an untrusted analysis path.

### 21. Public Dataset Acquisition Is Not Automatic For Vague Requests

Broad requests such as "run orphan crop drought pangenomics" do not identify a concrete dataset.

Potential missing acquisition details:

- project accession;
- sample accession list;
- organism;
- tissue;
- condition;
- read layout;
- platform;
- reference genome;
- phenotype source;
- accession permission/license;
- expected file format;
- download endpoint.

Without these, Godsgate should not guess a dataset and claim to have analyzed the user's intended study.

### 22. Dataset Size And Runtime Constraints Can Block Real Pipelines

Some real bioinformatics pipelines are large.

Potential runtime blockers:

- very large FASTQ/BAM files;
- multi-sample alignment;
- pangenome graph construction;
- SV calling;
- methylome alignment;
- GPU/CPU/RAM requirements;
- local disk constraints;
- Galaxy quota limits;
- long queue times;
- remote job timeout;
- upload limits.

Godsgate needs explicit handling for these constraints before it can truthfully execute large workflows.

### 23. Analysis Outputs May Not Be Collected Or Parsed

Even if Galaxy submits a job, the final Godsgate result requires output capture.

Potential failures:

- Galaxy job fails;
- outputs are collections not files;
- output names do not match bindings;
- datatypes are unexpected;
- history permissions block download;
- job remains queued/running;
- output parser cannot parse result;
- logs are missing;
- QC metrics are absent.

If output collection fails, Godsgate should not present conclusions as computed results.

### 24. Validation Can Block A Completed Or Partial Pipeline

Bioinformatics execution and publication readiness are separate.

Even after a pipeline runs, validation can fail for:

- unsupported claims;
- missing citations;
- incomplete methods;
- insufficient evidence;
- placeholder-dominated evidence;
- off-topic evidence;
- missing provenance;
- missing tool versions;
- missing parameters;
- missing quality metrics;
- no biological signal.

This means a pipeline may execute but the final "paper" may still be rejected.

### 25. Literature Evidence Failures Are Separate From Pipeline Failures

Prior orphan-crop runs were affected by literature/evidence issues such as:

- placeholder-dominated evidence;
- missing source topic facets;
- incomplete relevant evidence;
- off-topic database hits.

These explain why a manuscript was not submission-ready. They do not by themselves explain why Galaxy did not execute.

For pipeline execution, the more direct blockers are runtime mode, missing inputs, unsupported branch, and backend trust/capability failure.

### 26. Database Router Misrouting Was A Historical Risk

Earlier routing could send broad natural-language panomics questions toward Pfam/CDD/PROSITE-style domain evidence.

Current working tree changes add a broad-question guard so long natural-language workflow/literature prompts classify as paper evidence collection rather than targeted domain annotation.

Impact:

- This fix reduces irrelevant domain-connector routing.
- It does not create a pangenomics/SV/methylome/GWAS execution pipeline.

### 27. Panomics Requires More Than A Literature-Aware Prompt

The orphan-crop question asked for haplotype-resolved pangenomics, structural variants, epigenetics, machine learning, and climate traits.

A real computational run would require several data layers:

- assemblies or long reads;
- short reads or HiFi/ONT reads;
- methylation data;
- RNA-seq data;
- genotype/variant data;
- phenotype trials;
- environmental covariates;
- accession metadata;
- reference/pangenome resources;
- ML feature matrix;
- train/test split;
- validation design.

Godsgate currently does not have a dedicated execution system that can discover, stage, run, validate, and integrate all of those layers from a broad prompt.

### 28. Analysis Branch May Be Nonsequence But Still Galaxy-Only

The latest forced run went to:

`nonsequence_pipeline_bulk_rnaseq`

That branch then routed to Galaxy.

If Galaxy is unavailable or untrusted, there is no automatic local execution fallback in the official Godsgate path.

Impact:

- pipeline branch exists;
- local inputs can exist;
- execution still blocks because backend binding fails.

### 29. Smoke Tests Are Not Real Scientific Pipelines

Several previous attempts were described as smoke tests.

Smoke tests are useful to prove routing and artifact writing. They do not prove:

- real dataset acquisition;
- real workflow trust;
- real Galaxy execution;
- real QC;
- real statistical analysis;
- real biological conclusion.

A smoke test should never be presented as a successful bioinformatics pipeline.

### 30. Report-Like Artifacts Can Be Misleading After A Block

Godsgate may write reports, manuscripts, validation JSON, blocked reports, or supplemental reviews even when execution did not occur.

This is useful for provenance, but it can confuse users if the distinction is not prominent.

Reliable indicators of actual execution:

- non-empty `analysis/galaxy_jobs.json`;
- execution summary says `execution_mode` is not `blocked` or `skipped`;
- pipeline state says `skipped: false` and executable path completed;
- output files contain computed results, not only placeholders or explanations;
- tool/workflow versions and parameters are recorded;
- job IDs and histories are recorded;
- QC/DE/enrichment or other expected outputs exist.

In the latest forced run, these indicators were absent.

## Prior Orphan-Crop Run Interpretation

The earlier orphan-crop panomics workflow archive did not execute a bioinformatics pipeline.

Known mechanical findings from prior inspection:

- effective runtime had research/paper behavior rather than executable pipeline behavior;
- intent contract did not require execution;
- pipeline state was skipped;
- Galaxy jobs were empty;
- final deliverable was a literature-grounded workflow/report, not a computational result.

Important correction:

The old report mechanics were right about what happened inside the run, but older archives lacked enough launch provenance to prove whether the decisive runtime options came from the user, launcher, defaults, or inference.

Current working tree changes address that future ambiguity by preserving launch context.

## What Is Not The Main Current Problem

### It Is Not Only A Prompt Problem

A better prompt can force Godsgate into a pipeline branch, as the latest run showed.

But a prompt cannot supply:

- trusted workflow IDs;
- Galaxy reachability;
- tool metadata;
- complete data files;
- output mappings;
- reviewed execution permission.

### It Is Not Only A Galaxy API Key Problem

The local config has a Galaxy API key configured. The run still blocked because no trusted workflow or supported capability could be bound.

### It Is Not Only A Literature Connector Problem

Literature connector hardening helps evidence quality. It does not make Galaxy workflows trusted or create missing computational branches.

### It Is Not Only A Default Boolean Problem

Defaults can suppress or steer execution, especially historically. But the latest explicit pipeline-only run still blocked after routing correctly. That proves the active problem includes backend trust/capability binding, not just default flags.

## Root Cause Tree

### Root Cause A: No Trusted Galaxy Execution Target

Evidence:

- empty workflow registry;
- no legacy trusted entries;
- no candidates;
- selected workflow ID empty;
- no Galaxy jobs.

Effect:

- Godsgate cannot safely run the intended Galaxy workflow.

### Root Cause B: Galaxy Discovery/Capability Lookup Failed

Evidence:

- `Galaxy request failed: [Errno -2] Name or service not known`;
- candidates count zero;
- registry validation not OK.

Effect:

- Godsgate cannot discover workflows or DESeq2 capability metadata.

### Root Cause C: Capability Planner Has Limited Fallback

Evidence:

- single-tool template support is limited to DESeq2 for bulk RNA-seq count matrix.

Effect:

- most bioinformatics requests require a trusted workflow or a newly implemented branch.

### Root Cause D: Broad Scientific Questions Lack Concrete Inputs

Evidence:

- prior orphan-crop requests did not include real crop-specific matrices, assemblies, variants, methylomes, or phenotype tables.

Effect:

- Godsgate can design a workflow but cannot run a study-specific analysis.

### Root Cause E: Historical Intent Routing Could Downgrade Mixed Prompts

Evidence:

- prior reports showed research-only behavior and no launch provenance.

Effect:

- some old mixed workflow/literature prompts could be treated as literature/review rather than executable analysis.

Current status:

- fixed or improved in current working tree, but old archives remain affected.

## What Would Be Required For A Real Successful Pipeline

For a bulk RNA-seq count matrix pipeline, all of the following should be true:

1. Runtime mode requires pipeline execution.
2. Count matrix path exists.
3. Sample sheet path exists.
4. Sample IDs match across both files.
5. Condition/contrast is valid.
6. Analysis subtype is `bulk_rnaseq_count_matrix`.
7. Galaxy server is reachable.
8. Galaxy API auth works.
9. A trusted workflow exists in `configs/galaxy_workflows.toml`, or a DESeq2 single-tool plan is discoverable.
10. Input bindings are complete.
11. Output bindings are complete.
12. Review policy allows auto-run.
13. Galaxy job submits.
14. Galaxy job completes.
15. Outputs download.
16. Outputs parse into expected artifacts.
17. Validation confirms the report distinguishes computed results from any literature synthesis.

For orphan-crop panomics, the required list is much larger:

1. Define species/accessions.
2. Provide or fetch assemblies/reads.
3. Provide reference genome or pangenome resource.
4. Define SV calling workflow.
5. Provide methylome data and methylation workflow.
6. Provide genotype/phenotype/environment data.
7. Define phenotype model and covariates.
8. Define ML target, features, train/test strategy, and metrics.
9. Provide trusted workflows or local executors for each layer.
10. Validate all outputs and integration logic.

Godsgate does not currently appear to have that full panomics execution system implemented.

## Recommendations

### Immediate Fixes

1. Populate `configs/galaxy_workflows.toml` with at least one trusted, reviewed workflow for `bulk_rnaseq_count_matrix`.
2. Add a doctor check that explicitly fails or warns when no trusted Galaxy workflows are configured.
3. Add a doctor check that tests Galaxy workflow/tool discovery using the configured server and reports DNS/auth/tool-catalog status separately.
4. Add a first-class local bulk RNA-seq executor or reviewed fallback so a small count matrix can run without Galaxy trust bootstrap.
5. Make blocked pipeline outputs visually and structurally impossible to confuse with successful analysis outputs.

### Near-Term Fixes

1. Add an official review/promote command path for Galaxy workflow candidates.
2. Add tests that assert pipeline-forced bulk RNA-seq either executes or gives a single precise trusted-workflow/capability blocker.
3. Add explicit run status values such as `PIPELINE_EXECUTED`, `PIPELINE_BLOCKED`, `PIPELINE_SKIPPED`, and `LITERATURE_ONLY`.
4. Add execution-contract docs showing exactly which files/roles each pipeline subtype requires.
5. Add a "realness" check for smoke databases and smoke fixtures.

### Larger Product Fixes

1. Implement dedicated execution branches for panomics, SV, methylome, GWAS/QTL, and ML workflows.
2. Add public dataset acquisition workflows with accession-based staging and audit trails.
3. Add containerized/local execution backends for common workflows so Galaxy is not the only path.
4. Add provenance-first reporting where every conclusion is tagged as computed, retrieved, inferred, or placeholder.
5. Add explicit user approval states for expensive or long-running pipelines.

## Minimal Proof Criteria For Future Success

A future claim that Godsgate conducted a bioinformatics pipeline should include:

- exact launch context;
- input file checksums;
- execution contract;
- backend selected;
- trusted workflow ID or local executor version;
- job IDs or local command log;
- tool versions;
- parameters;
- non-empty output artifacts;
- QC metrics;
- result tables;
- validation status;
- clear separation between computed results and literature interpretation.

If `analysis/galaxy_jobs.json` is empty and there is no local executor command log, the run should not be described as having executed a real bioinformatics pipeline.

## Final Determination

Godsgate's current inability to conduct the requested bioinformatics pipeline is best explained by a combination of:

1. no trusted Galaxy workflow registry entries;
2. failed Galaxy discovery/capability lookup in the inspected run;
3. narrow single-tool fallback support;
4. missing or insufficient concrete biological inputs for broad panomics questions;
5. historical intent-routing/default ambiguity in older archives;
6. limited first-class execution branches for advanced panomics analyses.

The latest forced run proves the system can now route into a pipeline branch. It also proves the current execution backend is not yet ready to run a real Galaxy bioinformatics workflow without trusted workflow configuration or a supported local fallback.
