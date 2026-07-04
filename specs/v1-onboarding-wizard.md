# V1 — Fresh-Clone Onboarding Wizard (G1)

## Summary

Add `onboard` (interactive) and `doctor --onboarding` (scriptable) so a freshly-cloned
Godsgate reaches a known-good first run. The wizard confirms config + environment +
directories, gathers connection settings (Hermes, Galaxy, NCBI, OpenAlex, BLAST mode),
runs the existing `doctor` checks plus the A9 capability matrix, offers GPU-free starter
flows, and emits a first-run report ending in either `ready_for_first_run=true` + the exact
next commands, or a prioritized blocker list. Secrets stay out of tracked files; tokens are
never printed.

## Constraints & Assumptions

1. **Planner role only / Codex executes.**
2. **Reuse, don't duplicate.** Build on `initialize_workspace`, `doctor_report`,
   `validate_environment` (`bioagent/onboarding.py:11/75/60`), and the A9
   `build_capability_matrix`. Do not re-implement `doctor`.
3. **Secrets discipline.** API keys are referenced via environment variables
   (`GODSGATE_GALAXY_BASE_API_KEY`, `GODSGATE_NCBI_API_KEY`, `GODSGATE_OPENALEX_API_KEY`) or
   a user-chosen **local ignored** config path. The wizard records *which env vars to set*,
   **never their values**, and never writes a key into a tracked config. Any token is masked
   in all output (report "set"/"not set", never the value).
4. **Scriptable.** A `--non-interactive` mode takes answers via flags / an `--answers` JSON
   file and emits the report without prompting (for CI / repeatable setup).
5. **No false readiness.** `ready_for_first_run` is true only when required checks pass; no
   starter flow is offered that implies unsupported computation.
6. **Python 3.11+, style match.**

**Open questions:** none.

## Affected Files

- Modify `bioagent/onboarding.py` — add `run_onboarding(...)`.
- Modify `bioagent/cli.py` — add an `onboard` subparser and an `--onboarding` flag on the
  `doctor` subparser; dispatch both to `run_onboarding`.
- Modify `tests/test_onboarding.py`.

## Public Interfaces

```python
# bioagent/onboarding.py
def run_onboarding(
    config_path: str | Path,
    *,
    interactive: bool = True,
    answers: dict | None = None,
    workflow_path: str | Path | None = None,
) -> dict:
    """Returns a first-run report (see schema). Never raises on a not-ready environment."""
```

Report schema:
```python
{
  "config_path": str,
  "ready_for_first_run": bool,
  "blockers": [str],                 # prioritized, named (e.g. "hermes_offline", "galaxy_api_key_missing")
  "next_commands": [str],            # exact commands to run next
  "checks": dict,                    # doctor_report output (environment/connectors/workflow)
  "capability_matrix": dict,         # A9 build_capability_matrix output
  "starter_flows": [{"name": str, "runnable": bool, "command": str, "requires": [str]}],
  "secrets": dict,                   # {"GODSGATE_GALAXY_BASE_API_KEY": "set"|"not set", ...}  -- never values
}
```

`run_onboarding` flow:
1. **Config.** If `config_path` is missing, call `initialize_workspace(config_path)` (writes
   detected binaries + starter dirs). Then `settings = Settings.load(config_path)`.
2. **Gather settings** (interactive prompts, else from `answers`/flags):
   - Hermes `base_url` + whether to start the local bridge.
   - Galaxy `url` + key source (recommend the env var, not the tracked config).
   - Optional NCBI email + key (env), optional OpenAlex key (env).
   - BLAST `remote_mode`: default `"always"` when no local nt/nr mirror is present
     (`build_capability_status` reports `blast_nt/blast_nr` not ready), else keep config.
   Apply non-secret choices (urls, email, remote_mode) to a config the user opts to write;
   keys are only ever referenced by env var name.
3. **Hermes readiness.** Probe `HermesInferenceClient(settings.hermes).readiness_probe()`.
   If offline, include blocker `"hermes_offline"` and the exact command
   `python3 -m bioagent.cli serve-hermes --config <config_path>`; if interactive and the
   user opts in, run it and poll `settings.hermes.base_url` until ready or timeout. Paper
   (manuscript) starter flows are NOT runnable until Hermes passes.
4. **Checks.** `checks = doctor_report(config_path, workflow_path)`;
   `capability_matrix = build_capability_matrix(settings)` (A9). A Galaxy 401/no-key renders
   Galaxy capabilities BLOCKED in the matrix (not a hard failure).
5. **Starter flows** (GPU-free), each marked `runnable` from the matrix/checks:
   - literature-only brief, sequence annotation demo, small protein evidence workflow,
     RNA-seq count-matrix dry run, imaging dry run. Each carries its exact `command` and
     `requires` list; `runnable=false` ones are listed but clearly gated.
6. **Verdict.** `ready_for_first_run = config valid AND Hermes ready (for paper flows) AND
   at least one starter flow runnable`. Else assemble the prioritized `blockers` +
   `next_commands`.

### CLI
- `onboard` subparser: `--config`, `--non-interactive`, `--answers <json-file>`,
  `--workflow`. Dispatch → `run_onboarding(config, interactive=not args.non_interactive,
  answers=..., workflow_path=...)`; print the report (mask secrets).
- `doctor --onboarding`: run `run_onboarding(..., interactive=False)` and print the report
  (the scriptable form).

## Error Handling

| Situation | Behavior |
|---|---|
| Hermes offline | blocker `hermes_offline` + `serve-hermes` command; paper flows blocked; not "ready". |
| No Galaxy key | Galaxy capabilities BLOCKED in the matrix; **not** a hard failure (local flows can still be ready). |
| No local BLAST DB | recommend `remote_mode="always"`; not a hard failure. |
| A token present in env | report `"set"` — never the value (mask test enforces this). |
| `--non-interactive` missing required answers | emit blocker list, `ready_for_first_run=false`, exit cleanly (no hang, no prompt). |

## Test Plan

`tests/test_onboarding.py` (mock Hermes probe + capability matrix; no network):
- `run_onboarding(interactive=False, answers=<hermes ready>)` → `ready_for_first_run=true`
  + non-empty `next_commands` + ≥1 runnable starter flow.
- Hermes-offline mock → `ready_for_first_run=false`, `blockers` contains `hermes_offline`,
  `next_commands` includes the `serve-hermes` command.
- No Galaxy key → `capability_matrix` shows Galaxy BLOCKED, but a local-only environment can
  still be `ready_for_first_run=true`.
- **Secrets mask:** set a fake token in env; assert the token value appears nowhere in the
  returned report (only `"set"`).
- CLI parser tests for `onboard` (interactive + `--non-interactive`) and `doctor
  --onboarding`.

## Acceptance Criteria

- [ ] A clean clone runs one command (`onboard` or `doctor --onboarding`) and ends with
      `ready_for_first_run=true` + exact next commands, or a prioritized blocker list naming
      missing Hermes/Galaxy/BLAST/NCBI/env requirements.
- [ ] No success state unless required checks pass; no starter flow implies unsupported
      computation.
- [ ] Secrets stay out of tracked files (env-referenced) and tokens are never printed
      (masked) — enforced by a test.
- [ ] Both interactive and `--non-interactive` modes are covered by tests.
- [ ] Reuses `doctor_report` + the A9 capability matrix; no duplication of `doctor`.
