# Orphan Crop Panomics Pipeline Failure Report

Date: 2026-06-13

## Executive Summary

The orphan-crop panomics run did not execute a bioinformatics pipeline. It executed a Hermes-backed Godsgate research-paper workflow and produced a literature/workflow synthesis package. If the expected outcome was a real bioinformatics run, this run should be classified as a failure.

The direct cause was not Hermes availability, Galaxy availability, filesystem permissions, or a crashed tool. The direct cause was that the effective runtime options and intent contract disabled pipeline execution:

- `pipeline_mode: "never"`
- `work_mode: "research_only"`
- `should_execute_pipeline: false`
- `needs_pipeline: false`
- `executable: false`
- `pipeline_state.skipped: true`
- `galaxy_jobs: []`

The deeper issue is split in two. Mechanically, the archive proves Godsgate obeyed effective runtime options and intent metadata that said "research only." Product-wise, the archive did not preserve the launch command, so it cannot prove whether those options came from the user, an interactive answer, a wrapper, or a launcher default. Without that provenance, "silent failure" is a risk hypothesis rather than a proven fact.

## Scope

This report covers the archived run:

`/home/neil/godsgate_results/orphan-crop-panomics-workflow`

It explains:

- what happened;
- which files prove it;
- which code/config files control the decision;
- why no bioinformatics pipeline executed;
- every plausible contributing reason found in the archive and repo;
- what was not the cause;
- what would have been required for a real pipeline run.

## User Question That Was Run

From:

`/home/neil/godsgate_results/orphan-crop-panomics-workflow/question.txt`

Question:

> How can a haplotype-resolved pan-genomics and multi-omics bioinformatics workflow be designed to identify, prioritize, and predict the contributions of structural variants, presence/absence variation, copy-number variation, transposable-element insertions, allele-specific methylation, chromatin regulation, and stress-responsive haplotypes to climate-adaptive traits in orphan crops, including drought, heat, salinity, flowering-time plasticity, root architecture, yield stability, and resilience under field conditions; and what evidence from public literature, crop databases, pangenome studies, methylome/epigenome studies, GWAS/QTL analyses, transcriptomics, and machine-learning models supports each proposed mechanism, candidate locus class, validation strategy, and breeding application?

This is bioinformatics-themed, but it is phrased as a workflow-design and evidence-synthesis question. It asks "How can a workflow be designed" and "what evidence from public literature... supports..." rather than "run this dataset", "execute this workflow", or "analyze these files."

## Final Classification

Observed outcome:

`FAIL` for "conduct a bioinformatics run."

More specific status:

`LITERATURE_ONLY_WORKFLOW_SYNTHESIS`

Not a fresh computational biology result:

- no pangenome assembly;
- no structural-variant calling;
- no methylome or epigenome analysis;
- no GWAS/QTL run;
- no RNA-seq or transcriptomics run;
- no machine-learning model training or inference on crop datasets;
- no field phenotype analysis;
- no Galaxy job submission;
- no local BLAST/alignment/pangenome/SV/methylome/GWAS command execution for this question.

## Key Archived Evidence

### Runtime Options Disabled Execution

File:

`/home/neil/godsgate_results/orphan-crop-panomics-workflow/run_stdout.json`

Relevant values:

```json
{
  "pipeline_mode": "never",
  "research_mode": "always",
  "work_mode": "research_only",
  "primary_output": "paper",
  "context": null,
  "allow_code_generation": false,
  "auto": true
}
```

Interpretation:

- `pipeline_mode: "never"` directly disabled automatic computational routing.
- `work_mode: "research_only"` told Godsgate the run should focus on literature/evidence gathering.
- `primary_output: "paper"` favored manuscript generation over analysis execution.
- `context: null` means no organism, dataset, target accession, or analysis context was supplied.
- `allow_code_generation: false` prevented policy-gated generation/export of new analysis code by default.

Important nuance:

These values are the effective archived runtime options. A plain CLI parser default for `research-paper` uses `pipeline_mode: "auto"` and `work_mode: None`; therefore `pipeline_mode: "never"` and `work_mode: "research_only"` were introduced by the command, a wrapper, an interactive answer, or a launcher layer. The archive does not preserve the exact shell command that produced them.

Verdict update:

This is why launch provenance is required. The run may have obeyed supplied runtime options exactly; the archive cannot decide whether a launcher injected the no-pipeline settings or whether the user explicitly chose them.

### Hermes Intent Contract Said Not To Execute

File:

`/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/analysis/intent_contract.json`

Relevant values:

```json
{
  "paper_type": "feasibility_or_review_plan",
  "novelty_status": "review_only",
  "novelty_required": false,
  "should_execute_pipeline": false
}
```

The contract rationale says the request was a research-only design and evidence synthesis workflow, and that the supplied runtime options set `pipeline_mode` to `never` and `work_mode` to `research_only`.

Interpretation:

Hermes did not independently decide to run a pipeline. It classified the job as a review/feasibility plan and explicitly returned `should_execute_pipeline: false`.

### Execution Router Selected Literature-Only

File:

`/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/analysis/workflow_decisions.json`

Relevant values:

```json
{
  "execution_mode": "literature_only",
  "needs_pipeline": false,
  "route": "literature_only",
  "branch": "literature_only",
  "executable": false,
  "reason": "The run was limited to research/evidence gathering by user intent.",
  "routing_reason": "literature_review_request",
  "input_type": "generic_text",
  "analysis_subtype": "generic_galaxy_workflow",
  "scientific_goal": "general_genomics",
  "required_prerequisites": [],
  "pipeline_mode": "never",
  "research_mode": "always"
}
```

Interpretation:

The execution router did not merely fail to find a tool. It decided the request did not need a pipeline, because the run was in research-only mode and the pipeline mode was `never`.

### Pipeline Step Was Explicitly Skipped

File:

`/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/analysis/pipeline_state.json`

Relevant values:

```json
{
  "skipped": true,
  "reason": {
    "execution_mode": "literature_only",
    "needs_pipeline": false,
    "branch": "literature_only",
    "executable": false,
    "pipeline_mode": "never"
  }
}
```

Interpretation:

The pipeline step completed by writing a skipped state. It did not attempt a local or Galaxy-backed computational run.

### No Galaxy Jobs Were Created

File:

`/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/analysis/galaxy_jobs.json`

Contents:

```json
[]
```

Interpretation:

There was no Galaxy job submission. There were no job IDs, history IDs, workflow IDs, output manifests, downloaded Galaxy artifacts, or Galaxy result files.

### Provenance Log Shows The Skip

File:

`/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/provenance/tool_log.jsonl`

Relevant events:

- `intent_clarified`
- `research_plan_created`
- `online_literature_search_started`
- `online_database_search_started`
- `source_ranked`
- `evidence_extracted`
- `claim_extracted`
- `decide_if_pipeline_needed_started`
- `pipeline_skipped`
- `run_existing_pipeline_if_needed_started`
- `pipeline_skipped`
- `figure_created`
- `section_drafted`
- `paper_compiled`
- `supplement_generated`
- `package_completed`

Interpretation:

The workflow reached the pipeline-decision step and then intentionally skipped the pipeline branch.

### Research Plan Was A Paper Plan

File:

`/home/neil/godsgate_results/orphan-crop-panomics-workflow/run_stdout.json`

Relevant values:

```json
{
  "paper_type": "feasibility_or_review_plan",
  "required_evidence": [
    "literature_background",
    "citations",
    "pipeline_decision",
    "limitations"
  ],
  "expected_outputs": [
    "final paper",
    "evidence library",
    "figures and tables",
    "supplement",
    "validation report"
  ],
  "allow_code_generation": false
}
```

Interpretation:

The run was planned around manuscript artifacts, not computational output artifacts.

## Galaxy Environment Evidence

### Galaxy Was Reachable

File:

`/home/neil/godsgate_results/orphan-crop-panomics-workflow/doctor.json`

Relevant values:

- Galaxy API reachable at `https://usegalaxy.org`.
- Galaxy version reported as `26.1`.
- Workflow discovery available.

Interpretation:

Galaxy reachability was not the direct failure.

### But No Workflows Were Configured Or Visible

Files:

- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/doctor.json`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/environment/capability_status.json`

Relevant values:

```json
{
  "workflow_count": 0,
  "account_workflow_count": 0,
  "published_workflow_count": 0
}
```

Workflow mappings all showed:

```json
{
  "configured": false,
  "workflow_id": "",
  "selection_mode": "unconfigured"
}
```

Affected mappings:

- `biodiversity_assembly_annotation`
- `bulk_rnaseq_count_matrix`
- `generic_galaxy_workflow`
- `imaging_segmentation`
- `microbiology_taxonomy_table`
- `singlecell_count_matrix`

Interpretation:

Even if pipeline execution had been requested, the archived environment had no account-visible Galaxy workflows and no configured workflow IDs for supported dynamic workflow mappings. Dynamic workflow discovery was enabled, but it was deferred until execution, and execution was never requested.

## Evidence Quality Failure

The evidence-quality failure did not cause the pipeline skip. It explains why the generated literature artifact was not submission-ready.

Verdict update:

This section is historical for the archived run and stale relative to the current working tree. The archived evidence gate failed on `source_topic_facets_missing`, but current evidence-facet work removes that per-source facet flag as a hard veto. For this orphan-crop prompt, the current expected evidence-quality shape is `29` relevant resolved sources, `22` placeholders, and `placeholder_dominated: false`; any remaining off-topic/source-quality concerns should be assessed separately because the off-topic ratio is not currently a hard gate.

### Evidence Quality

File:

`/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/quality_checks/evidence_quality.json`

Relevant values:

```json
{
  "passed": false,
  "relevant_resolved_source_count": 29,
  "minimum_relevant_resolved_sources": 3,
  "covered_evidence_role_count": 6,
  "minimum_covered_evidence_roles": 2,
  "placeholder_dominated": false,
  "readiness_blockers": [
    "source_topic_facets_missing"
  ],
  "result_mode": "incomplete_relevant_evidence"
}
```

Historical interpretation:

There were enough resolved sources numerically, and the evidence was not placeholder-dominated by the final boolean. In the archived code path, many sources failed topic-facet checks, so the evidence gate still failed. In the current working tree, that exact facet veto should no longer be treated as the deterministic blocker.

### Submission Readiness

File:

`/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/quality_checks/submission_readiness.json`

Relevant values:

```json
{
  "submission_ready": false,
  "blocking_checks": [
    "resolved_evidence_present",
    "claims_supported",
    "style_within_range"
  ],
  "blocking_reasons": [
    "claim_source_alignment_missing",
    "source_topic_facets_missing"
  ]
}
```

Interpretation:

The raw Godsgate manuscript was correctly blocked from being treated as a preprint-ready result.

## Database Retrieval Issue

This was not the direct pipeline-execution blocker, but it contributed to the low-quality literature/database artifact.

Files:

- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/evidence/route_plan.json`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/evidence/database_raw_results.json`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/evidence/source_diagnostics.json`

Observed behavior:

The long free-text question was routed to domain-annotation connectors:

- Pfam
- CDD
- PROSITE
- SMART
- TIGRFAMs

The route plan treated the prompt as:

```json
{
  "task_intent": "domain_annotation",
  "biological_object": "gene"
}
```

But the query was not a gene, protein, sequence, accession, or domain target. It was an entire research question. The database results were marked `seed_only` and many were placeholders or search wrappers.

Interpretation:

The database router misapplied gene/domain annotation tools to a natural-language research prompt. That explains some `source_topic_facets_missing` evidence failures, but it did not cause the pipeline branch to skip. The pipeline had already been disabled by runtime and intent routing.

## Repo Files That Control The Behavior

### CLI Runtime Flags

File:

`/home/neil/VSproj/godsgate/bioagent/cli.py`

Relevant controls:

- `--pipeline-mode always|auto|never`
- `--research-mode always|auto|never`
- `--work-mode research_only|pipeline_only|research_and_pipeline`
- `--primary-output paper|evidence_pack|analysis_run|undecided`
- `--allow-code-generation`
- supported input arguments:
  - `--count-matrix`
  - `--sample-sheet`
  - `--taxonomy-table`
  - `--assembly-fasta`
  - `--image-input`
  - repeated `--galaxy-input role=/path/to/file`

In this run, the archived effective options were `pipeline_mode: "never"` and `work_mode: "research_only"`, so the CLI/runtime layer carried a no-pipeline instruction into the workflow.

### Execution Decision Logic

File:

`/home/neil/VSproj/godsgate/bioagent/research/execution.py`

Relevant logic:

```python
pipeline_disabled = pipeline_mode == "never"
pipeline_requested = work_mode != "research_only" and not pipeline_disabled
```

Consequences:

- If `pipeline_mode` is `never`, `pipeline_requested` is false.
- If `work_mode` is `research_only`, `pipeline_requested` is false.
- If no pipeline is requested, the branch remains `literature_only`.
- If the branch is `literature_only`, `needs_pipeline` becomes false.

The same file also defines executable non-sequence pipeline branch names:

- `bulk_rnaseq_count_matrix`
- `singlecell_count_matrix`
- `microbiology_taxonomy_table`
- `biodiversity_assembly_annotation`
- `imaging_segmentation`
- `generic_galaxy_workflow`

There is not a dedicated first-class branch for the full requested panomics stack:

- haplotype-resolved pangenome construction;
- graph pangenome construction;
- structural variant calling;
- methylome analysis;
- GWAS/QTL analysis;
- multi-omics ML model training.

Those would currently need to be represented through explicit user-supplied Galaxy inputs, an approved Galaxy workflow, or new code/workflow support.

### Pipeline Skip Writing

File:

`/home/neil/VSproj/godsgate/bioagent/workflow/executor.py`

Relevant behavior:

If `needs_pipeline` is false, the executor writes:

```json
{
  "skipped": true,
  "reason": "<execution decision>"
}
```

That is exactly what happened in:

`/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/analysis/pipeline_state.json`

### Hermes Intent Contract

Files:

- `/home/neil/VSproj/godsgate/bioagent/agent/hermes_bridge.py`
- `/home/neil/VSproj/godsgate/bioagent/agent/prompt.py`
- `/home/neil/VSproj/godsgate/bioagent/research/intent_contract.py`
- `/home/neil/VSproj/godsgate/bioagent/workflow/executor.py`

These files define and consume the manuscript intent contract field:

`should_execute_pipeline`

In this run, Hermes returned `should_execute_pipeline: false`, and the executor followed the research-only path.

### Research Plan Generation

File:

`/home/neil/VSproj/godsgate/bioagent/research/planning.py`

The research plan reflects the intent contract. Because the run was classified as review/feasibility and not pipeline-executing, the plan expected paper artifacts rather than computed analysis outputs.

### Validation

File:

`/home/neil/VSproj/godsgate/bioagent/research/validators.py`

Relevant validation behavior:

- It blocks submission readiness when evidence is unresolved, claim support is weak, style is outside range, or pipeline execution was requested but not actually executed.
- In this run, pipeline execution was not marked as requested, so the validation failure was about evidence and claims, not "pipeline requested but not executed."

This is part of the product gap: the user expected pipeline execution, but the archived runtime/intent said execution was not requested. The validator therefore did not treat the absence of a pipeline as a contract violation.

### Workflow Definition

File:

`/home/neil/VSproj/godsgate/configs/hermes_research_paper_workflow.yaml`

Relevant steps:

- `decide_if_pipeline_needed`
- `run_existing_pipeline_if_needed`

The workflow has a pipeline decision step, but it obeys the execution decision generated from runtime options and intent classification.

### Galaxy Configuration Templates

Files:

- `/home/neil/VSproj/godsgate/configs/system.example.toml`
- `/home/neil/VSproj/godsgate/configs/galaxy_workflows.toml`
- `/home/neil/VSproj/godsgate/docs/integrations/galaxy.md`

Relevant facts:

- `workflow_id` should be a real account-visible Galaxy workflow ID.
- Blank or placeholder workflow IDs are treated as unconfigured.
- The documented executable input routes require files such as count matrices, sample sheets, assembly FASTA files, taxonomy tables, images, or explicit `--galaxy-input` mappings.

The archived run had no configured workflow IDs and no job submissions.

## Potential Reasons The Pipeline Did Not Execute

### 1. Direct Runtime Disablement

This is the primary direct cause.

The run had:

- `pipeline_mode: "never"`
- `work_mode: "research_only"`

Either one is sufficient to prevent a pipeline request. Together, they make a computational branch impossible.

### 2. Intent Contract Said Review-Only

Hermes returned:

- `paper_type: "feasibility_or_review_plan"`
- `novelty_status: "review_only"`
- `should_execute_pipeline: false`

This reinforced the runtime disablement.

### 3. Prompt Wording Looked Like Workflow Design, Not Execution

The question asked how a workflow could be designed and what public evidence supports each mechanism. That is naturally classified as a review/design prompt. It did not say:

- "run this dataset";
- "execute a pangenome pipeline";
- "use these FASTQ/BAM/VCF/FASTA/count-matrix files";
- "submit a Galaxy workflow";
- "train this ML model on these data";
- "perform GWAS on this genotype/phenotype matrix."

### 4. No Concrete Dataset Or Input Files Were Supplied

The run lacked all supported computational inputs:

- no FASTA;
- no raw DNA/protein sequence;
- no accession suitable for sequence analysis;
- no reads;
- no count matrix;
- no sample sheet;
- no assembly FASTA;
- no taxonomy table;
- no image input;
- no `--galaxy-input` role mappings;
- no public dataset accession hints;
- no public data URL hints.

Even if `pipeline_mode` had been `always`, generic text without concrete inputs would likely have blocked as `blocked_missing_pipeline_target`.

### 5. No Organism Or Biological Context Was Supplied As Runtime Context

The archived intent profile recorded:

```json
{
  "subject_type": "free_text",
  "organism_or_context": "None"
}
```

The question mentioned orphan crops generally but did not provide a specific crop species, accession panel, reference genome, trait dataset, or experimental design. That made it unsuitable for an actual crop-specific computational analysis.

### 6. The Input Was Classified As Generic Text

The execution decision recorded:

```json
{
  "input_type": "generic_text",
  "analysis_subtype": "generic_galaxy_workflow",
  "scientific_goal": "general_genomics"
}
```

Generic text is not enough to launch a concrete pangenome, SV, methylome, GWAS, or ML pipeline.

### 7. Galaxy Workflows Were Unconfigured

The archived Galaxy capability data showed no configured workflow IDs and zero account-visible workflows. This was not the first blocker because execution was disabled earlier, but it would become a blocker if a Galaxy pipeline were requested.

### 8. Dynamic Workflow Discovery Did Not Run

Dynamic workflow discovery was available, but the run never entered a Galaxy execution branch. Since `needs_pipeline` was false, there was no workflow discovery, review, promotion, input mapping, or submission.

### 9. No Workflow Review/Promotion Had Occurred

Godsgate requires guardrails before auto-running discovered Galaxy workflows. There is no evidence in this archive of:

- a discovered workflow candidate;
- a promoted workflow;
- a trusted registry entry;
- a reviewed input/output role mapping.

### 10. No Dedicated Panomics Pipeline Branch Exists For This Full Request

The code has supported dynamic Galaxy subtypes, but this request spans several major analyses at once:

- pangenome construction;
- SV calling;
- PAV/CNV/TE insertion genotyping;
- methylome/epigenome analysis;
- transcriptomics;
- GWAS/QTL;
- multi-omics ML;
- field phenotype integration.

The existing execution router does not show a dedicated all-in-one branch for that full panomics workflow. Such a run would need either explicit generic Galaxy inputs plus a real workflow, or new workflow support.

### 11. Code Generation Was Disabled

The archived runtime options include:

`allow_code_generation: false`

The workflow policy also defaults to not generating new code by default. Therefore Godsgate was not allowed to create a new analysis pipeline implementation as part of this run.

This did not directly skip the pipeline, but it removed one possible fallback: generating a new script/workflow when no configured pipeline existed.

### 12. Query Target Extraction Was Not Sufficient

The execution summary recorded:

`query_override: "GWAS"`

This appears to be a method/acronym extracted from the prompt, not a real computational target. It is not enough to run a pipeline. A GWAS run needs genotype data, phenotype data, covariates, population structure controls, and an analysis plan.

### 13. Database Routing Misread The Free-Text Prompt

Database retrieval routed the prompt to gene/domain annotation connectors. This was inappropriate for a broad workflow-design question. It produced seed-only database search wrappers and placeholders.

This was a literature/evidence quality issue, not the reason execution skipped.

### 14. Evidence Quality Was Incomplete

Evidence quality failed with:

- `source_topic_facets_missing`
- `claim_source_alignment_missing`

This made the manuscript not submission-ready. It did not prevent the pipeline from running, because the pipeline had already been skipped.

### 15. Local BLAST Databases Were Seed/Smoke-Test Quality

The capability status showed local BLAST databases were present but tiny seed databases:

- `nt`: 1 sequence, 39 bases;
- `nr`: 1 sequence, 11 residues;
- `publication_ready: false`.

This would matter for publication-grade sequence similarity evidence if a sequence pipeline had run locally. It was not the direct cause of this run skipping, because no sequence pipeline was requested.

### 16. Hermes Availability Was Not The Problem

The archive and prior checks show Hermes was available. Hermes participated in classification and returned a contract. The problem is that the contract said not to execute a pipeline.

### 17. Galaxy Availability Was Not The First Problem

Galaxy was reachable. The issue was no pipeline branch was requested and no workflows were configured/visible for execution.

### 18. OS Filesystem Permissions Were Not The Problem

There is no evidence of a filesystem permission error. The archive was written successfully, artifacts were generated, and the pipeline state file was written.

### 19. Exact Launcher Command Is Not Preserved

The archive preserves effective runtime options, not necessarily the exact shell command. Therefore the source of `pipeline_mode: "never"` and `work_mode: "research_only"` could be:

- explicit CLI flags;
- a wrapper script;
- an interactive prompt answer;
- a launcher default outside the plain CLI parser;
- an automation layer that intended to produce a paper only.

What is known: these values were present at run time and directly controlled the execution decision.

## Not Causes

These were not the direct cause of no pipeline execution:

- Hermes server down: not supported by evidence.
- Galaxy API unreachable: not supported by evidence.
- Missing filesystem write permission: not supported by evidence.
- Python exception during pipeline execution: not supported by evidence.
- Failed Galaxy job: no Galaxy job was submitted.
- Failed local pangenome/SV/GWAS tool: no local computational pipeline was started.
- Evidence quality failure: this affected manuscript readiness after the literature workflow, but the pipeline was already skipped.

## Root-Cause Chain

1. The question was phrased as a design/evidence-synthesis question.
2. The archived effective runtime options set `pipeline_mode: "never"` and `work_mode: "research_only"`.
3. The intent profile recorded a research-only, free-text, paper-output run.
4. Hermes classified the manuscript intent as `feasibility_or_review_plan` and `review_only`.
5. Hermes returned `should_execute_pipeline: false`.
6. The execution router computed `pipeline_requested: false`.
7. The execution decision stayed on `branch: "literature_only"`.
8. The execution decision recorded `needs_pipeline: false` and `executable: false`.
9. The executor reached `run_existing_pipeline_if_needed`.
10. Because `needs_pipeline` was false, it wrote `pipeline_state.json` with `skipped: true`.
11. No Galaxy workflow discovery, workflow review, job submission, local BLAST, local alignment, pangenome assembly, SV calling, methylome analysis, GWAS, transcriptomics, or ML execution occurred.
12. The workflow continued to draft a paper-like literature artifact and then correctly blocked preprint/submission readiness on evidence and claim-support grounds.

## What Would Have Been Required For A Real Bioinformatics Run

A real run would need all of the following:

1. Runtime intent that allows or forces execution:
   - `--pipeline-mode always` or at least `--pipeline-mode auto`;
   - `--work-mode research_and_pipeline` or `--work-mode pipeline_only`;
   - preferably `--primary-output analysis_run` when execution is the goal.

2. A concrete target:
   - specific crop species/accessions;
   - specific datasets;
   - files or public accessions;
   - exact analysis type.

3. Supported inputs:
   - FASTA/sequence/accession for sequence work; or
   - count matrix plus sample sheet for bulk/single-cell RNA-seq; or
   - assembly FASTA for biodiversity assembly/annotation; or
   - role-bound `--galaxy-input` files for generic Galaxy workflows; or
   - new first-class inputs for pangenome/SV/methylome/GWAS/ML workflows.

4. A real execution backend:
   - local tools and databases that are not just smoke-test seed data; or
   - a configured, account-visible, or reviewed/promoted Galaxy workflow; or
   - a trusted dynamic Galaxy workflow that passes input/output mapping guardrails.

5. Workflow support for the requested analysis:
   - a pangenome/SV/methylome/GWAS/ML branch in Godsgate; or
   - a generic Galaxy workflow with explicit role mappings; or
   - generated/handwritten analysis code permitted by policy and supplied with data.

6. Validation gates that require execution when the user expects execution:
   - if the requested contract is "conduct a bioinformatics run", then a literature-only run should be marked failed immediately, not merely partial.

## Example Of A More Execution-Directed Prompt

The previous question was good for a review/design report. It was not sufficient for a run. A better execution-directed request would be:

```text
Execute a bioinformatics analysis, not a literature review. Use pipeline mode always and run a Galaxy or local workflow on the supplied files. Analyze the provided orphan-crop assembly FASTA, long-read variant file, methylation table, RNA-seq count matrix, genotype matrix, phenotype table, and sample metadata to identify pangenome/SV/methylome/transcriptome/GWAS features associated with drought, heat, salinity, flowering-time plasticity, root architecture, and yield stability. If any required input or executable workflow is missing, fail with a blocked_pipeline_required status instead of producing a literature-only report.
```

This still requires actual file paths or public data accessions.

## Recommended Product Fixes

1. Preserve the exact launch context.
   - Archive sanitized CLI argv, normalized command, cwd, config path, workflow path, agent, and API endpoint/runtime provenance.
   - This is required before deciding whether a mismatch came from user intent or launcher injection.

2. Fix mixed workflow/literature intent routing.
   - A prompt containing workflow/execution pressure plus literature/review terms should not be downgraded to `research_only` merely because it contains the word "literature."

3. Treat broad bioinformatics workflow prompts differently from gene/domain queries.
   - Do not route an entire natural-language panomics prompt to Pfam/CDD/PROSITE as if it were a gene.

4. Defer, then add a hard `pipeline_required` contract.
   - If the user says "run", "execute", "conduct analysis", or "not literature-only", the system should set `pipeline_mode: "always"` or block.

5. Defer, then add a mismatch gate.
   - If user expectation is pipeline execution but the execution decision is `literature_only`, fail early with `pipeline_required_but_not_selected`.

6. Make runtime flags visible in the final report.
   - The first page should say: `pipeline_mode`, `work_mode`, `should_execute_pipeline`, `needs_pipeline`, and `executable`.

7. Add dedicated branches or contracts for panomics workflows.
   - pangenome construction;
   - structural variant calling;
   - methylome analysis;
   - GWAS/QTL;
   - transcriptomics;
   - multi-omics ML.

8. Require real inputs or block.
   - If a computational run is expected and no FASTA/reads/counts/phenotypes/workflow inputs are supplied, return a blocked status instead of drafting a literature report.

8. Distinguish "bioinformatics question" from "bioinformatics run."
   - A question can be about bioinformatics while still being a literature synthesis. Execution should require explicit data and a pipeline contract.

## File Inventory

Primary archive files:

- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/question.txt`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/run_stdout.json`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/doctor.json`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/archive_manifest.json`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/supplemental_workflow_report.md`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/events.jsonl`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/provenance/tool_log.jsonl`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/provenance/run_manifest.json`

Execution and analysis files:

- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/analysis/intent_contract.json`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/analysis/intent_classification_evidence.json`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/analysis/workflow_decisions.json`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/analysis/execution_summary.json`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/analysis/pipeline_state.json`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/analysis/galaxy_jobs.json`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/analysis/evidence_contract.json`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/analysis/table_plan.json`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/analysis/figure_plan.json`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/analysis/tables/table_1_sources.csv`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/analysis/tables/table_2_claims.csv`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/analysis/figures/figure_1_workflow.txt`

Environment files:

- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/environment/capability_status.json`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/environment/requirements.txt`

Evidence files:

- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/evidence/query_plan.json`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/evidence/route_plan.json`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/evidence/database_raw_results.json`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/evidence/source_diagnostics.json`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/evidence/sources.json`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/evidence/source_summaries.json`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/evidence/claims_matrix.json`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/evidence/claims_matrix.csv`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/evidence/citation_map.json`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/evidence/evidence_graph.json`

Quality files:

- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/quality_checks/evidence_quality.json`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/quality_checks/submission_readiness.json`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/quality_checks/final_validation_report.md`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/quality_checks/unsupported_claims.json`
- `/home/neil/godsgate_results/orphan-crop-panomics-workflow/godsgate_output/quality_checks/reproducibility_check.json`

Repo files involved in routing/execution behavior:

- `/home/neil/VSproj/godsgate/bioagent/cli.py`
- `/home/neil/VSproj/godsgate/bioagent/research/execution.py`
- `/home/neil/VSproj/godsgate/bioagent/workflow/executor.py`
- `/home/neil/VSproj/godsgate/bioagent/research/intent_contract.py`
- `/home/neil/VSproj/godsgate/bioagent/research/planning.py`
- `/home/neil/VSproj/godsgate/bioagent/research/validators.py`
- `/home/neil/VSproj/godsgate/bioagent/agent/hermes_bridge.py`
- `/home/neil/VSproj/godsgate/bioagent/agent/prompt.py`
- `/home/neil/VSproj/godsgate/configs/hermes_research_paper_workflow.yaml`
- `/home/neil/VSproj/godsgate/configs/system.example.toml`
- `/home/neil/VSproj/godsgate/configs/galaxy_workflows.toml`
- `/home/neil/VSproj/godsgate/docs/integrations/galaxy.md`
- `/home/neil/VSproj/godsgate/README.md`

## Bottom Line

The bioinformatics pipeline did not execute because the run was effectively configured and classified as a research-only, literature/paper workflow. The most important values are:

```text
pipeline_mode = never
work_mode = research_only
should_execute_pipeline = false
needs_pipeline = false
executable = false
pipeline_state.skipped = true
galaxy_jobs = []
```

This is primarily an execution-routing and provenance problem. If launch context later shows that the user requested computation but a launcher or heuristic forced research-only mode, then it is also a product-safety gap. Godsgate should either run a real pipeline or fail with a clear blocked status naming the missing inputs, workflow, and execution permission.
