# Codex Next Steps

This is the branch handoff for Codex on `honest-preprint-gate`.

Last updated: 2026-05-24.

## Current Status

The honest preprint gate is implemented and locally verified.

Verified locally:

```bash
python3 -m pytest
```

Result: `215 passed`.

```bash
python3 -m bioagent.cli doctor --config configs/system.toml --workflow configs/hermes_research_paper_workflow.yaml
```

Result: exit code 0. The workflow loads. BLAST seed databases are covered by NCBI remote BLAST fallback. Expected warnings remain only for unavailable optional Hermes inference service on `127.0.0.1:8000` and Galaxy DNS/API reachability.

Latest full workbench bundle:

```text
/home/neil/godsgate_results/codex_remaining_fix_pipeline_20260520_235356
```

That retest completed all eight workbench cases at the command level. It no longer reports `pipeline_requested_but_not_executed` or `No supported non-sequence pipeline branch is configured for this input type.` Sequence/gene cases route to sequence analysis, the RNA-seq case reaches the bulk RNA-seq Galaxy branch, and unsupported or underpowered cases still block readiness with concrete reasons.

## What Was Fixed

Preprint generation now blocks instead of emitting a polished manuscript when evidence or execution is insufficient.

Key behaviors now covered:

- Sparse or placeholder-dominated literature evidence blocks preprint readiness.
- Off-topic resolved sources are downgraded and cannot satisfy evidence sufficiency.
- Query-echo literature results do not count as topic-relevant evidence.
- Internal scaffold text such as `Required evidence:` and `Citations routed to this section:` is blocked from final user-facing output.
- Forced RNA-seq pipeline requests block with explicit missing prerequisites instead of silently becoming literature-only runs.
- Forced pipeline requests with no concrete sequence, accession, gene target, or non-sequence input files block with `blocked_missing_pipeline_target` instead of silently becoming literature-only runs.
- Gene/context prompts such as TP53, EGFR, BRCA1, SARS-CoV-2 spike, and influenza HA route to sequence analysis with a concrete query override when available.
- The workbench now creates small RNA-seq count-matrix/sample-sheet inputs for its bulk RNA-seq case.
- Legacy `[galaxy]` configs preserve default base-server workflow mappings, and Galaxy execution failures are captured as pipeline blockers instead of crashing the paper run.
- Literature retrieval uses compact derived queries while preserving the original prompt in source metadata.
- Literature retrieval now requests multiple structured records per supported connector, deduplicates by DOI/accession/title, and writes `evidence/source_diagnostics.json`.
- Embedded peptide/protein sequence prompts route to sequence analysis.
- Seed BLAST databases are treated as non-publication-grade for local evidence. NCBI remote BLAST fallback can attempt sequence searches, but completed remote hits are required before sequence-novelty claims are allowed.
- BLAST doctor/capability metadata now reports `publication_ready`, install hints, configured paths, and sequence/letter counts when available.
- BLAST capability metadata now reports `remote_blast`; remote hits carry `execution_backend: ncbi_remote_blast` provenance.
- Galaxy capability metadata now reports static workflow availability for configured workflow mappings.
- Hermes inference 404s now return to Godsgate's heuristic inference path without calling any non-Hermes fallback service.
- `submission_readiness.json` includes concrete `blocking_reasons`.
- `analysis/execution_summary.json` is updated after validation with `preprint_ready`, `validation_result_mode`, `validation_blocking_reasons`, and `result_mode: validation_blocked` when readiness fails.

Important implementation files:

- `bioagent/research/source_relevance.py`
- `bioagent/research/source_quality.py`
- `bioagent/research/source_ranker.py`
- `bioagent/research/sources.py`
- `bioagent/research/validators.py`
- `bioagent/research/execution.py`
- `bioagent/workflow/executor.py`
- `bioagent/config.py`
- `scripts/run_godsgate_workbench.py`
- `bioagent/writing/section_writers.py`
- `bioagent/agent/hermes_inference.py`

Important tests:

- `tests/test_research_validation.py`
- `tests/test_research_execution.py`
- `tests/test_research_workflow_executor.py`
- `tests/test_literature_connectors.py`
- `tests/test_galaxy_integration.py`
- `tests/test_workbench_regression.py`
- `tests/test_source_ranker.py`
- `tests/test_hermes_inference.py`

## Known Remaining Work

No known code blocker remains for the honest preprint gate or the Codex routing/workbench fixes based on the latest local verification.

Operational or validation work still remains before claiming production-grade preprint output:

1. Start a Hermes-compatible inference service if model-assisted function inference or Galaxy workflow selection is required. The current doctor run still reports optional Hermes inference unavailable at `127.0.0.1:8000`; Godsgate still orchestrates Hermes workflows in-process and falls back to heuristic inference when that service is unavailable.
2. Keep NCBI remote BLAST fallback enabled for sequence-paper runs, but do not treat availability alone as a substitute for sequence evidence. The current local databases are intentionally detected as smoke-test seed databases; sequence-novelty claims require completed remote hits, an institutional backend, or a user-provided curated database.
3. Configure working Galaxy network/API access and a real/importable `bulk_rnaseq_count_matrix` workflow if real RNA-seq execution is required. The latest run reached the bulk RNA-seq branch but blocked because the base Galaxy server did not expose workflow `bulk_rnaseq_count_matrix`.
4. Manually audit retrieved citations before representing any generated output as scientifically correct. Current tests validate gating behavior, source diagnostics, and artifact honesty, not the full truth of every cited paper.
5. Commit and ship the branch when the user is ready. The working tree contains intentional uncommitted changes for this branch.

## Verification Checklist For Future Codex

Before saying this branch is done, run:

```bash
python3 -m pytest
python3 -m bioagent.cli doctor --config configs/system.toml --workflow configs/hermes_research_paper_workflow.yaml
```

When asking Hermes or another remote agent to verify pytest, require raw logs and provenance in the result folder:

```bash
python3 -m pytest -vv > pytest_stdout.txt 2> pytest_stderr.txt
python3 - <<'PY'
import sys
import bioagent

print(f"python_executable: {sys.executable}")
print(f"bioagent_file: {bioagent.__file__}")
PY
```

Copy the two printed provenance lines into that run's top-level `RUN_NOTES.md`, alongside the pytest exit code and summary. Keep `pytest_stdout.txt` and `pytest_stderr.txt` at the top level of the same result folder so failures include raw test output.

Then rerun or ask Hermes to rerun the five gating cases:

- PHGDH / serine starvation literature insufficiency
- PCSK9 placeholder-evidence trap
- forced RNA-seq pipeline without required inputs
- embedded antimicrobial-peptide sequence with seed BLAST databases and remote BLAST fallback
- unsupported scaffold-leakage claim

For the full workbench, run:

```bash
PATH="/home/neil/.cache/godsgate-tools/bin:$PATH" python3 scripts/run_godsgate_workbench.py --output-root /home/neil/godsgate_results/<new-folder>
```

Expected result for the eight-case workbench:

- all commands complete
- no result contains `pipeline_requested_but_not_executed`
- no result contains `No supported non-sequence pipeline branch is configured for this input type`
- TP53, SARS-CoV-2 spike, BRCA1, EGFR, and influenza HA paper runs use `sequence_pipeline_local` unless a real Galaxy route is selected
- the RNA-seq paper run reaches `nonsequence_pipeline_bulk_rnaseq` and either completes with real Galaxy outputs or blocks with a concrete Galaxy workflow/API reason

Expected result for unsupported or underpowered cases:

- final manuscript starts with `# Preprint Readiness Blocked`
- `quality_checks/submission_readiness.json` has `submission_ready: false`
- `quality_checks/submission_readiness.json` names concrete `blocking_reasons`
- `analysis/execution_summary.json` has `preprint_ready: false` and `result_mode: validation_blocked` for validation-blocked runs
- no final output contains internal scaffold markers such as `Required evidence:`, `Citations routed to this section:`, or `Missing information or review notes:`

## Do Not Regress

Do not relax the evidence or execution gates merely to produce a manuscript. For preprint-level requests, an honest block is the correct output when:

- resolved topic-specific evidence is sparse
- placeholders or search wrappers dominate the evidence pack
- a requested pipeline cannot execute
- only smoke-test BLAST databases are available and remote BLAST fallback is disabled or unavailable
- scaffold/template text would leak into the final manuscript

If a future change makes a blocked case emit a polished manuscript again, treat it as a regression.
