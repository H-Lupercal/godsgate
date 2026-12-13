# Codex Next Steps

This is the current branch handoff for Codex on `honest-preprint-gate`.

Last updated: 2026-05-31.

## Current Status

The honest preprint gate is implemented and is no longer the main blocker. Recent run evidence shows the gate is correctly blocking weak, placeholder-heavy, or under-executed preprint requests with `# Preprint Readiness Blocked` instead of producing polished manuscripts from insufficient evidence.

The current next work is Galaxy capability and data execution:

- discover and normalize Galaxy workflows and individual tools into one execution-candidate model
- stage public data with enough file hints to bind real workflow/tool inputs
- select a trusted workflow or tightly supported single-tool route when safe
- write clear plan/review artifacts when a route is plausible but not safe to auto-run
- keep blocking preprint readiness whenever literature, sequence, Galaxy, or citation evidence remains sparse

The active implementation plan is:

```text
docs/superpowers/plans/2026-05-31-galaxy-capability-discovery.md
```

## Current Run Audit

The current local audit was regenerated with:

```bash
python3 scripts/audit_godsgate_runs.py --root outputs --root debug_loops --root /home/neil/godsgate_results
```

Audit artifacts:

- `docs/run-audit.md`
- `docs/run-audit.json`

Current artifact counts:

- runs audited: 2160
- papers found: 1653
- execution summaries found: 1726
- submission readiness files found: 1621
- pipeline state files found: 1665

The top blockers are still evidence and execution quality, not manuscript formatting:

- insufficient relevant resolved sources
- placeholder-dominated evidence
- seed or non-publication BLAST databases
- missing literature/database bridge evidence
- missing independent source support
- missing pipeline prerequisites
- unavailable Galaxy API/workflows/tool mappings
- missing local Pfam/BLAST resources in some run environments

## Failure Diagnosis

### Expected Or Not Godsgate Bugs

These failed or blocked runs should not be treated as core Godsgate defects:

- Natural-language biology questions were sent to the sequence-only `run` command. Those questions belong on the research-paper path, not the low-level sequence runner.
- Bare gene symbols such as `TP53`, `BRCA1`, `APOE`, or `CFTR` appeared without organism hints. Godsgate should guide the user toward forms like `TP53 [Homo sapiens]`; a bare symbol is ambiguous.
- Invalid or gibberish accession IDs cannot be resolved by sequence databases and should produce guided input errors.
- `# Preprint Readiness Blocked` is the correct output when evidence is weak, placeholder-heavy, seed-only, or missing required execution.

### Historical Bugs Already Fixed

The audit still sees old run evidence from before recent fixes. These categories are historical unless they reappear in a fresh run:

- Optional alignment follow-up was counted as a failure.
- Natural-language prompts sent to `run` produced tracebacks instead of guided errors.
- Smoke-test BLAST hits were overclaimed as biological evidence.
- Hermes readiness was recorded from config instead of an actual probe.
- IUPAC DNA/RNA parsing and short ambiguous DNA handling were too brittle.
- Ensembl protein lookup used invalid `expand=1`.
- Scaffold/template text leaked into generated manuscripts.
- Polished manuscripts were emitted despite insufficient evidence.
- Sequence query overrides and forced-pipeline routing produced wrong or silent routes.
- Submission readiness and execution summary artifacts were not consistently synchronized after validation.

The regenerated audit shows `traceback_in_result_bundle: 0` and `sequence_novelty_language_in_final_paper: 0`, which supports the conclusion that the current gate is preventing several of the worst historical behaviors.

### Still Actionable

These are current blockers or should be verified in the next implementation pass:

- Publication-grade BLAST evidence is still missing or seed-only in many runs. Sequence novelty claims need completed remote hits, institutional databases, or user-provided curated databases.
- Hermes inference is required infrastructure for paper-producing workflows because Hermes owns manuscript intent classification. If it is unavailable, paper runs must block with `hermes_required_unavailable`; only low-level sequence function inference may use explicitly labeled heuristic fallback.
- Galaxy workflow/API/data staging is not fully operational.
- Bulk RNA-seq workflows may need trusted review and promotion before auto-run.
- The single-cell branch still lacks a supported executable Galaxy mapping.
- Public dataset candidates can lack downloadable file hints, which prevents safe staging and binding.
- Literature evidence can still be placeholder/sparse and must continue to block readiness.
- Some current run bundles report missing `Pfam-A.hmm`; verify with `doctor` before treating that as a code regression.
- Citation truth still needs manual audit before representing output as scientifically correct.

## Current Galaxy Handoff

The next useful implementation is not another manuscript-polishing pass. It is Galaxy capability execution:

1. Keep the trusted workflow registry as a preference layer.
2. Add a Galaxy capability layer that discovers workflows and individual tools.
3. Normalize candidates into one model with runnable/review-required/blocking state.
4. Bind staged public data to supported analysis contracts.
5. Auto-run only trusted or explicitly supported routes.
6. Write review artifacts for plausible but unsafe workflows or tools.
7. Block readiness honestly when no safe route exists.

The first target should remain processed bulk RNA-seq from a count matrix. Single-cell, raw FASTQ RNA-seq, microbiome, assembly, and imaging should be added one contract at a time after the bulk RNA-seq path is real.

## Verification Commands

Regenerate the run audit:

```bash
python3 scripts/audit_godsgate_runs.py --root outputs --root debug_loops --root /home/neil/godsgate_results
```

Verify docs-only changes:

```bash
git diff --stat
git diff -- docs README.md configs/style_reference.md prompts examples
git diff --name-only | grep -vE '^(docs/|README.md|configs/style_reference.md|prompts/|examples/|AGENTS.md$)'
```

The last command should print nothing. If it exits with status 1 because `grep` found no non-doc files, that is the expected docs-only result.

Optional environment snapshot:

```bash
python3 -m bioagent.cli doctor --config configs/system.toml --workflow configs/hermes_research_paper_workflow.yaml
```

Focused future checks after Galaxy capability work:

```bash
python3 -m pytest tests/test_galaxy_capabilities.py tests/test_galaxy_integration.py tests/test_galaxy_workflow_selector.py tests/test_research_workflow_executor.py tests/test_research_execution.py -q
python3 -m bioagent.cli galaxy-workflows discover --config configs/system.toml --analysis-subtype bulk_rnaseq_count_matrix --topic "bulk RNA-seq differential expression from count matrix"
python3 -m bioagent.cli show-tools --config configs/system.toml
```

Full branch verification before shipping:

```bash
python3 -m pytest -q
python3 -m bioagent.cli doctor --config configs/system.toml --workflow configs/hermes_research_paper_workflow.yaml
```

## Do Not Regress

Do not relax the evidence or execution gates merely to produce a manuscript. For preprint-level requests, an honest block is the correct output when:

- resolved topic-specific evidence is sparse
- placeholders or search wrappers dominate the evidence pack
- a requested pipeline cannot execute
- only smoke-test BLAST databases are available and remote BLAST fallback is disabled or unavailable
- Galaxy cannot stage/bind/run the needed data or workflow
- scaffold/template text would leak into the final manuscript

If a future change makes a blocked case emit a polished manuscript again, treat it as a regression.
