# Galaxy Trusted Workflows Diagnosis Report

Generated: 2026-06-20

Repository: `/home/neil/VSproj/godsgate`

Scope: diagnose why Godsgate requires trusted Galaxy workflows/tools, what "trusted" currently means in the codebase, how workflows/tools are added, and why the current implementation cannot yet satisfy the intended trust model.

Secret handling: local configuration was inspected, but no API keys or secrets are copied into this report.

## Executive Summary

Godsgate is not blocked because Galaxy is unavailable as an ecosystem. It is blocked because the local trust catalog needed for automatic Galaxy execution is empty for workflows and missing entirely for tools.

The code has a trusted workflow registry and workflow promotion path. That path is currently empty in `configs/galaxy_workflows.toml`, and the example Galaxy workflow mappings use placeholder workflow IDs. The code does not have a matching trusted tool registry, CLI, config section, exception, or artifact folder for Galaxy tools.

There is also a policy mismatch: the workflow path requires registry trust or review before auto-run, but the capability planner can auto-run a discovered DESeq2-like Galaxy tool when its metadata appears bindable. The current tests explicitly expect that behavior. That means the implementation does not yet enforce "trusted workflows/tools only" for Galaxy single-tool execution.

The system has no durable online-research ingestion layer for trusted Galaxy sources. Discovery currently queries the configured Galaxy server for account/published workflows and installed tools. It does not record provenance from sources such as IWC, WorkflowHub, Dockstore, GTN, or tools-iuc into a local trusted registry.

## What Is Happening

For a dynamic Galaxy branch such as `bulk_rnaseq_count_matrix`, Godsgate currently does this:

1. Loads workflow trust data from `configs/galaxy_workflows.toml`.
2. Discovers workflow candidates from the configured Galaxy server.
3. Selects a trusted registry workflow if one exists.
4. Requires workflow review when a plausible untrusted workflow exists and no trusted fallback is configured.
5. Discovers installed Galaxy tools through the configured Galaxy server.
6. Plans a supported DESeq2 single-tool route when tool metadata exposes count matrix and sample sheet bindings.
7. Submits a tool run directly when that plan is marked auto-runnable.
8. Otherwise blocks or falls back to the local exploratory bulk RNA-seq implementation.

That behavior explains the run artifacts:

- `outputs/tomato-root-rna-seq-count-matrix-drought-stress-20260614T031720Z/analysis/pipeline_state.json:3` records `workflow_review_required`.
- `outputs/tomato-root-rna-seq-count-matrix-drought-stress-20260614T031720Z/final_research_paper.md:3` says there were no computational results because the pipeline was blocked by `workflow_review_required`.
- `outputs/tomato-root-rna-seq-count-matrix-drought-stress-20260615T074408Z/analysis/pipeline_state.json:3` records `local_fallback_executed`.
- `outputs/tomato-root-rna-seq-count-matrix-drought-stress-20260615T074408Z/analysis/pipeline_state.json:10` records `fallback_reason: workflow_review_required`.
- `outputs/tomato-root-rna-seq-count-matrix-drought-stress-20260615T074408Z/final_research_paper.md:3` labels the result as local exploratory, not Galaxy/DESeq2-validated.

## What Trusted Should Mean

Galaxy ecosystem trust should not equal Godsgate auto-run trust.

Official Galaxy sources provide good candidate pools:

- The Intergalactic Workflow Commission says it maintains high-quality Galaxy workflows, reviews/tests workflows before publication and with each Galaxy release, and lists workflows through WorkflowHub and Dockstore: <https://github.com/galaxyproject/iwc>
- IWC has a transcriptomics `rnaseq-de` workflow package with a `.ga` workflow, tests, changelog, README, and metadata files: <https://github.com/galaxyproject/iwc/tree/main/workflows/transcriptomics/rnaseq-de>
- The Intergalactic Utilities Commission maintains Galaxy Tool Shed repositories, including DESeq2, and its repository describes automated Planemo verification and Tool Shed upload after merges: <https://github.com/galaxyproject/tools-iuc>
- The IUC DESeq2 tool directory exists at <https://github.com/galaxyproject/tools-iuc/tree/main/tools/deseq2>
- The Galaxy Training Network has RNA-seq tutorials that document expected DESeq2 use and outputs: <https://training.galaxyproject.org/training-material/topics/transcriptomics/tutorials/ref-based/tutorial.html>

Those sources are evidence for candidate trust, not sufficient evidence for local auto-run. Godsgate also needs local promotion evidence:

- exact workflow ID or tool ID/version on the target Galaxy server;
- source URL, source revision, and import path;
- input role bindings and datatypes;
- output role bindings and expected formats;
- parameter defaults and contrast semantics;
- smoke-test or fixture-run artifact;
- reviewer/date or automated promotion provenance;
- drift checks against the live Galaxy server before execution.

## Evidence: Local Trust Catalog

### Empty Workflow Registry

`configs/galaxy_workflows.toml` exists but contains no active trusted entries:

- `configs/galaxy_workflows.toml:1` defines only `[registry]`.
- `configs/galaxy_workflows.toml:4` through `configs/galaxy_workflows.toml:19` are commented instructions and an example.

The CLI confirms the registry is empty:

```text
python3 -m bioagent.cli galaxy-workflows list --config configs/system.example.toml
{
  "server_name": "base",
  "registry_path": "configs/galaxy_workflows.toml",
  "entries": [],
  "legacy_entries": []
}
```

### No Trusted Tool Registry

The repo has workflow and capability packages:

- `bioagent/galaxy_workflows/`
- `bioagent/galaxy_capabilities/`

It does not have the matching tool trust package or registry:

- missing: `bioagent/galaxy_tools/`
- missing: `configs/galaxy_tools.toml`
- missing: `analysis/galaxy_tools/` artifacts in existing output discovery

The top-level config files matching Galaxy/tool registry names currently include only:

- `configs/galaxy_workflows.toml`

### Example Config Is Workflow-Only

The example config defines workflow trust settings but no tool trust settings:

- `configs/system.example.toml:42` starts `[galaxy_workflow_registry]`.
- `configs/system.example.toml:43` points at `configs/galaxy_workflows.toml`.
- `configs/system.example.toml:45` enables review for untrusted workflows.
- `configs/system.example.toml:109` starts the legacy `[galaxy]` section.
- `configs/system.example.toml:115` has placeholder dynamic workflow mappings with empty `workflow_id` values.

There is no `[galaxy_tool_registry]` section in `configs/system.example.toml`.

## Evidence: Workflow Trust Exists

The workflow registry model exists:

- `bioagent/galaxy_workflows/registry.py:16` defines `GalaxyWorkflowRegistryEntry`.
- `bioagent/galaxy_workflows/registry.py:21` stores `status`.
- `bioagent/galaxy_workflows/registry.py:24` stores input role bindings.
- `bioagent/galaxy_workflows/registry.py:25` stores output role bindings.
- `bioagent/galaxy_workflows/registry.py:51` defines `trusted`.
- `bioagent/galaxy_workflows/registry.py:113` loads entries from TOML.
- `bioagent/galaxy_workflows/registry.py:166` promotes a discovered candidate into a trusted workflow entry.

The selector prefers trusted registry entries:

- `bioagent/research/galaxy_workflow_selector.py:41` calls `_select_registry_entry`.
- `bioagent/research/galaxy_workflow_selector.py:49` returns registry selection before discovered candidates.
- `bioagent/research/galaxy_workflow_selector.py:106` requires review for untrusted candidates when that policy is enabled.
- `bioagent/research/galaxy_workflow_selector.py:236` filters registry entries to `status == "trusted"`.
- `bioagent/research/galaxy_workflow_selector.py:291` returns `selection_mode: registry_trusted`.

The CLI has a workflow promotion path:

- `bioagent/cli.py:129` creates the `galaxy-workflows` parser.
- `bioagent/cli.py:297` handles the `galaxy-workflows` command.
- `bioagent/cli.py:299` handles `list`.
- `bioagent/cli.py:302` handles `validate`.
- `bioagent/cli.py:305` handles `discover`.
- `bioagent/cli.py:308` handles `promote`.
- `bioagent/cli.py:321` documents the subcommand set as `list|validate|discover|promote`.

## Evidence: Tool Trust Is Missing

The controller imports only the workflow registry and workflow review exception:

- `bioagent/controller.py:19` imports `GalaxyWorkflowRegistry`.
- `bioagent/controller.py:22` imports `GalaxyWorkflowReviewRequired`.
- `bioagent/controller.py:60` loads only `self.workflow_registry`.

There is no equivalent `GalaxyToolRegistry` import, load, validation, or promotion flow.

The Galaxy integration defines only a workflow-review exception:

- `bioagent/integrations/galaxy.py:22` defines `GalaxyIntegrationError`.
- `bioagent/integrations/galaxy.py:28` defines `GalaxyWorkflowReviewRequired`.

There is no `GalaxyToolReviewRequired`.

Agent-facing tools expose workflow registry operations but not tool registry operations:

- `bioagent/tools/registry.py:160` registers `list_galaxy_workflows`.
- `bioagent/tools/registry.py:180` registers `discover_galaxy_workflows`.
- `bioagent/tools/registry.py:203` registers `discover_galaxy_capabilities`.
- `bioagent/tools/registry.py:226` registers `plan_galaxy_execution`.
- `bioagent/tools/registry.py:251` registers `validate_galaxy_capability_plan`.
- `bioagent/tools/registry.py:266` registers `validate_galaxy_workflow_registry`.

There is no trusted-tool list/discover/promote/validate tool in that registry.

## Evidence: Discovered Tools Can Auto-Run

The planner supports one tool template:

- `bioagent/galaxy_capabilities/planner.py:8` defines `bulk_rnaseq_count_matrix -> deseq2`.

When no workflow auto-runs, tool planning is allowed:

- `bioagent/galaxy_capabilities/planner.py:34` reads `allow_high_confidence_tools`.
- `bioagent/galaxy_capabilities/planner.py:35` calls `_plan_supported_tool`.
- `bioagent/galaxy_capabilities/planner.py:36` returns the tool plan if it is auto-run eligible.

The DESeq2 route becomes auto-runnable solely from input metadata:

- `bioagent/galaxy_capabilities/planner.py:141` starts `_plan_deseq2_tool`.
- `bioagent/galaxy_capabilities/planner.py:150` reads candidate tool inputs.
- `bioagent/galaxy_capabilities/planner.py:151` finds a count-matrix input.
- `bioagent/galaxy_capabilities/planner.py:152` finds a sample-sheet/factor input.
- `bioagent/galaxy_capabilities/planner.py:162` returns an execution plan.
- `bioagent/galaxy_capabilities/planner.py:163` sets `execution_kind = "tool"`.
- `bioagent/galaxy_capabilities/planner.py:170` sets `auto_run_eligible = True`.

The tool candidate model hardcodes discovered tools as `galaxy_tool`:

- `bioagent/galaxy_capabilities/models.py:58` starts `from_tool`.
- `bioagent/galaxy_capabilities/models.py:73` sets `source = "galaxy_tool"`.

Because there is no way to mark a candidate as `tool_registry` or trusted, the planner cannot distinguish "discovered plausible tool" from "locally promoted trusted tool".

The controller submits the tool directly once the planner marks it auto-runnable:

- `bioagent/controller.py:543` builds the Galaxy execution plan.
- `bioagent/controller.py:547` passes `allow_high_confidence_tools: True`.
- `bioagent/controller.py:627` branches on `execution_kind == "tool"`.
- `bioagent/controller.py:628` calls `client.submit_tool_run`.

The Galaxy client then executes the tool against the live server:

- `bioagent/integrations/galaxy.py:377` starts `submit_tool_run`.
- `bioagent/integrations/galaxy.py:389` verifies the server exposes the tool ID.
- `bioagent/integrations/galaxy.py:405` calls the backend `run_tool`.

## Evidence: Tests Lock In The Policy Mismatch

The capability unit test explicitly expects discovered DESeq2 metadata to auto-run:

- `tests/test_galaxy_capabilities.py:118` defines `test_planner_uses_deseq2_tool_when_no_workflow_can_auto_run`.
- `tests/test_galaxy_capabilities.py:136` creates a DESeq2 tool candidate.
- `tests/test_galaxy_capabilities.py:144` enables `allow_high_confidence_tools`.
- `tests/test_galaxy_capabilities.py:147` asserts `execution_kind == "tool"`.
- `tests/test_galaxy_capabilities.py:149` asserts `auto_run_eligible`.

The integration test expects the pipeline to submit that discovered tool:

- `tests/test_galaxy_integration.py:108` defines `test_dynamic_galaxy_analysis_uses_supported_deseq2_tool_when_no_workflow_is_safe`.
- `tests/test_galaxy_integration.py:126` returns no workflows from the fake client.
- `tests/test_galaxy_integration.py:129` returns a discovered DESeq2 tool.
- `tests/test_galaxy_integration.py:149` captures `submit_tool_run`.
- `tests/test_galaxy_integration.py:189` asserts the result execution kind is `tool`.
- `tests/test_galaxy_integration.py:190` asserts the fake client submitted the tool.

The focused test run confirms the current behavior:

```text
python3 -m pytest tests/test_galaxy_capabilities.py::GalaxyCapabilityTests::test_planner_uses_deseq2_tool_when_no_workflow_can_auto_run tests/test_galaxy_integration.py::GalaxyIntegrationTests::test_dynamic_galaxy_analysis_uses_supported_deseq2_tool_when_no_workflow_is_safe -q
..                                                                       [100%]
2 passed in 0.07s
```

## Evidence: Online Research Is Not Implemented

Current capability discovery only asks the configured Galaxy client for server-visible candidates:

- `bioagent/galaxy_capabilities/discovery.py:13` starts `discover_galaxy_capabilities`.
- `bioagent/galaxy_capabilities/discovery.py:15` reads `client.discover_workflow_candidates`.
- `bioagent/galaxy_capabilities/discovery.py:35` reads `client.discover_tool_candidates`.
- `bioagent/galaxy_capabilities/discovery.py:53` ranks tools by local keyword plausibility.

The Galaxy client workflow discovery only queries the configured Galaxy server:

- `bioagent/integrations/galaxy.py:283` starts `discover_workflow_candidates`.
- `bioagent/integrations/galaxy.py:289` lists account workflows.
- `bioagent/integrations/galaxy.py:290` discovers published workflows.
- `bioagent/integrations/galaxy.py:333` searches published workflow summaries through the backend.

The Galaxy client tool discovery only queries installed/exposed tools:

- `bioagent/integrations/galaxy.py:184` lists tools.
- `bioagent/integrations/galaxy.py:189` shows one tool.
- `bioagent/integrations/galaxy.py:194` starts `discover_tool_candidates`.
- `bioagent/integrations/galaxy.py:198` iterates live tool summaries.

There is no source-ingestion package or persisted research folder for Galaxy trust:

- missing: `bioagent/galaxy_research/`
- missing: `analysis/galaxy_research/`
- missing: source provenance fields in `configs/galaxy_workflows.toml` entries beyond the loose `provenance` map.

## Evidence: Doctor Validation Is Workflow-Only

The environment validator only checks trusted workflows:

- `bioagent/validation.py:32` calls `_check_galaxy`.
- `bioagent/validation.py:33` calls `_check_galaxy_trusted_workflows`.
- `bioagent/validation.py:466` defines `_check_galaxy_trusted_workflows`.
- `bioagent/validation.py:479` loads only the workflow registry path.
- `bioagent/validation.py:519` checks workflow registry entries.
- `bioagent/validation.py:548` recommends `galaxy-workflows promote`.

It has no unified "trusted workflow or trusted tool" check and no `galaxy-tools promote` remediation.

## Evidence: Review Artifacts Are Workflow-Or-Generic, Not Tool-Specific

Workflow review artifacts are first-class:

- `bioagent/controller.py:794` writes workflow artifacts.
- `bioagent/controller.py:807` writes `workflow_review_required.json`.
- `bioagent/workflow/executor.py:1198` starts `_write_workflow_review_required_pipeline_state`.
- `bioagent/workflow/executor.py:1207` writes `analysis/galaxy_workflows/workflow_review_required.json`.
- `bioagent/workflow/executor.py:1229` sets pipeline mode to `workflow_review_required`.

Capability review artifacts are generic:

- `bioagent/controller.py:810` writes capability artifacts.
- `bioagent/controller.py:824` writes `analysis/galaxy_capabilities/review_required.json`.
- `bioagent/controller.py:854` starts `_capability_review_payload`.
- `bioagent/controller.py:875` can set `blocking_issue = "tool_review_required"`.

But the controller still raises the workflow-review exception:

- `bioagent/controller.py:556` handles any review-required capability.
- `bioagent/controller.py:578` raises `GalaxyWorkflowReviewRequired`.

The executor only catches workflow review:

- `bioagent/workflow/executor.py:1521` catches `GalaxyWorkflowReviewRequired`.
- `bioagent/workflow/executor.py:1532` catches generic `GalaxyIntegrationError`.

There is no code that writes `analysis/galaxy_tools/tool_review_required.json`.

Existing output artifacts show this generic state:

- `outputs/bulk-rna-seq-count-matrix-drought-stress-versus-20260613T234917Z/analysis/galaxy_capabilities/review_required.json:7` records `execution_kind: tool_review_required`.
- `outputs/bulk-rna-seq-count-matrix-drought-stress-versus-20260613T234917Z/analysis/galaxy_capabilities/review_required.json:17` records `tool_review_required`.
- `outputs/bulk-rna-seq-count-matrix-drought-stress-versus-20260613T234917Z/analysis/galaxy_capabilities/review_required.json:5` still points at `configs/galaxy_workflows.toml`.

## Existing Docs Already Flag The Problem

The existing blockers report says the main blocker is inability to bind to a trusted executable backend:

- `docs/godsgate-bioinformatics-pipeline-blockers-report.md:13`
- `docs/godsgate-bioinformatics-pipeline-blockers-report.md:73`
- `docs/godsgate-bioinformatics-pipeline-blockers-report.md:131`
- `docs/godsgate-bioinformatics-pipeline-blockers-report.md:244`

The current handoff says the next Galaxy work is workflow/tool capability execution and review artifacts:

- `docs/codex-next-steps.md:11`
- `docs/codex-next-steps.md:15`
- `docs/codex-next-steps.md:103`
- `docs/codex-next-steps.md:108`

The implementation plan for trusted workflows/tools already describes the missing tool registry:

- `docs/superpowers/plans/2026-06-14-galaxy-trusted-workflows-tools.md:5`
- `docs/superpowers/plans/2026-06-14-galaxy-trusted-workflows-tools.md:17`
- `docs/superpowers/plans/2026-06-14-galaxy-trusted-workflows-tools.md:40`
- `docs/superpowers/plans/2026-06-14-galaxy-trusted-workflows-tools.md:62`
- `docs/superpowers/plans/2026-06-14-galaxy-trusted-workflows-tools.md:68`
- `docs/superpowers/plans/2026-06-14-galaxy-trusted-workflows-tools.md:97`
- `docs/superpowers/plans/2026-06-14-galaxy-trusted-workflows-tools.md:101`
- `docs/superpowers/plans/2026-06-14-galaxy-trusted-workflows-tools.md:1155`
- `docs/superpowers/plans/2026-06-14-galaxy-trusted-workflows-tools.md:1403`

This is not an unknown problem. It is a known design that has not fully landed.

## Root Causes

1. The trusted workflow registry exists but is empty.
2. The workflow registry promotion path can mark a workflow trusted without enough durable provenance for source URL, source revision, fixture validation, or reviewer identity.
3. The trusted tool registry does not exist.
4. Tool candidates cannot represent registry trust because `GalaxyCapabilityCandidate.from_tool` hardcodes `source = "galaxy_tool"`.
5. The planner auto-runs a discovered DESeq2 tool if metadata looks complete.
6. Controller/executor review handling is workflow-centric and generic-capability-centric, not tool-centric.
7. Doctor validation checks only workflows.
8. Online research into IWC/IUC/GTN/WorkflowHub/Dockstore is not implemented as a command, artifact, or promotion source.
9. Tests currently preserve the unsafe discovered-tool auto-run behavior.

## Answer: How Are Workflows/Tools Considered Trustworthy?

Current implementation:

- A workflow is considered trusted when it is in `configs/galaxy_workflows.toml` or a legacy mapping, has `status = "trusted"`, has a non-placeholder workflow ID, supports the requested analysis subtype, and has enough role mappings.
- A discovered workflow is not trusted by default when `review_required_for_untrusted` is enabled.
- A tool is not actually modeled as trusted or untrusted. It is treated as a discovered Galaxy tool, and the DESeq2 planner may auto-run it when metadata appears bindable.

Intended implementation:

- A workflow or tool should become Godsgate-trusted only after local promotion into a durable registry.
- Promotion should capture source provenance, exact version/ID, input/output role bindings, parameters, datatypes, reviewer/date, and validation artifacts.
- Discovery should be broad, but execution should only use registry-trusted workflows/tools.
- Plausible but untrusted candidates should produce review artifacts and promotion commands.

## Answer: How Are Workflows/Tools Added?

Current workflow path:

```bash
python3 -m bioagent.cli galaxy-workflows discover --analysis-subtype bulk_rnaseq_count_matrix
python3 -m bioagent.cli galaxy-workflows promote --candidate-id <workflow-id> --analysis-subtype bulk_rnaseq_count_matrix
```

That path writes trusted workflow entries to:

- `configs/galaxy_workflows.toml`

Current tool path:

- There is no `galaxy-tools` CLI command.
- There is no `configs/galaxy_tools.toml`.
- There is no `bioagent/galaxy_tools/registry.py`.
- There is no `GalaxyToolReviewRequired`.
- There is no `analysis/galaxy_tools/tool_review_required.json`.

The missing path is described but not implemented in:

- `docs/superpowers/plans/2026-06-14-galaxy-trusted-workflows-tools.md`

## Recommended Fixes

1. Add `bioagent/galaxy_tools/registry.py` and `configs/galaxy_tools.toml`.
2. Add `[galaxy_tool_registry]` settings to config and example config.
3. Add `galaxy-tools list|validate|discover|promote|disable` to the CLI.
4. Update `GalaxyCapabilityCandidate.from_tool` so candidates can represent `tool_registry` trust and trusted metadata.
5. Update the planner so discovered tools produce `tool_review_required` unless matched to a trusted tool registry entry.
6. Add `GalaxyToolReviewRequired` and write `analysis/galaxy_tools/tool_review_required.json`.
7. Update executor fallback so local exploratory fallback preserves tool review artifacts and promotion commands.
8. Replace the doctor workflow-only check with a unified trusted workflow-or-tool coverage check.
9. Add online research and provenance capture for IWC, WorkflowHub, Dockstore, GTN, and tools-iuc candidates.
10. Replace current tests that expect discovered DESeq2 auto-run with tests proving untrusted DESeq2 requires review and trusted-registry DESeq2 can auto-run.

## Verification Performed

Commands run:

```bash
python3 -m bioagent.cli galaxy-workflows list --config configs/system.example.toml
python3 -m bioagent.cli show-tools --config configs/system.example.toml | rg 'galaxy|workflow_registry|tool_registry|capabilit'
python3 -m pytest tests/test_galaxy_capabilities.py::GalaxyCapabilityTests::test_planner_uses_deseq2_tool_when_no_workflow_can_auto_run tests/test_galaxy_integration.py::GalaxyIntegrationTests::test_dynamic_galaxy_analysis_uses_supported_deseq2_tool_when_no_workflow_is_safe -q
```

Results:

- Workflow registry list returned no trusted entries.
- Agent tool manifest exposed workflow/capability Galaxy operations, but no trusted tool registry operations.
- The focused tests passed, confirming the current discovered-DESeq2 auto-run expectation.

## Bottom Line

Godsgate is enforcing the trusted-workflow side of the Galaxy contract, but it has not implemented the trusted-tool side. The codebase also lacks a real online research/promotion pipeline for known trusted Galaxy sources. Until those land, Galaxy execution will either block on workflow review, fall back locally for bulk RNA-seq, or in the DESeq2 case risk auto-running a merely discovered tool rather than a locally trusted tool.
