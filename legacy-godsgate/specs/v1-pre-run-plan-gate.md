# V1 — Pre-Run Plan-Gate (clarify → preview → confirm)

## Summary

Before any run executes, show the user — in **both** the CLI and the web app — a
clarification + execution plan + capability preview, and get confirmation. This replaces
"fire a command and run blind into a wall." It is **Phase 1** of the interactive loop; the
full iterate-on-block session (persisted Session, resume-rerun, streaming) is explicitly
**post-V1**.

The preview is assembled entirely from existing **read-only** functions — no new analysis:
`build_intent_profile` (clarifications), `build_research_plan` + `decide_execution_mode`
(what will run / what's blocked — already composed at `bioagent/controller.py:561-562`),
and `build_capability_status` (tool/DB/Galaxy readiness). It optionally folds in the A9
capability matrix and the A4 organism check when present.

## Constraints & Assumptions

1. **Planner role only / Codex executes.** This file is the complete instruction set.
2. **Pure preview.** `build_run_preview` MUST NOT execute the pipeline, write a run
   directory, or mutate any state. It only calls read-only functions.
3. **Backward compatible.** The existing `run` / `research-paper` CLI commands and the
   `POST /v1/research/runs` web endpoint keep working unchanged. The preview is an added
   step, skippable via `--yes` / `--non-interactive` (CLI) or by calling the run endpoint
   directly (web). Non-TTY input already auto-skips interactive prompts (`cli.py:778`
   `sys.stdin.isatty()`); preserve that.
4. **Graceful degradation.** The preview consumes A9 `build_capability_matrix` and the A4
   `needs_organism_disambiguation` helper **if importable**, but must work without them
   (V1 ships them in the same package; order is not guaranteed).
5. **Python 3.11+, style match** (`from __future__ import annotations`, type hints).

**Open questions:** none.

## Affected Files

- New `bioagent/research/run_preview.py` — `build_run_preview(...)`.
- Modify `bioagent/cli.py` — print the preview + confirm in the `run` and `research-paper`
  handlers; deepen `_interactive_research_intent` (`cli.py:775`) to iterate the profile's
  full `questions`; add `--yes` / `--non-interactive` flags to both subparsers.
- Modify `bioagent/app/main.py` — add `POST /v1/research/preview`.
- New `tests/test_run_preview.py`.

## Public Interfaces

```python
# bioagent/research/run_preview.py
def build_run_preview(
    topic: str,
    runtime_options: dict[str, object] | None,
    settings: Settings,
) -> dict:
    """Read-only pre-run preview. No execution, no run directory, no state mutation."""
```

Returns:
```python
{
  "intent": {                       # subset of build_intent_profile output
    "work_mode": str, "pipeline_mode": str, "primary_output": str,
    "subject_type": str, "scientific_goal": str, "organism_or_context": str | None,
  },
  "clarifications": [str],          # profile["questions"] when needs_followup, else []
  "plan": {
    "execution_mode": str,          # local_pipeline | galaxy_pipeline | literature_only | blocked
    "will_run": [str],              # steps runnable now (local tools, literature)
    "galaxy_gated": [{"step": str, "blocker": str}],
    "blocked": [{"step": str, "reason": str}],
  },
  "capability": dict,               # build_capability_status output (+ A9 matrix under "matrix" if present)
  "confirm_required": bool,         # true when clarifications OR galaxy_gated OR blocked is non-empty
}
```

Implementation of `build_run_preview`:
1. `profile = build_intent_profile(topic, runtime_options)` (`research/execution.py:98`).
2. `plan = build_research_plan(topic)` (`research/planning.py:8`).
3. `decision = decide_execution_mode(topic, plan, settings, runtime_options=runtime_options)`
   (`research/execution.py:175`).
4. `capability = build_capability_status(settings)` (`research/execution.py:378`). If
   `bioagent.galaxy_capabilities.matrix.build_capability_matrix` (A9) is importable, set
   `capability["matrix"] = build_capability_matrix(settings)`.
5. Derive `plan`:
   - `execution_mode = decision["execution_mode"]`.
   - `will_run`: when `execution_mode == "local_pipeline"`, list the ready local steps from
     `capability` (`blast_*`/`remote_blast` ready → "homology search"; `alignment.ready` →
     "alignment"; `pfam.ready` → "domain annotation"); always include "literature retrieval"
     when `profile["work_mode"] != "pipeline_only"`.
   - `galaxy_gated`: when `execution_mode == "galaxy_pipeline"` or
     `decision.get("branch") == "sequence_pipeline_galaxy"` and
     `not capability["galaxy"]["authenticated"]`, append
     `{"step": "Galaxy execution", "blocker": capability["galaxy"]["blocker"] or "auth_required"}`.
   - `blocked`: when `execution_mode == "blocked"`, map each item of
     `decision.get("blocking_issues", [])` to `{"step": "<derived>", "reason": item}`.
6. If the A4 helper `needs_organism_disambiguation(topic)`
   (`pipeline/input_parser.py`) is importable and returns True, append the organism question
   to `clarifications`.
7. `confirm_required = bool(clarifications or plan["galaxy_gated"] or plan["blocked"])`.

### CLI
- In the `run` and `research-paper` handlers, before executing, call `build_run_preview`
  and print a compact human preview:
  `Plan: will run [<…>] | Galaxy-gated [<step: blocker>] | Blocked [<step: reason>]`
  and, if `clarifications`, the questions. Deepen `_interactive_research_intent` to iterate
  every `profile["questions"]` entry (currently only 3 hardcoded prompts) using
  `_prompt_choice`/`input`. Then, if a TTY and `confirm_required` and not `--yes`, prompt
  `Proceed? [Y/n]`; on "n" abort without running.
- Add `--yes` (skip the confirm prompt) and `--non-interactive` (skip all prompts, proceed
  with inferred defaults, record `clarification_source="inferred_default"` into
  `runtime_options`). Non-TTY already implies non-interactive.

### Web
- Add to `do_POST` routing (`app/main.py:84`): `if parsed.path == "/v1/research/preview":
  self._create_preview(config_path); return`. `_create_preview` reads the JSON body (reuse
  `_runtime_options_from_payload`), builds `settings = Settings.load(config_path)`, calls
  `build_run_preview(topic, runtime_options, settings)`, and returns it as JSON. Document the
  intended flow: client `POST /v1/research/preview` → render → `POST /v1/research/runs` to
  execute. The run endpoint is unchanged.

## Error Handling

| Situation | Behavior |
|---|---|
| Blocked / ambiguous topic | `build_run_preview` returns a populated preview (blocked/clarifications), never raises. |
| `build_research_plan` / `decide_execution_mode` raise on malformed input | Caught; return a minimal preview with `plan.execution_mode="blocked"` and a single `blocked` entry naming the error. |
| `--non-interactive` with `confirm_required` | Proceed with recorded defaults (never hang); the skipped clarifications + chosen defaults are recorded in `runtime_options`. |
| A9 matrix / A4 helper not importable | Omit `capability["matrix"]` / the organism clarification; preview still valid. |

## Test Plan

`tests/test_run_preview.py` (no network; settings with mocked capability where needed):
- Local-sequence topic → `execution_mode=="local_pipeline"`, `will_run` non-empty.
- Galaxy-gated topic + unauthenticated capability → `galaxy_gated` carries
  `blocker=="api_key_missing"` (or the probe blocker).
- Bare-symbol topic (A4 helper present) → `clarifications` includes the organism question;
  `confirm_required is True`.
- **Purity:** assert `build_run_preview` creates no run directory and writes no files
  (run it in a temp cwd, assert nothing new).
- Web: `POST /v1/research/preview` returns the payload (handler test; pipeline/capability
  boundary mocked).
- CLI `--non-interactive` proceeds without prompting (monkeypatch `input` to raise if
  called).

## Acceptance Criteria

- [ ] `build_run_preview` is read-only (no execution, no run dir, no state mutation) and
      returns `intent` + `clarifications` + `plan{will_run,galaxy_gated,blocked}` +
      `capability` + `confirm_required`.
- [ ] CLI `run`/`research-paper` print the preview and confirm before executing; `--yes` /
      `--non-interactive` skip cleanly with recorded defaults; non-TTY auto-skips.
- [ ] Web exposes `POST /v1/research/preview` returning the same payload; the run endpoint
      is unchanged.
- [ ] Galaxy-gated and blocked steps show their exact blocker/reason; a 401 shows as
      gated, never as runnable.
- [ ] Degrades gracefully when the A9 matrix / A4 helper are absent.
- [ ] No regression; full suite green.
