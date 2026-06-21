# Portable Code Guard (No Device-Specific Hardcoding)

## Summary
Establish a durable, automatically-enforced behavior so that code committed to this
repository is portable: it must not hardcode paths or values that are specific to one
developer's machine (e.g. `/home/neil/...`, `/Users/<name>/...`, `C:\Users\<name>\...`).
When the repo is pushed to GitHub and cloned by another user, all code must run without
editing absolute paths.

Two deliverables:

1. A written rule in `AGENTS.md` (the durable contract every coding agent reads) telling
   all agents to write portable code and how (env vars, `Path`, `expanduser`, repo-relative
   paths).
2. An automated `pytest` guard (`tests/test_portability.py`) that scans tracked code/config
   files for device-specific absolute paths and **fails** if any **new** one is introduced.

Per the user's decision, existing/historical occurrences are **not** changed. They are
grandfathered via a baseline allowlist so the test suite stays green today while blocking any
new violation going forward.

## Constraints & Assumptions
- The repo already handles runtime config portably via environment variables
  (`GODSGATE_OUTPUT_ROOT`, `GODSGATE_NCBI_API_KEY`, etc. read through `os.environ` in
  `bioagent/config.py`), `.env.example`, and `configs/system.example.toml`
  (`configs/system.toml` is gitignored). Do **not** change that machinery.
- Tests in this repo use `unittest.TestCase` classes executed via `python3 -m pytest tests`.
  Match that style.
- Python `>=3.11` (per `pyproject.toml`). Standard library only — no new dependencies.
- `git` is available in the test environment (the project is a git repo). The test uses
  `git ls-files` to enumerate tracked files; if the working tree is not a git repo, the test
  must `skip` (not fail).
- "Code/config files" in scope are tracked files with these extensions/names:
  `*.py`, `*.sh`, `*.toml`, `*.yaml`, `*.yml`, `*.cfg`, `*.ini`, `Makefile`, `Dockerfile`,
  `Dockerfile.*`, `*.dockerfile`. Markdown (`*.md`), JSON (`*.json`), and any path matching
  `*.example.*` are **excluded** (docs/generated reports/sample configs are not executable
  code and are intentionally allowed to contain illustrative absolute paths).
- URLs that merely contain the substring `/home/` (e.g. `https://omabrowser.org/oma/home/`)
  must **not** be flagged. The detection regex is anchored so a path segment preceded by a
  word character or `:` (i.e. inside a URL/identifier) does not match.
- Baseline of currently-known, grandfathered violations in scope (verified at spec time) is
  exactly these two tracked files:
  - `scripts/audit_godsgate_runs.py` (contains `/home/neil/godsgate_results`)
  - `tmp_covacc_run.py` (contains `/home/neil/VSproj/godsgate` and `/home/neil/godsgate_results/covacc`)

## Affected Files
- **Modify**: `AGENTS.md` — add a new `## Portability` section (see exact text below).
- **Create**: `tests/test_portability.py` — the automated guard test.
- No other files are created, modified, or deleted. Do **not** edit
  `scripts/audit_godsgate_runs.py`, `tmp_covacc_run.py`, or any `docs/` file.

## Public Interfaces

### `AGENTS.md` — new section
Insert the following section immediately **after** the existing `## Safety` section (i.e. at
the end of the file), preserving a single blank line between sections:

```markdown
## Portability

- Never hardcode machine-specific absolute paths in code or config. Forbidden examples:
  `/home/<user>/...`, `/Users/<user>/...`, `C:\Users\<user>\...`, or any absolute path that
  embeds a developer's home directory or username.
- All committed code must run unchanged after another user clones the repo from GitHub.
- For filesystem locations use, in order of preference: (1) an environment variable with a
  sensible relative default (e.g. `os.environ.get("GODSGATE_OUTPUT_ROOT", "outputs")`);
  (2) a path resolved relative to the repository or module
  (`Path(__file__).resolve().parents[N] / "..."`); (3) `Path.home()` /
  `os.path.expanduser("~")` for genuine per-user locations. Never the literal home path.
- Keep secrets and per-machine values in `configs/system.toml` (gitignored) or `.env`
  (gitignored); commit only `configs/system.example.toml` and `.env.example`.
- This rule is enforced automatically by `tests/test_portability.py`, which fails CI if a new
  device-specific path is added to a tracked code/config file. To intentionally allow a single
  line (rare), append the inline marker `# portability: allow` (or `portability: allow` inside
  a comment) to that line.
```

### `tests/test_portability.py` — behavior contract
A `unittest.TestCase` named `PortabilityGuardTests` with these module-level constants and
two test methods:

- `SCAN_EXTENSIONS: tuple[str, ...]` — `(".py", ".sh", ".toml", ".yaml", ".yml", ".cfg", ".ini")`.
- `SCAN_FILENAMES: tuple[str, ...]` — `("Makefile",)`.
- `SCAN_FILENAME_PREFIXES: tuple[str, ...]` — `("Dockerfile",)` (matches `Dockerfile`,
  `Dockerfile.dev`, etc.); also treat any name ending in `.dockerfile` as in scope.
- `EXCLUDE_NAME_SUBSTRINGS: tuple[str, ...]` — `(".example.",)` (skip sample configs).
- `ALLOWLIST: frozenset[str]` — grandfathered tracked paths (repo-relative, POSIX
  separators), exactly:
  ```python
  ALLOWLIST = frozenset({
      "scripts/audit_godsgate_runs.py",
      "tmp_covacc_run.py",
  })
  ```
- `INLINE_ALLOW_MARKER: str` — `"portability: allow"`.
- Detection regexes (module-level, compiled):
  ```python
  HOME_PATH_RE = re.compile(r"(?<![:\w])/(?:home|Users)/[A-Za-z0-9._-]+")
  WINDOWS_USER_PATH_RE = re.compile(r"[A-Za-z]:\\{1,2}Users\\{1,2}[A-Za-z0-9._-]+")
  ```
- Helper functions (exact signatures):
  ```python
  def _repo_root() -> Path: ...
  def _tracked_files() -> list[str] | None: ...      # repo-relative POSIX paths; None if not a git repo
  def _in_scope(rel_path: str) -> bool: ...
  def _violations_in_text(text: str) -> list[tuple[int, str]]: ...  # (line_no, matched_str), skips lines with INLINE_ALLOW_MARKER
  ```

## Implementation Plan
1. **`AGENTS.md`**: append the `## Portability` section verbatim as specified above.
2. **`tests/test_portability.py`**, in this order:
   1. Module docstring + `from __future__ import annotations`; imports: `re`, `subprocess`,
      `unittest`, `from pathlib import Path`.
   2. Define the constants and compiled regexes above.
   3. `_repo_root()`: return `Path(__file__).resolve().parents[1]` (the `tests/` parent =
      repo root).
   4. `_tracked_files()`: run `subprocess.run(["git", "ls-files"], cwd=_repo_root(),
      capture_output=True, text=True)`. If it raises `FileNotFoundError` (no git) or returns
      a non-zero `returncode`, return `None`. Otherwise return `stdout.splitlines()` filtered
      to non-empty lines. Paths from `git ls-files` are already repo-relative with `/`
      separators.
   5. `_in_scope(rel_path)`: let `name = rel_path.rsplit("/", 1)[-1]`. Return `False` if any
      substring in `EXCLUDE_NAME_SUBSTRINGS` is in `name`. Return `True` if: the name endswith
      any `SCAN_EXTENSIONS`, OR name is in `SCAN_FILENAMES`, OR name startswith any
      `SCAN_FILENAME_PREFIXES`, OR name endswith `".dockerfile"`. Else `False`.
   6. `_violations_in_text(text)`: iterate `enumerate(text.splitlines(), start=1)`. Skip a
      line if `INLINE_ALLOW_MARKER` is in it. For each remaining line, collect every match of
      `HOME_PATH_RE` and `WINDOWS_USER_PATH_RE` as `(line_no, match.group(0))`. Return the
      list.
   7. `class PortabilityGuardTests(unittest.TestCase)` with:
      - `setUp`: `self.tracked = _tracked_files()`; if `self.tracked is None`,
        `self.skipTest("not a git repository; portability guard requires git ls-files")`.
      - `test_no_new_device_specific_paths`:
        - Build `offenders: dict[str, list[tuple[int, str]]] = {}`.
        - For each `rel` in `self.tracked` where `_in_scope(rel)` and `rel not in ALLOWLIST`:
          read the file at `_repo_root() / rel` with
          `Path(...).read_text(encoding="utf-8", errors="ignore")` (skip the file if it does
          not exist — handles race/symlink — using a `try/except (OSError, UnicodeError)`).
          Compute `_violations_in_text`; if non-empty, store under `offenders[rel]`.
        - `self.assertEqual(offenders, {}, msg=...)` where the message lists each offending
          file with its line numbers and matched strings, and instructs the author to replace
          the hardcoded path with an env var / repo-relative `Path` / `expanduser`, or to add
          `# portability: allow` for a deliberate exception. Make the message multi-line and
          actionable.
      - `test_allowlist_entries_are_still_relevant`:
        - For each `rel` in sorted `ALLOWLIST`: if `rel` not in `self.tracked`, fail with a
          message telling the maintainer to remove the now-untracked path from `ALLOWLIST`.
          Else read it and assert `_violations_in_text(...)` is non-empty, failing with a
          message telling the maintainer that the file is now clean and its `ALLOWLIST` entry
          should be removed so the baseline does not rot.
   8. Add the standard `if __name__ == "__main__": unittest.main()` footer.

## Error Handling
- **No git / not a repo**: `_tracked_files()` returns `None`; `setUp` calls `skipTest`. The
  guard never errors out the suite in non-git contexts.
- **File listed by git but missing on disk** (deleted-but-staged, broken symlink): wrap the
  read in `try/except (OSError, UnicodeError)` and skip that file.
- **Binary/undecodable content**: `read_text(..., errors="ignore")` prevents `UnicodeError`;
  regexes simply find nothing.
- **False positives from URLs** (`.../oma/home/`): prevented by the `(?<![:\w])` lookbehind in
  `HOME_PATH_RE`.
- **Deliberate exceptions**: a line containing `portability: allow` is skipped by
  `_violations_in_text`.

## Test Plan
- The new file **is** the test. It must:
  - Pass against the current tree (baseline allowlist covers the only two in-scope offenders,
    so `test_no_new_device_specific_paths` finds `offenders == {}`).
  - `test_allowlist_entries_are_still_relevant` passes because both allowlisted files are
    tracked and still contain a device path.
- Manual verification commands (run by the executor, report exact output):
  1. `python3 -m pytest tests/test_portability.py -q` → all tests pass (0 failures).
  2. Negative check (do **not** commit): temporarily append a line containing
     `path = "/home/someuser/x"` to any in-scope, non-allowlisted file (e.g. a scratch
     `bioagent/_tmp_portability_check.py`), run the test, confirm
     `test_no_new_device_specific_paths` **fails** and names that file/line, then delete the
     scratch file and confirm the test passes again.
  3. `python3 -m pytest tests -q` → full suite still green (still 318+ passing; no
     regressions introduced).
- No mocks or fixtures needed; the test reads real tracked files via `git ls-files`.

## Acceptance Criteria
- [ ] `AGENTS.md` contains a `## Portability` section with the exact rules above, placed after
      `## Safety`.
- [ ] `tests/test_portability.py` exists, is `unittest`-based, uses only the standard library.
- [ ] `HOME_PATH_RE` matches `/home/neil/...` and `/Users/alice/...` but NOT
      `https://omabrowser.org/oma/home/`.
- [ ] `ALLOWLIST` equals exactly `{"scripts/audit_godsgate_runs.py", "tmp_covacc_run.py"}`.
- [ ] In-scope detection excludes `*.md`, `*.json`, and `*.example.*` files.
- [ ] Inline `# portability: allow` suppresses a single line.
- [ ] `python3 -m pytest tests/test_portability.py -q` passes on the unmodified tree.
- [ ] Adding a new `/home/<user>/...` literal to any in-scope, non-allowlisted file makes
      `test_no_new_device_specific_paths` fail with a message naming the file and line.
- [ ] Removing an `ALLOWLIST` entry whose file still contains a violation, or whose file is
      no longer tracked, is caught by `test_allowlist_entries_are_still_relevant`.
- [ ] `python3 -m pytest tests` shows no new failures vs. the pre-change baseline.
- [ ] No files other than `AGENTS.md` and `tests/test_portability.py` are changed.
```
