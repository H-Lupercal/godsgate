# Honest Galaxy Status (reachable ≠ authenticated ≠ work executed)

## Summary

Godsgate currently treats "the Galaxy endpoint responded" as proof that Galaxy is usable. It
is not. A reachable endpoint only proves `service_reachable`; it does **not** prove the API
key is valid (`authenticated`) or that a job ran and produced evidence (`work_executed`). A
Galaxy HTTP **401** must be recorded as *blocked*, not as completed/ready/feasible.

Canonical honest status object:

```json
{
  "service_reachable": true,
  "authenticated": false,
  "work_executed": false,
  "status": "blocked",
  "blocker": "auth_required_401"
}
```

Honest wording for that case: **"Galaxy service was reachable, but no Galaxy work was
performed because authentication failed with HTTP 401."**

This spec is a **full root-cause fix** across the five layers that conflate these states, plus
a **live authenticated probe** (a `whoami`-style call) so authentication is actually verified
rather than assumed from key-presence. For post-run planning, Galaxy lands in `blocked_checks`
unless valid credentials are confirmed **and** a job runner can execute (and only counts as a
*completed* check when real work produced downloaded outputs).

## Constraints & Assumptions

1. Two Galaxy backends exist: `_BioBlendBackend` (when `bioblend` is importable) and
   `_HttpGalaxyBackend` (urllib fallback), both in `bioagent/integrations/galaxy.py`. The fix
   must work for both.
2. `/api/version` is an **unauthenticated** Galaxy endpoint — it succeeds with any/empty key.
   Authentication must be verified with an authenticated call (`/api/whoami` for HTTP;
   `instance.users.get_current_user()` for BioBlend).
3. The live probe must be **guarded** (try/except), **bounded** (short timeout, default 10s),
   and only run when the server is `enabled` and an API key is present. It must never raise
   into a run or into `build_capability_status`.
4. Routing (`decide_execution_mode` / `_galaxy_server_ready` in `bioagent/research/execution.py`)
   is config-only **by design** (decide whether to *attempt* Galaxy). **Do not** add a network
   probe to routing — leave `_galaxy_server_ready` unchanged. The honest signal flows through
   *reporting* (capability_status), *run-status*, *doctor*, and the *post-run planner*, which is
   where the misclassification harms users.
5. Backward compatibility: keep the existing `capability_status["galaxy"]["ready"]` and
   per-server `"ready"` fields (config/key-presence semantics) so existing consumers/tests keep
   working; **add** new honest fields alongside them.
6. Standard library + existing deps only. Python ≥3.11.
7. Pure, reusable classification/wording helpers live in `bioagent/integrations/galaxy.py`
   (no import cycle: `execution.py`, `validation.py`, and `post_run_verification.py` may import
   from it).
8. `bioblend` exceptions: `bioblend.ConnectionError` may expose `.status_code` and `.body`.
   Read defensively with `getattr(exc, "status_code", None)` and a regex fallback on
   `str(exc)`.

Open questions: none blocking.

## Affected Files

- **Modify** `bioagent/integrations/galaxy.py` — `GalaxyIntegrationError.status_code`; backend
  `whoami()` + timeout plumbing; `GalaxyClient.authenticated_probe()`; module-level pure
  helpers (`GALAXY_TERMINAL_OK`, `galaxy_work_executed`, `classify_galaxy_execution_status`,
  `galaxy_status_message`).
- **Modify** `bioagent/research/execution.py` — add honest galaxy fields in
  `build_capability_status`; tighten `derive_pipeline_run_status`.
- **Modify** `bioagent/validation.py` — `_check_galaxy` status must reflect authentication.
- **Modify** `bioagent/research/post_run_verification.py` — add a Galaxy execution check.
- **Modify** `tests/` — add `tests/test_galaxy_auth_status.py`; extend existing Galaxy and
  planner tests; update `test_pipeline_run_status` / `test_run_audit` expectations changed by
  the honest `derive_pipeline_run_status`.
- Do **not** modify `_galaxy_server_ready`, `decide_execution_mode` routing, or
  `galaxy_workflow_selector`.

## Public Interfaces

### `bioagent/integrations/galaxy.py`

**Structured error code**
```python
class GalaxyIntegrationError(Exception):
    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
```
In `_HttpGalaxyBackend._request_json`, the `HTTPError` branch must raise
`GalaxyIntegrationError(f"Galaxy request failed ({exc.code}): {detail or exc.reason}",
status_code=exc.code)`. Add a module helper:
```python
def _http_status_from_exception(exc: Exception) -> int | None:
    code = getattr(exc, "status_code", None)
    if isinstance(code, int):
        return code
    match = re.search(r"\b(40\d|41\d|5\d\d)\b", str(exc))
    return int(match.group(1)) if match else None
```

**Backend `whoami()`** (authenticated identity call):
- `_BioBlendBackend.whoami(self) -> dict`: `try: return dict(self.instance.users.get_current_user() or {})` and on `Exception as exc: raise GalaxyIntegrationError(f"Galaxy whoami failed: {exc}", status_code=_http_status_from_exception(exc))`.
- `_HttpGalaxyBackend.whoami(self, *, timeout: float = 60.0) -> dict`:
  `return dict(self._request_json("/api/whoami", timeout=timeout) or {})`.
- Add an optional `timeout: float = 60.0` param to `_HttpGalaxyBackend.version` and
  `_request_json` (default preserves current 60s behavior) and pass it through to
  `urllib.request.urlopen(request, timeout=timeout)`. BioBlend `version()` ignores the timeout
  (documented in a comment).

**`GalaxyClient.authenticated_probe(self, *, timeout: float = 10.0) -> dict[str, Any]`** —
returns a dict with keys `server_name, service_reachable, authenticated, status_code, blocker,
detail`:
1. If `not self.settings.enabled`: `{service_reachable: False, authenticated: False,
   status_code: None, blocker: "galaxy_disabled", detail: "Galaxy integration is disabled."}`.
2. Probe reachability: `try: payload = self._backend.version()` (pass `timeout` for the HTTP
   backend). On exception → `{service_reachable: False, authenticated: False,
   status_code: _http_status_from_exception(exc), blocker: "service_unreachable",
   detail: f"Galaxy API probe failed: {exc}"}`.
3. `service_reachable = True`. If `not self.settings.api_key.strip()`:
   `{service_reachable: True, authenticated: False, status_code: None,
   blocker: "api_key_missing", detail: "Galaxy API key is not configured."}`.
4. Authenticated call: `try: identity = self._backend.whoami(timeout=timeout)` (BioBlend: no
   timeout kwarg — call `self._backend.whoami()`; branch on backend type or accept **kwargs).
   - On `GalaxyIntegrationError as exc` (or generic): `code = exc.status_code or
     _http_status_from_exception(exc)`; if `code in (401, 403)`:
     `blocker = f"auth_required_{code}"`, `authenticated = False`; else
     `blocker = "auth_probe_failed"`. detail = str(exc).
   - On success: if `identity` has a truthy `id`/`username`/`email` →
     `authenticated = True, blocker = None, detail = f"Authenticated as
     {identity.get('username') or identity.get('email') or identity.get('id')}."`; if empty
     dict → `authenticated = False, blocker = "auth_required_401",
     detail = "Galaxy /api/whoami returned no identity (anonymous)."`.
   - Always `status_code` = the resolved code (or None).

**Pure classifier + helpers** (module-level):
```python
GALAXY_TERMINAL_OK = {"ok"}

def galaxy_work_executed(galaxy_jobs: list[dict] | None) -> bool:
    """True iff at least one job reached terminal state 'ok' AND produced downloaded outputs."""
    for job in list(galaxy_jobs or []):
        state = str((job or {}).get("state", "")).strip().lower()
        downloaded = (job or {}).get("downloaded_outputs")
        if state in GALAXY_TERMINAL_OK and bool(downloaded):
            return True
    return False

def classify_galaxy_execution_status(probe: dict | None, galaxy_jobs: list[dict] | None) -> dict:
    """Combine an authenticated_probe()-shaped dict + recorded jobs into the honest 5-field
    object plus 'detail' and 'message'. Tolerates missing probe keys (old artifacts)."""
```
`classify_galaxy_execution_status` rules:
- `probe = dict(probe or {})`; `work_executed = galaxy_work_executed(galaxy_jobs)`.
- `service_reachable = bool(probe.get("service_reachable", probe.get("reachable")))`.
- `authenticated = bool(probe.get("authenticated"))`.
- `blocker = probe.get("blocker")`; `detail = str(probe.get("detail") or "")`.
- Status resolution (priority order):
  - probe empty / missing both `service_reachable` and `authenticated` keys → if `work_executed`:
    `status="completed"`, `authenticated=True`, `service_reachable=True`; else
    `status="blocked"`, `blocker = blocker or "galaxy_status_unknown"`.
  - not `service_reachable` → `status="blocked"`, `blocker = blocker or "service_unreachable"`.
  - not `authenticated` → `status="blocked"`, `blocker = blocker or "auth_required_401"`.
  - `authenticated` and `work_executed` → `status="completed"`, `blocker=None`.
  - `authenticated` and not `work_executed` → `status="ready"`, `blocker=None`.
- Return `{service_reachable, authenticated, work_executed, status, blocker, detail,
  "message": galaxy_status_message(...)}`.

```python
def galaxy_status_message(status_obj: dict) -> str: ...
```
Exact wording by `(status, blocker)`:
- `blocker == "auth_required_401"` → `"Galaxy service was reachable, but no Galaxy work was performed because authentication failed with HTTP 401."`
- `blocker == "auth_required_403"` → same sentence with `HTTP 403`.
- `blocker == "api_key_missing"` → `"Galaxy service was reachable, but no Galaxy work was performed because no API key is configured."`
- `blocker == "service_unreachable"` → `"Galaxy service was not reachable: {detail}".rstrip(': ')` (fallback `"Galaxy service was not reachable."`).
- `blocker == "galaxy_disabled"` → `"Galaxy integration is disabled."`
- `blocker == "galaxy_status_unknown"` → `"Galaxy status could not be determined from recorded artifacts; treating it as not executed."`
- `status == "ready"` → `"Galaxy is reachable and authenticated, but no Galaxy work has been executed yet."`
- `status == "completed"` → `"Galaxy executed at least one job to completion and produced downloaded outputs."`
- default → `"Galaxy status: {status}."`

### `bioagent/research/execution.py`

**`build_capability_status`** — galaxy section (replace lines 415-433): keep `configured` and
`ready` as-is; add a guarded probe + honest fields. Add near the top of the function (mirroring
`hermes_probe`):
```python
from bioagent.integrations.galaxy import GalaxyClient, classify_galaxy_execution_status

def _galaxy_probe(server_settings, name):
    try:
        return GalaxyClient(server_settings, server_name=name).authenticated_probe()
    except Exception as exc:  # never break capability status
        return {"service_reachable": False, "authenticated": False, "status_code": None,
                "blocker": "probe_error", "detail": f"Galaxy probe error: {exc}"}
```
Per-server payload gains: `"service_reachable"`, `"authenticated"`, `"status"`, `"blocker"`,
`"detail"` from `classify_galaxy_execution_status(_galaxy_probe(server, name), [])` (jobs empty
at capability-build time — `work_executed` is decided later from `galaxy_jobs`). Aggregate
galaxy-level adds `"authenticated": any(server authenticated)`, `"service_reachable": any(...)`,
`"status"`: `"ready"` if any authenticated else the most-blocking single status, and `"blocker"`:
the first non-null server blocker when none authenticated. Probe only servers with
`server.enabled`; for disabled servers set the disabled status without a network call.

**`derive_pipeline_run_status`** (lines 69-94) — make "executed" honest:
```python
from bioagent.integrations.galaxy import galaxy_work_executed   # top of module

jobs_ran = galaxy_work_executed(galaxy_jobs)   # was: len(galaxy_jobs) > 0
executed = jobs_ran or (
    execution_mode == "local_pipeline" and executable and contract_status != "not_executable"
)
```
Rationale: a `galaxy_pipeline` run is only `PIPELINE_EXECUTED` when a real job reached `state
== "ok"` with downloaded outputs; `local_pipeline` keeps its existing heuristic. A bare/queued
or 401-failed Galaxy submission no longer masquerades as executed.

### `bioagent/validation.py` — `_check_galaxy`

The check status must reflect authentication, not the unauthenticated `/api/version`. The
existing `_classify_galaxy_probe(probe, catalog_probe)` already computes `reachable`,
`auth_ok`, `catalog_ok`, `empty_catalog`, `failure_category` (`"auth"` on 401/403). Wire it in:
```python
discovery = _classify_galaxy_probe(probe, catalog_probe)
if not server_settings.enabled:
    status = "skipped"
elif discovery.get("reachable") and discovery.get("auth_ok") and discovery.get("catalog_ok"):
    status = "ok"
else:
    status = "warning"
detail = _galaxy_check_detail(probe, catalog_probe, discovery)   # honest sentence
```
Add `_galaxy_check_detail(...)` returning: on `failure_category == "auth"` →
`"Galaxy endpoint responded but authentication failed (HTTP 401/403); no Galaxy work is
possible until a valid API key is configured."`; on unreachable → the probe detail; on
`empty_catalog` → existing catalog detail; on ok → `f"{probe['detail']} {catalog_probe.get('detail','')}"`.
Add `service_reachable`/`authenticated` to `metadata`. Apply the same status logic to the
legacy (no-`galaxy_servers`) branch. Status stays `"warning"` (not `"failed"`) so the optional,
non-required Galaxy check never hard-fails the doctor — but it is **no longer `"ok"` on a 401**.

### `bioagent/research/post_run_verification.py`

Add a Galaxy execution check:
- Constant `CHECK_GALAXY = "galaxy_workflow_execution"`.
- `READINESS_CONTRIBUTION[CHECK_GALAXY] = "pipeline_execution"`.
- `CANDIDATE_TOOLS[CHECK_GALAXY] = ["Galaxy workflow/tool execution (valid API key + reachable server required)"]`.
- Extend `PostRunVerificationInputs` with `galaxy_jobs: list[dict] = field(default_factory=list)`
  (import `field` from `dataclasses`). Populate it in both collectors:
  `collect_inputs_from_run_dir` → `_read_json(analysis / "galaxy_jobs.json", [])`;
  `collect_inputs_from_context` → `[_dict(j) for j in (getattr(context, "galaxy_jobs", []) or [])]`.
- Helper `_galaxy_required(inputs) -> bool`: True if any of —
  `galaxy_work_executed`-irrelevant **presence** of `inputs.galaxy_jobs`;
  `"galaxy"` substring in `str(execution_decision.route/branch)` or
  `str(execution_summary.route/branch)`; or
  (`run_kind == "non_sequence"` and `bool(execution_decision.get("needs_pipeline") or
  execution_summary.get("needs_pipeline"))` and `_dict(capability_status.get("galaxy")).get("configured")`).
- Helper `_galaxy_status(inputs) -> dict`:
  `classify_galaxy_execution_status(_dict(inputs.capability_status.get("galaxy")), inputs.galaxy_jobs)`.
  (The galaxy capability sub-dict now carries `service_reachable`/`authenticated`/`blocker`.)
- In `build_post_run_verification_plan`, after computing `required_checks`, `if not _thin_inputs
  and _galaxy_required(inputs): required_checks.add(CHECK_GALAXY)`.
- In `_check_completed`: `if check == CHECK_GALAXY: return _galaxy_status(inputs)["status"] == "completed"`.
- In `_classify_check`, handle `CHECK_GALAXY` before the NO_TOOL/REAL_TOOL branches:
  ```python
  if check == CHECK_GALAXY:
      st = _galaxy_status(inputs)
      if st["status"] == "completed":
          return {"state": "completed", "artifact": "analysis/galaxy_jobs.json"}
      if st["status"] == "ready":   # authenticated, runner exists, no work yet
          return {"state": "feasible", "expected_artifacts": ["analysis/galaxy_jobs.json"], "inputs_available": True}
      return {"state": "blocked", "blocked_by": st.get("blocker") or "galaxy_unavailable"}
  ```
- `_artifact_for_check(CHECK_GALAXY)` → `"analysis/galaxy_jobs.json"`.
- In `_status_reasons`, when `CHECK_GALAXY` is required and not completed, append
  `galaxy_status_message(_galaxy_status(inputs))`.
- Import at top: `from bioagent.integrations.galaxy import (classify_galaxy_execution_status,
  galaxy_status_message, galaxy_work_executed)`.

Result: a 401 Galaxy run yields `CHECK_GALAXY` in `missing_checks` (reason_missing
`auth_required_401`) and `blocked_checks` (`blocked_by="auth_required_401"`), the honest
sentence in `status_reason`, and never `completed_checks`/`feasible_next_checks`.

## Implementation Plan

1. `galaxy.py`: `GalaxyIntegrationError.status_code`; `_request_json` sets it +
   `timeout` param; `version`/`whoami` (+timeout) on both backends; `_http_status_from_exception`;
   `authenticated_probe`; `GALAXY_TERMINAL_OK`, `galaxy_work_executed`,
   `classify_galaxy_execution_status`, `galaxy_status_message`.
2. `execution.py`: import the helpers; add `_galaxy_probe` + honest fields in
   `build_capability_status`; tighten `derive_pipeline_run_status`.
3. `validation.py`: rewrite `_check_galaxy` status logic + `_galaxy_check_detail`.
4. `post_run_verification.py`: add `CHECK_GALAXY`, inputs field + collectors, helpers, and the
   `_classify_check`/`_check_completed`/`_status_reasons`/required-set wiring.
5. Tests (see Test Plan).
6. Run targeted tests, then full suite; update `test_pipeline_run_status`/`test_run_audit`
   expectations to the honest behavior; report exact output.

Steps 1 is a prerequisite for 2–4. Steps 2, 3, 4 are independent of each other.

## Error Handling

- `authenticated_probe` and `_galaxy_probe` never raise (full try/except); on any failure they
  return a `service_reachable=False`/`authenticated=False` object with a `blocker`.
- The live probe uses a bounded timeout (default 10s) so an unreachable server cannot hang
  `build_capability_status`.
- `classify_galaxy_execution_status` tolerates missing probe keys (old `capability_status.json`)
  → `galaxy_status_unknown` (blocked) unless real work is evidenced.
- HTTP status detection prefers the structured `status_code`; falls back to regex on the
  message. BioBlend errors without a code → `auth_probe_failed` (blocked), never silently ok.
- The planner wraps galaxy classification in the existing run-level try/except; a malformed
  `galaxy_jobs.json` (`_read_json` default `[]`) degrades to `work_executed=False`.

## Test Plan

`tests/test_galaxy_auth_status.py` (new) + extensions, `unittest.TestCase`, std-lib + existing
fakes. Use fake backends/monkeypatched `version`/`whoami` (no network).

**Probe & classifier (galaxy.py):**
1. `version` ok + `whoami` raises `GalaxyIntegrationError(status_code=401)` →
   `authenticated_probe` returns `service_reachable=True, authenticated=False,
   blocker="auth_required_401"`.
2. `version` raises → `service_reachable=False, blocker="service_unreachable"`.
3. `whoami` returns `{"id":"u1","username":"x"}` → `authenticated=True, blocker=None`.
4. enabled but empty key → `blocker="api_key_missing"`, no `whoami` call made.
5. `GalaxyIntegrationError` from `_request_json` on a 401 `HTTPError` carries `status_code==401`
   (drive via a fake opener / monkeypatched `urlopen` raising `urllib.error.HTTPError(code=401)`).
6. `galaxy_work_executed`: job `{state:"ok", downloaded_outputs:{"x":"/p"}}` → True;
   `{state:"queued"}` → False; `{state:"ok", downloaded_outputs:{}}` → False.
7. `classify_galaxy_execution_status`:
   - probe auth-false 401 + no jobs → `status="blocked"`, the 5 fields match the canonical JSON.
   - probe authenticated + ok job w/ outputs → `status="completed"`.
   - probe authenticated + no jobs → `status="ready"`.
   - empty probe + ok job → `status="completed"`; empty probe + no jobs →
     `status="blocked", blocker="galaxy_status_unknown"`.
8. `galaxy_status_message` for the 401 case equals exactly:
   `"Galaxy service was reachable, but no Galaxy work was performed because authentication failed with HTTP 401."`

**capability_status (execution.py):** monkeypatch `GalaxyClient.authenticated_probe` to return a
401 object → `build_capability_status(settings)["galaxy"]["authenticated"] is False`,
`["galaxy"]["status"] == "blocked"`, `["galaxy"]["blocker"] == "auth_required_401"`, while
legacy `["galaxy"]["ready"]` retains its key-presence value.

**derive_pipeline_run_status (execution.py):**
9. galaxy_jobs `[{state:"queued"}]`, mode `galaxy_pipeline`, executable True →
   **not** `PIPELINE_EXECUTED` (expect `PIPELINE_SKIPPED`/`PIPELINE_BLOCKED` per other fields).
10. galaxy_jobs `[{state:"ok", downloaded_outputs:{"x":"/p"}}]` → `PIPELINE_EXECUTED`.
11. local_pipeline executable, no galaxy_jobs → still `PIPELINE_EXECUTED` (unchanged heuristic).
    Update any existing `test_pipeline_run_status`/`test_run_audit` cases that assumed
    `len(galaxy_jobs)>0` ⇒ executed to the honest expectation.

**doctor (validation.py):**
12. `_check_galaxy` with a probe whose catalog returns 401 (auth) → the `galaxy.<server>` check
    `status != "ok"` (is `"warning"`) and `detail` mentions authentication failure;
    `metadata["authenticated"] is False`. A fully authenticated+catalog-ok probe → `status=="ok"`.

**post-run planner (post_run_verification.py):**
13. Inputs: `capability_status={"galaxy":{"configured":True,"service_reachable":True,
    "authenticated":False,"blocker":"auth_required_401"}}`, `execution_decision={"branch":
    "dynamic_galaxy"}`, `galaxy_jobs=[]`, `run_kind` non-sequence → `CHECK_GALAXY` in
    `blocked_checks` with `blocked_by="auth_required_401"`, present in `missing_checks`,
    **absent** from `completed_checks` and `feasible_next_checks`; the 401 sentence appears in
    `status_reason`.
14. Same but `authenticated:True`, `galaxy_jobs=[]` → `CHECK_GALAXY` in `feasible_next_checks`
    (`auto_runnable=False`).
15. `galaxy_jobs=[{state:"ok",downloaded_outputs:{"de":"/p"}}]`, authenticated True →
    `CHECK_GALAXY` in `completed_checks`.
16. A sequence/protein run with no Galaxy involvement → `CHECK_GALAXY` not required (absent from
    all buckets).

No network, no live services in any test.

## Acceptance Criteria

- [ ] A Galaxy **401** anywhere (probe, capability_status, planner) is recorded as
      `{service_reachable:true, authenticated:false, work_executed:false, status:"blocked",
      blocker:"auth_required_401"}` with the exact honest sentence.
- [ ] `authenticated` is determined by a **live authenticated call** (`whoami` /
      `get_current_user`), not by key-presence or the unauthenticated `/api/version`.
- [ ] The live probe is guarded, bounded (≤10s default), only runs when enabled+key present, and
      never raises into a run or `build_capability_status`.
- [ ] `capability_status["galaxy"]` gains `service_reachable`/`authenticated`/`status`/`blocker`;
      existing `configured`/`ready` are unchanged.
- [ ] `derive_pipeline_run_status` returns `PIPELINE_EXECUTED` for a Galaxy run **only** when a
      job reached `state=="ok"` with downloaded outputs; local_pipeline behavior is unchanged.
- [ ] `_check_galaxy` is **no longer `"ok"`** when authentication failed; its detail states the
      auth failure; the check remains non-required (status `"warning"`, never silently `"ok"`).
- [ ] The post-run planner places Galaxy in `blocked_checks` (not `completed`/`feasible`) on a
      401/unreachable/missing-key; `feasible` only when authenticated + runner available;
      `completed` only when work produced downloaded outputs.
- [ ] Routing (`_galaxy_server_ready`) is unchanged (still config-only).
- [ ] `python3 -m pytest tests/test_galaxy_auth_status.py tests/test_galaxy_integration.py
      tests/test_galaxy_doctor_diagnostics.py tests/test_post_run_verification_planner.py
      tests/test_pipeline_run_status.py -q` passes; full `python3 -m pytest tests` shows no new
      failures vs. baseline (with the honest run-status expectations updated).
- [ ] No new third-party dependencies; helpers are pure and importable without cycles.
```
