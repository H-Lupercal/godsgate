# Harden Literature Connectors Against Throttling

## Summary

Large or concurrent research-paper runs lose literature evidence because the
literature connectors (PubMed, Europe PMC, Crossref, OpenAlex, and the
HTML-preview connectors for bioRxiv/medRxiv/Research Square) call public APIs
with **no contact identification, no API key, and no rate-limiting or retry**.
When NCBI E-utilities (and the other hosts) throttle a burst of requests they
return HTTP 429/5xx; `safe_http_call` swallows that into `None`, and each
connector silently falls back to a `seed_placeholder` record. The validators
then block the run with `placeholder_dominated_evidence` /
`minimum_relevant_resolved_sources`, so a perfectly answerable topic produces
`# Preprint Readiness Blocked`.

This change threads the configured `[retrieval].email` and a new optional NCBI
API key into every literature request, sends a polite `tool`/`mailto`/User-Agent
identity, and routes all literature HTTP calls through a shared, host-keyed,
in-process rate limiter with retry-and-exponential-backoff that honors
`Retry-After`. It also surfaces a `doctor` check and a per-run environment
warning when the NCBI contact email is missing or a placeholder. The goal is to
stop transient throttling from being silently converted into placeholder
evidence; it does **not** relax any evidence gate.

## Constraints & Assumptions

- **Scope is the literature connectors only.** `bioagent/integrations/ncbi.py`
  (`NCBIClient`, the gene/protein/sequence *database* bridge) is **out of scope**
  for this spec — see "Out of Scope / Follow-up". The new rate limiter is
  host-keyed so `NCBIClient` can adopt it later and share the same `eutils` budget.
- **Backward-compatible signatures.** `build_literature_connectors()`,
  `fetch_literature_sources(query, *, max_results_per_connector=3)`,
  `LiteratureConnector.fetch(query)`, and `connector.fetch_many(query, max_results)`
  MUST keep working with their current arguments. New parameters are optional with
  defaults that reproduce today's behavior (no email, no key).
- **Preserve test mock points.** Existing tests patch
  `bioagent.research.literature_connectors.http_get_json` (and `http_get_text`).
  Connectors MUST continue to call the module-level names `http_get_json` /
  `http_get_text` inside `literature_connectors.py` so those patches still take
  effect. The new retry/throttle helper MUST invoke a caller-supplied thunk that
  closes over those module-level names — the helper itself must NOT import
  `http_get_json`/`http_get_text`.
- **Failure still degrades to placeholder.** After retries are exhausted, the
  request helper returns `None`, and the connector's existing
  `[_placeholder_payload(...)]` fallback path is preserved unchanged. No new
  exceptions may escape `fetch`/`fetch_many`.
- **Rate limiting is in-process only.** It coordinates requests within a single
  Python process (one run). Cross-process coordination across concurrent CLI
  invocations is explicitly out of scope; transient cross-process 429s are
  handled by retry/backoff, not prevention.
- **NCBI API key config home (decided):** new field `[retrieval].ncbi_api_key`
  in TOML, with env override `GODSGATE_NCBI_API_KEY` that wins over the TOML value
  (mirrors the existing `GODSGATE_GALAXY_BASE_API_KEY` pattern in
  `_apply_environment_overrides`).
- **Placeholder email handling (decided):** an email that is empty or matches a
  placeholder pattern (`you@example.com`, or any address ending in
  `@example.com` / `@example.org` / `@example.net`, or containing `localhost`)
  is treated as **unset** — its `email`/`mailto` query param and the `mailto:` in
  the User-Agent are omitted — and a warning is surfaced.
- **`tool` name** sent to NCBI is the hardcoded constant `"godsgate"` (no config
  field).
- **No new third-party dependencies.** Use only the standard library
  (`urllib`, `json`, `time`, `threading`, `re`). The project uses Python 3.10+
  dataclasses and `from __future__ import annotations`.
- **Unit tests must not hit the network.** All HTTP is mocked; the live behavior
  is asserted via captured request URLs/headers.

Open questions: none. All four design decisions were resolved with the user
(config home, throttle scope, doctor surfacing, placeholder handling).

## Affected Files

Create:
- `bioagent/integrations/http_client.py` — rate limiter + retry helpers +
  `is_placeholder_email`.
- `tests/test_http_client.py` — unit tests for the limiter and retry helpers.
- `tests/test_config.py` — unit test for `GODSGATE_NCBI_API_KEY` env override and
  `is_placeholder_email`.

Modify:
- `bioagent/config.py` — add `RetrievalSettings.ncbi_api_key`; read
  `GODSGATE_NCBI_API_KEY` in `_apply_environment_overrides`.
- `bioagent/research/literature_connectors.py` — add `NetworkIdentity`; thread it
  through `build_literature_connectors` / `fetch_literature_sources` and every
  connector; route all HTTP through the new helper with identity params + headers.
- `bioagent/research/sources.py` — add optional `settings` param to
  `build_literature_sources`; build a `NetworkIdentity` and pass it down.
- `bioagent/workflow/executor.py` — pass `settings=self.pipeline.settings` at the
  two `build_literature_sources(...)` call sites; add/persist the
  `ncbi_contact_missing` settings-level environment warning for both
  research-paper and sequence workflows.
- `bioagent/controller.py` — pass `settings=self.settings` to
  `build_literature_sources` in `search_literature`.
- `bioagent/validation.py` — add `_check_ncbi_identity` and append it in
  `validate_environment`.
- `configs/system.toml` — add `ncbi_api_key = ""` under `[retrieval]`.
- `configs/system.example.toml` — add `ncbi_api_key = ""` under `[retrieval]`.
- `.env.example` — add `GODSGATE_NCBI_API_KEY=` line.
- `tests/test_literature_connectors.py` — add identity-threading tests; add a
  `setUp` that no-ops sleep and resets limiters.
- `tests/test_onboarding.py` — add a test for the new `retrieval.ncbi_identity`
  doctor check.

Delete: none.

## Public Interfaces

### `bioagent/integrations/http_client.py` (new)

```python
from __future__ import annotations
import json, re, threading, time
import urllib.error
from typing import Any, Callable

RETRYABLE_STATUS: frozenset[int] = frozenset({429, 500, 502, 503, 504})

# Per-host minimum seconds between requests within one process.
DEFAULT_MIN_INTERVAL_SECONDS: float = 0.5
NCBI_MIN_INTERVAL_SECONDS: float = 0.35          # ~3 req/s without an API key
NCBI_MIN_INTERVAL_SECONDS_WITH_KEY: float = 0.11  # ~10 req/s with an API key

_PLACEHOLDER_EMAIL_RE = re.compile(r"@(example)\.(com|org|net)$", re.IGNORECASE)

def is_placeholder_email(value: str | None) -> bool:
    """True when email is missing or an obvious placeholder (treat as unset)."""

class RateLimiter:
    """Thread-safe per-host minimum-interval gate using a monotonic clock."""
    def __init__(self) -> None: ...
    def acquire(self, min_interval: float) -> None: ...

def get_host_limiter(host: str) -> RateLimiter:
    """Return the process-global RateLimiter for host, creating it if needed."""

def reset_rate_limiters() -> None:
    """Clear the process-global limiter registry (test hook)."""

def request_json(
    call: Callable[[], Any],
    *,
    host: str,
    min_interval: float,
    attempts: int = 3,
    base_backoff: float = 1.0,
) -> Any | None:
    """Throttle on host, invoke call(), retry on RETRYABLE_STATUS / transient
    network errors with exponential backoff honoring Retry-After. Return call()'s
    result, or None when all attempts fail."""

def request_text(
    call: Callable[[], str],
    *,
    host: str,
    min_interval: float,
    attempts: int = 3,
    base_backoff: float = 1.0,
) -> str | None:
    """Same contract as request_json for text responses."""
```

Behavioral details:
- `RateLimiter.acquire(min_interval)`: under a `threading.Lock`, compute
  `wait = last_ts + min_interval - time.monotonic()`; if `wait > 0`, call
  `time.sleep(wait)`; then set `last_ts = time.monotonic()`. First call for a host
  never sleeps (initial `last_ts = 0.0`). MUST reference module-level
  `time.sleep` / `time.monotonic` so tests can patch
  `bioagent.integrations.http_client.time`.
- `request_json` / `request_text` loop `attempt` in `1..attempts`:
  1. `get_host_limiter(host).acquire(min_interval)`.
  2. `try: return call()`.
  3. `except urllib.error.HTTPError as exc`: if `exc.code in RETRYABLE_STATUS and
     attempt < attempts`: sleep `_retry_after(exc)` if present else
     `base_backoff * 2 ** (attempt - 1)`, then continue; otherwise `return None`.
  4. `except (urllib.error.URLError, TimeoutError, ValueError,
     json.JSONDecodeError)`: if `attempt < attempts`: sleep
     `base_backoff * 2 ** (attempt - 1)`, continue; otherwise `return None`.
  5. After the loop, `return None`.
- `_retry_after(exc)` (module-private): read
  `getattr(exc, "headers", None).get("Retry-After")` when headers are present;
  return `int(value)` when it is all digits, else `None`. (HTTP-date form is not
  parsed.)

### `bioagent/research/literature_connectors.py` (new dataclass + threaded params)

```python
@dataclass(frozen=True)
class NetworkIdentity:
    email: str | None = None        # cleaned: None when missing/placeholder
    ncbi_api_key: str | None = None # None when empty
    tool: str = "godsgate"

    @classmethod
    def from_settings(cls, settings: "Settings | None") -> "NetworkIdentity": ...
```

- `NetworkIdentity.from_settings(settings)`: if `settings is None` return
  `NetworkIdentity()`. Else `email = settings.retrieval.email`;
  `email = None if is_placeholder_email(email) else email.strip()`;
  `ncbi_api_key = (settings.retrieval.ncbi_api_key or "").strip() or None`.
- Add a field to the existing `LiteratureConnector` dataclass, **as the last
  field** (after `doi_prefix`), so positional construction in
  `build_literature_connectors` is unaffected:
  `identity: NetworkIdentity = field(default_factory=NetworkIdentity)`
  (requires `from dataclasses import field`).
- `build_literature_connectors(identity: NetworkIdentity | None = None) ->
  list[LiteratureConnector]`: build the list exactly as today, then set
  `connector.identity = identity or NetworkIdentity()` on each before returning
  (or pass `identity=` into each constructor). Default `None` ⇒ empty identity ⇒
  current behavior.
- `fetch_literature_sources(query, *, max_results_per_connector=3,
  identity: NetworkIdentity | None = None) -> list[SourceRecord]`: pass
  `identity` into `build_literature_connectors(identity)`.
- New module-private helpers:
  - `_user_agent(identity) -> str`: `"godsgate/1.0"` when `identity.email is
    None`, else `f"godsgate/1.0 (mailto:{identity.email})"`.
  - `_headers(identity) -> dict[str, str]`: `{"User-Agent": _user_agent(identity)}`.
  - `_host_of(url) -> str`: `urllib.parse.urlparse(url).hostname or ""`.

### `bioagent/research/sources.py`

```python
def build_literature_sources(
    topic: str,
    *,
    context: str | None = None,
    evidence_contract: EvidenceContract | None = None,
    settings: Settings | None = None,   # NEW
) -> list[SourceRecord]:
```
Build `identity = NetworkIdentity.from_settings(settings)` once and pass
`identity=identity` to every `fetch_literature_sources(query,
max_results_per_connector=3, identity=identity)` call (the loop at current
line ~94). All other behavior unchanged. Import `NetworkIdentity` from
`bioagent.research.literature_connectors`.

### `bioagent/config.py`

- In `RetrievalSettings` (currently lines 19–28), add after `email`:
  `ncbi_api_key: str = ""`.
- In `_apply_environment_overrides` (currently starts line 472), after the
  existing Galaxy block and before `return settings`, add:
  ```python
  ncbi_api_key = os.environ.get("GODSGATE_NCBI_API_KEY", "").strip()
  if ncbi_api_key:
      settings.retrieval.ncbi_api_key = ncbi_api_key
  ```
  (`settings_to_toml` already serializes the whole `[retrieval]` dataclass, so the
  new field round-trips automatically.)

### `bioagent/validation.py`

```python
def _check_ncbi_identity(settings: Settings) -> EnvironmentCheck: ...
```
Append `checks.append(_check_ncbi_identity(settings))` in `validate_environment`
immediately after the existing `checks.append(_check_local_mirror(settings))`
(current line 18). Import `is_placeholder_email` from
`bioagent.integrations.http_client`.

Expected check behavior:
- `status="warning"` when `is_placeholder_email(settings.retrieval.email)` is true,
  even if an API key is configured, because NCBI still expects a real contact.
- `status="ok"` when a real contact email is configured; the API key is optional.
- Metadata includes `email_configured`, `api_key_configured`,
  `effective_rate_per_second`, and `limiter_min_interval_seconds`.
  `effective_rate_per_second` is the NCBI policy-facing budget (`10` with an API
  key, `3` without), while `limiter_min_interval_seconds` reports the actual
  conservative limiter constant (`0.11` / `0.35`).

### Env vars

- `GODSGATE_NCBI_API_KEY` (new) — optional NCBI E-utilities API key; overrides
  `[retrieval].ncbi_api_key` when set and non-empty.

## Implementation Plan

Steps 1, 2, and 6 are independent and may be done in parallel; 3–5 depend on 1–2;
7–8 depend on 3; 9 (tests) depends on all.

1. **Config** (`config.py`): add `RetrievalSettings.ncbi_api_key = ""`; add the
   `GODSGATE_NCBI_API_KEY` read in `_apply_environment_overrides`. Add
   `ncbi_api_key = ""` to `[retrieval]` in `configs/system.toml` and
   `configs/system.example.toml`. Add `GODSGATE_NCBI_API_KEY=` to `.env.example`.
2. **HTTP client** (`http_client.py`): implement `is_placeholder_email`,
   `RateLimiter`, `get_host_limiter`, `reset_rate_limiters`, `_retry_after`,
   `request_json`, `request_text`, and the interval constants, per Public
   Interfaces.
3. **Connectors** (`literature_connectors.py`):
   - Add `NetworkIdentity` (+ `from_settings`) and the `identity` field on
     `LiteratureConnector`.
   - Add `_user_agent`, `_headers`, `_host_of`.
   - Thread `identity` through `build_literature_connectors` and
     `fetch_literature_sources`.
   - Replace every `safe_http_call(http_get_json, url, timeout=10)` and
     `safe_http_call(http_get_text, url, timeout=10)` call with the new helper,
     passing a thunk that closes over the module-level `http_get_json` /
     `http_get_text` and the identity headers. The thunk MUST call
     `http_get_json` / `http_get_text` directly, not through `safe_http_call`;
     otherwise `safe_http_call` will swallow `HTTPError`/`URLError` before the new
     retry helper can observe and retry them. Per connector:
     - **PubMed** (`fetch_many`): build `esearch`/`esummary` query dicts, then add
       `tool="godsgate"`, and `email`/`api_key` only when present (helper
       `_eutils_params`). Call via `request_json(lambda: http_get_json(url,
       timeout=10, headers=_headers(self.identity)), host="eutils.ncbi.nlm.nih.gov",
       min_interval=NCBI_MIN_INTERVAL_SECONDS_WITH_KEY if self.identity.ncbi_api_key
       else NCBI_MIN_INTERVAL_SECONDS)`.
     - **Europe PMC**: add `email` query param when present; `request_json(...,
       host="www.ebi.ac.uk", min_interval=0.2)`.
     - **Crossref**: add `mailto` query param when present; `request_json(...,
       host="api.crossref.org", min_interval=0.2)`.
     - **OpenAlex**: add `mailto` query param when present; `request_json(...,
       host="api.openalex.org", min_interval=0.11)`.
     - **Base `LiteratureConnector.fetch`** (bioRxiv/medRxiv/Research Square):
       replace `safe_http_call(http_get_text, url, timeout=10)` with
       `request_text(lambda: http_get_text(url, timeout=10,
       headers=_headers(self.identity)), host=_host_of(url),
       min_interval=DEFAULT_MIN_INTERVAL_SECONDS)`.
   - `safe_http_call` may remain imported/used elsewhere; remove only its now-dead
     uses in this file if no longer referenced.
4. **sources.py**: add `settings` param to `build_literature_sources`; build the
   identity and pass it into each `fetch_literature_sources` call.
5. **Call sites**: `executor.py` line ~748 →
   `build_literature_sources(query, context=..., settings=self.pipeline.settings)`;
   `executor.py` line ~900 → add `settings=self.pipeline.settings`;
   `controller.py` line 165 → `build_literature_sources(topic,
   settings=self.settings)`.
6. **Doctor** (`validation.py`): implement `_check_ncbi_identity`; append it after
   `_check_local_mirror`.
7. **Run warning** (`executor.py`): add a settings-level helper such as
   `_identity_environment_warnings()` that returns the `ncbi_contact_missing`
   warning when the configured email is a placeholder:
   ```python
   if is_placeholder_email((self.pipeline.settings.retrieval.email or "").strip()):
       warnings.append({
           "code": "ncbi_contact_missing",
           "message": "No real NCBI contact email is configured ([retrieval].email), "
                      "so PubMed/NCBI requests may be throttled and yield "
                      "placeholder-dominated evidence.",
       })
   ```
   Import `is_placeholder_email` from `bioagent.integrations.http_client`.
   Initialize `context.environment_warnings` from this helper in `run()` after
   `capability_status` is stored, and have `_build_environment_warnings()` start
   from the same helper before appending sequence-specific warnings. Do **not**
   call the current `_build_environment_warnings()` at run start unless the
   sequence-only weak-support branch is guarded by non-empty `evidence_quality`;
   `configs/hermes_research_paper_workflow.yaml` does not run `hit_analysis`, so
   a warning added only there will never appear for literature-only paper runs.
8. **Docs paste targets**: confirm `configs/system.toml` `[retrieval]` now reads
   `email`, `ncbi_api_key`, etc.; confirm `configs/system.example.toml` mirrors
   the new retrieval key; and confirm `.env.example` lists the new var.
9. **Tests**: implement per Test Plan.

## Error Handling

| Failure mode | Behavior |
| --- | --- |
| HTTP 429 / 500 / 502 / 503 / 504 from any literature host | `request_json`/`request_text` retries up to `attempts` (default 3) with exponential backoff (`base_backoff * 2**(attempt-1)`), honoring an integer `Retry-After` header when present. |
| All retries exhausted | Helper returns `None`; connector takes its existing `[_placeholder_payload(self, query)]` path. No exception escapes `fetch`/`fetch_many`. |
| Connection refused / DNS / timeout (`URLError`, `TimeoutError`) | Treated as transient: retry with backoff, then `None`. |
| Malformed/empty JSON (`json.JSONDecodeError`, `ValueError`) | Retry with backoff, then `None` (placeholder). |
| Email missing or placeholder | `NetworkIdentity.email is None`: omit `email`/`mailto` params and `mailto:` from User-Agent; still send `tool=godsgate`. Doctor reports `warning`; runs emit `ncbi_contact_missing`. |
| `GODSGATE_NCBI_API_KEY` set but empty/whitespace | Ignored (stripped to empty); TOML value used. |
| API key present | NCBI `min_interval` drops to `NCBI_MIN_INTERVAL_SECONDS_WITH_KEY`; `api_key` param added to eutils requests. |
| Non-NCBI connector with no email | Works exactly as today (no `mailto`, default User-Agent), just throttled + retried. |

## Test Plan

All tests mock HTTP; none hit live services. Connector tests patch the
module-level `http_get_json` / `http_get_text` in
`bioagent.research.literature_connectors` (existing pattern) and patch
`bioagent.integrations.http_client.time.sleep` to a no-op for speed/determinism.

`tests/test_http_client.py` (new):
- `request_json` returns the value when `call` succeeds on the first try; limiter
  does not sleep on the first host call (patch `time.monotonic` to a fixed value,
  assert `time.sleep` not called).
- `request_json` retries on a raised `urllib.error.HTTPError(code=429)` then
  succeeds on attempt 2 (use a `call` whose `side_effect` is `[HTTPError(...),
  {...}]`); assert backoff `time.sleep` called once.
- `request_json` honors integer `Retry-After`: build an `HTTPError` whose
  `headers` returns `"2"` for `Retry-After`; assert `time.sleep(2)` used instead
  of the default backoff.
- `request_json` returns `None` after `attempts` exhausted on persistent
  `HTTPError(code=503)`.
- `RateLimiter.acquire`: with patched monotonic advancing by 0, two calls at
  `min_interval=0.35` ⇒ second call sleeps ≈0.35 (assert `time.sleep` arg).
- `reset_rate_limiters()` clears state between cases.
- `is_placeholder_email`: `None`, `""`, `"you@example.com"`,
  `"a@example.org"`, `"x@localhost"` ⇒ True; `"real.user@uni.edu"` ⇒ False.

`tests/test_literature_connectors.py` (extend):
- Add `setUp`: `patch("bioagent.integrations.http_client.time.sleep")` (start/stop
  in setUp/tearDown) and call `reset_rate_limiters()`.
- `PubMed` with `NetworkIdentity(email="real@uni.edu", ncbi_api_key="KEY123")`:
  patch `http_get_json` with a recording `side_effect` that captures each `url`;
  assert the esearch and esummary URLs contain `tool=godsgate`, `email=real%40uni.edu`
  (URL-encoded), and `api_key=KEY123`.
- `PubMed` with placeholder email (`you@example.com`) and no key: assert URLs
  contain `tool=godsgate` but **no** `email=` and **no** `api_key=`.
- `Crossref` with real email: assert `mailto=real%40uni.edu` in the URL; with
  placeholder/none: assert no `mailto=`.
- `OpenAlex` with real email: assert `mailto=` present.
- `Europe PMC` with real email: assert `email=` present.
- Header assertion: capture `headers` kwarg passed to `http_get_json`; assert
  `User-Agent` startswith `"godsgate/1.0"` and includes `mailto:` only when email
  is real.
- Connector-level retry assertion: make the first PubMed `http_get_json` call
  raise `urllib.error.HTTPError(code=429)` and the retry return normal structured
  search/summary payloads; assert the connector returns a resolved record, not a
  placeholder. This proves the connector is using `request_json` directly rather
  than wrapping the old `safe_http_call` behavior.
- Existing tests (e.g.
  `test_pubmed_connector_uses_structured_metadata_when_available`) MUST still pass
  unchanged in assertions (they call `build_literature_connectors()` with default
  identity).
- `build_literature_sources(topic, settings=Settings())` returns the same shape as
  before (smoke test that the new `settings` param is accepted and threaded).

`tests/test_config.py` (new):
- `GODSGATE_NCBI_API_KEY` set ⇒ `Settings.load(None).retrieval.ncbi_api_key`
  equals it (patch `os.environ` via `unittest.mock.patch.dict`).
- Empty/whitespace env value ⇒ TOML/default retained.
- `RetrievalSettings().ncbi_api_key == ""` default.

`tests/test_onboarding.py` (extend):
- `validate_environment(Settings())` (placeholder email `you@example.com`,
  no key) includes a check named `retrieval.ncbi_identity` with
  `status == "warning"` and `metadata["api_key_configured"] is False`.
- With a real email and `ncbi_api_key="KEY"`: that check is `status == "ok"` and
  `metadata["api_key_configured"] is True`,
  `metadata["effective_rate_per_second"] == 10`.

Full-suite gate: `python3 -m pytest -q` stays green (currently 318 passed).

## Acceptance Criteria

- [ ] `python3 -m pytest -q` passes with all new and existing tests green.
- [ ] `RetrievalSettings` has `ncbi_api_key: str = ""`; `configs/system.toml`
      and `configs/system.example.toml` `[retrieval]` contain
      `ncbi_api_key = ""`; `.env.example` lists `GODSGATE_NCBI_API_KEY=`.
- [ ] `GODSGATE_NCBI_API_KEY=foo python3 -c "from bioagent.config import Settings;
      print(Settings.load(None).retrieval.ncbi_api_key)"` prints `foo`.
- [ ] With a real `[retrieval].email` and an `ncbi_api_key`, PubMed requests
      include `tool=godsgate`, `email=`, and `api_key=`; Crossref/OpenAlex include
      `mailto=`; Europe PMC includes `email=` (asserted via captured URLs in tests).
- [ ] With a placeholder/empty email, no `email=`/`mailto=` param is sent and the
      User-Agent has no `mailto:`, but `tool=godsgate` is still sent to NCBI.
- [ ] A simulated HTTP 429 followed by success yields a resolved record (not a
      placeholder), proving retry recovers throttling; persistent 429 yields the
      existing placeholder fallback with no exception.
- [ ] `request_json`/`request_text` honor an integer `Retry-After` header and
      otherwise use exponential backoff; the per-host `RateLimiter` enforces the
      configured minimum interval (asserted with patched clock/sleep).
- [ ] `python3 -m bioagent.cli doctor --config configs/system.toml --workflow
      configs/hermes_research_paper_workflow.yaml` lists a `retrieval.ncbi_identity`
      check: `warning` when the email is placeholder/missing, `ok` when a real
      email is configured (with `api_key` state and effective rate in `detail`/
      `metadata`).
- [ ] A research-paper run whose `[retrieval].email` is a placeholder includes an
      `ncbi_contact_missing` entry in its `environment/...` warnings /
      `environment_warnings`.
- [ ] `build_literature_connectors()`, `fetch_literature_sources(query)`,
      `connector.fetch(query)`, and `connector.fetch_many(query, n)` still work with
      no identity argument and reproduce prior behavior.
- [ ] No connector lets an exception escape `fetch`/`fetch_many`; exhausted retries
      always degrade to `_placeholder_payload`.
- [ ] No new third-party dependency is added; only stdlib is used.

## Out of Scope / Follow-up

- Threading `ncbi_api_key` + `tool` and the shared `eutils` rate limiter into
  `bioagent/integrations/ncbi.py` (`NCBIClient`, the database/gene bridge). It
  already sends `email`; adopting the new `get_host_limiter("eutils.ncbi.nlm.nih.gov")`
  later will make the database bridge and the PubMed connector share one NCBI rate
  budget. Recommend a separate spec.
- Cross-process (multi-CLI-run) rate coordination via a filesystem token bucket.
- HTTP-date form of `Retry-After` (only integer-seconds is handled here).
