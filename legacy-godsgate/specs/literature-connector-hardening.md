# Literature Connector Hardening (honest auth/rate-limit failures + OpenAlex API key)

## Summary

Harden godsgate's literature retrieval layer so that **a source that failed because of
authentication, rate limiting, or a server error is reported honestly as
*unavailable*, never disguised as an empty-but-successful search**, and add the
**OpenAlex API key** that OpenAlex now requires.

This is a prerequisite for A1 (topic-facet query expansion): you cannot do smarter
retrieval on top of a layer that silently turns auth/rate-limit failures into
"no results found."

Two concrete problems, both verified in the current code:

1. **Silent-degradation bug.** `bioagent/integrations/http_client.py::_request` retries a
   small set of statuses and then **returns `None`** on any failure
   (`http_client.py:96`, `http_client.py:101`, `http_client.py:102`). The four API-backed
   connectors (`PubMed`, `Europe PMC`, `Crossref`, `OpenAlex`) call `request_json(...)`
   and treat a `None` return as "no results", emitting `_placeholder_payload`
   (`resolution_status="placeholder"`, `evidence_quality="seed_placeholder"`). The
   honest `_unavailable_payload` (which carries `http_status` + `connector_failure`) is
   **only** reachable from the base `LiteratureConnector.fetch`, which those four
   connectors override. Net effect: an OpenAlex `401` (or any 4xx/5xx) looks identical to
   a genuine empty result. This must be fixed so error ≠ empty.

2. **OpenAlex requires an API key (enforced from 2026-02-13).** The mailto "polite pool"
   is gone; without a key, requests get a small credit allowance then fail. The
   `OpenAlexConnector` sends only `mailto` and has no key path. Add an `openalex_api_key`
   setting, env override, and request parameter, and surface a `key_required` hint when a
   key is missing and the source denies access. (Source snapshot:
   `docs/external-tool-sources.md`, OpenAlex row.)

Also add an explicit `rate_limited` classification for HTTP `429`.

**Out of scope (do not implement here):** topic-facet query expansion / per-facet retry
(that is A1); honoring Crossref's `x-rate-limit-*` response headers (future; the current
fixed per-host interval is conservative and stays); any change to non-literature callers
of `request_json`.

## Constraints & Assumptions

1. **Planner role only / Codex executes.** This file is the complete instruction set;
   the executor has no other context.

2. **Honesty is the point.** After this change: a connector HTTP/transport failure must
   yield `_unavailable_payload` (with `http_status` + `connector_failure` classification);
   a genuine empty result set must still yield `_placeholder_payload`. These two must be
   distinguishable in the output metadata.

3. **Backward compatibility.** `request_json` keeps its current default behavior
   (return `None` on failure). The new raising behavior is **opt-in** via a new keyword
   argument, used **only** by the four literature connectors. Existing callers
   (`bioagent/integrations/ncbi.py`, `bioagent/data_acquisition/service.py`, and the base
   `LiteratureConnector`) are unchanged and unaffected.

4. **No new dependencies.** Standard library only.

5. **Config round-trip is automatic.** `RetrievalSettings` is loaded via
   `_filter_known_keys` in `Settings.load` and serialized via `settings.retrieval.__dict__`
   in `settings_to_toml`, so a new field on `RetrievalSettings` needs **no** edits to
   `Settings.load` or `settings_to_toml`.

6. **Python / style.** Match existing code: `from __future__ import annotations`, type
   hints, no comments unless matching local density. Target Python 3.11+.

**Open questions:** none.

## Affected Files

Modify:
- `bioagent/integrations/http_client.py` — add `ConnectorRequestError`; add opt-in
  `raise_on_error` to `request_json` / `request_text` / `_request`.
- `bioagent/databases/health.py` — add `429 → rate_limited` to `classify_connector_error`.
- `bioagent/config.py` — add `RetrievalSettings.openalex_api_key`; add
  `GODSGATE_OPENALEX_API_KEY` override in `_apply_environment_overrides`.
- `bioagent/research/literature_connectors.py` — add `openalex_api_key` to
  `NetworkIdentity`; add `extra_metadata` to `_unavailable_payload`; make the four
  API connectors raise-and-catch into `_unavailable_payload`; send the OpenAlex key.

Create:
- `tests/test_literature_connector_hardening.py` — unit tests (no network).

Do **not** modify any other file.

## Public Interfaces

### `bioagent/integrations/http_client.py`

Add an exception type:

```python
class ConnectorRequestError(RuntimeError):
    """Raised by request_json/request_text (when raise_on_error=True) after a request
    ultimately fails, carrying the HTTP status (if any) and the underlying error."""

    def __init__(self, status: int | None = None, error: BaseException | None = None) -> None:
        super().__init__(f"connector request failed (status={status})")
        self.status = status
        self.error = error
```

Thread a new keyword through both public wrappers and the private worker (default
`False` preserves current behavior):

```python
def request_json(call, *, host, min_interval, attempts=3, base_backoff=1.0, raise_on_error=False):
    return _request(call, host=host, min_interval=min_interval, attempts=attempts, base_backoff=base_backoff, raise_on_error=raise_on_error)

def request_text(call, *, host, min_interval, attempts=3, base_backoff=1.0, raise_on_error=False):
    return _request(call, host=host, min_interval=min_interval, attempts=attempts, base_backoff=base_backoff, raise_on_error=raise_on_error)
```

Rewrite `_request` to remember the last failure and either raise or return `None`:

```python
def _request(call, *, host, min_interval, attempts, base_backoff, raise_on_error=False):
    total_attempts = max(1, int(attempts))
    last_status: int | None = None
    last_error: BaseException | None = None
    for attempt in range(1, total_attempts + 1):
        get_host_limiter(host).acquire(min_interval)
        try:
            return call()
        except urllib.error.HTTPError as exc:
            last_status, last_error = exc.code, exc
            if exc.code in RETRYABLE_STATUS and attempt < total_attempts:
                time.sleep(_retry_after(exc) or base_backoff * 2 ** (attempt - 1))
                continue
            break
        except (urllib.error.URLError, TimeoutError, ValueError, json.JSONDecodeError) as exc:
            last_status, last_error = None, exc
            if attempt < total_attempts:
                time.sleep(base_backoff * 2 ** (attempt - 1))
                continue
            break
    if raise_on_error:
        raise ConnectorRequestError(status=last_status, error=last_error)
    return None
```

(Behavioral equivalence for existing callers: when `raise_on_error=False`, the function
still returns `None` after the same retry logic. The only structural change is replacing
the two inline `return None` with `break` + a single terminal decision.)

### `bioagent/databases/health.py` — `classify_connector_error`

Add a `429` branch immediately after the existing `404` branch and before the generic
`if status is not None` branch:

```python
    if status == 429:
        return {"classification": "rate_limited", "status": "warning"}
```

(Existing branches unchanged: `2xx/3xx → reachable`; `401/403 → access_denied`;
`404 → route_or_query_not_found`; other status → `http_error`; no status →
`connection_failed`; `None,None → not_tested`.)

### `bioagent/config.py`

In `RetrievalSettings` (line ~19), add a field after `ncbi_api_key`:

```python
    openalex_api_key: str = ""
```

In `_apply_environment_overrides` (line ~556), add after the `ncbi_api_key` block:

```python
    openalex_api_key = os.environ.get("GODSGATE_OPENALEX_API_KEY", "").strip()
    if openalex_api_key:
        settings.retrieval.openalex_api_key = openalex_api_key
```

No other config changes (round-trip is automatic per Constraint 5).

### `bioagent/research/literature_connectors.py`

**Import** `ConnectorRequestError` from `bioagent.integrations.http_client` (add to the
existing import block at lines 12–19).

**`NetworkIdentity`** (lines 36–56): add a field and normalize it; read it in
`from_settings`:

```python
@dataclass(frozen=True)
class NetworkIdentity:
    email: str | None = None
    ncbi_api_key: str | None = None
    openalex_api_key: str | None = None
    tool: str = "godsgate"

    def __post_init__(self) -> None:
        email = str(self.email or "").strip()
        key = str(self.ncbi_api_key or "").strip()
        openalex = str(self.openalex_api_key or "").strip()
        object.__setattr__(self, "email", None if is_placeholder_email(email) else email)
        object.__setattr__(self, "ncbi_api_key", key or None)
        object.__setattr__(self, "openalex_api_key", openalex or None)
        object.__setattr__(self, "tool", str(self.tool or "godsgate").strip() or "godsgate")

    @classmethod
    def from_settings(cls, settings: Settings | None) -> NetworkIdentity:
        if settings is None:
            return cls()
        return cls(
            email=settings.retrieval.email,
            ncbi_api_key=settings.retrieval.ncbi_api_key,
            openalex_api_key=settings.retrieval.openalex_api_key,
        )
```

**`_unavailable_payload`** (lines 421–454): add an optional `extra_metadata` parameter
and merge it into the `metadata` dict:

```python
def _unavailable_payload(connector, query, url, *, status=None, error=None, extra_metadata=None):
    ...
    metadata = {
        "query": query,
        "resolution_status": "unavailable",
        "evidence_quality": "source_unavailable",
        "connector_failure": classified["classification"],
        "http_status": status,
        "error": str(error) if error is not None else "",
    }
    if extra_metadata:
        metadata.update(extra_metadata)
    return { ... , "metadata": metadata }
```

**The four API connectors** — wrap each `request_json(...)` call with
`raise_on_error=True` and catch `ConnectorRequestError`, returning a single
`_unavailable_payload`. Apply to `PubMedConnector.fetch_many` (both the esearch and
esummary calls — wrap the whole body; on failure use `search_url` as the payload URL),
`EuropePmcConnector.fetch_many` (use `url`), `CrossrefConnector.fetch_many` (use `url`),
and `OpenAlexConnector.fetch_many` (use `url`). Pattern (Crossref shown; apply the same
shape to the others):

```python
    url = "https://api.crossref.org/works?" + urllib.parse.urlencode(params)
    try:
        payload = request_json(
            lambda: http_get_json(url, timeout=10, headers=_headers(self.identity)),
            host="api.crossref.org",
            min_interval=0.2,
            raise_on_error=True,
        )
    except ConnectorRequestError as exc:
        return [_unavailable_payload(self, query, url, status=exc.status, error=exc.error)]
    items = list(((payload or {}).get("message") or {}).get("items") or [])
    if not items:
        return [_placeholder_payload(self, query)]
    ...
```

For **PubMed**, wrap both `request_json` calls in one `try` (the esearch then esummary
sequence); on `ConnectorRequestError` return
`[_unavailable_payload(self, query, search_url, status=exc.status, error=exc.error)]`.

**`OpenAlexConnector.fetch_many`** (lines 318–350) additionally sends the key and adds
the `key_required` hint on denial:

```python
    params = {"search": query, "per-page": str(limit)}
    if self.identity.email:
        params["mailto"] = self.identity.email
    if self.identity.openalex_api_key:
        params["api_key"] = self.identity.openalex_api_key
    url = "https://api.openalex.org/works?" + urllib.parse.urlencode(params)
    try:
        payload = request_json(
            lambda: http_get_json(url, timeout=10, headers=_headers(self.identity)),
            host="api.openalex.org",
            min_interval=0.11,
            raise_on_error=True,
        )
    except ConnectorRequestError as exc:
        extra = {"key_required": True} if not self.identity.openalex_api_key else None
        return [_unavailable_payload(self, query, url, status=exc.status, error=exc.error, extra_metadata=extra)]
    results = list((payload or {}).get("results") or [])
    if not results:
        return [_placeholder_payload(self, query)]
    ...
```

### `configs/system.example.toml`

If the `[retrieval]` section exists, add `openalex_api_key = ""`; if there is a commented
list of env overrides, add `GODSGATE_OPENALEX_API_KEY`. (If the example omits the
`[retrieval]` block entirely, leave it omitted — the default is `""`.)

## Implementation Plan

1. `http_client.py` — add `ConnectorRequestError`; add `raise_on_error` to
   `request_json`, `request_text`, `_request`; restructure `_request` (independent).
2. `databases/health.py` — add the `429` branch (independent).
3. `config.py` — `RetrievalSettings.openalex_api_key` + env override (independent).
4. `literature_connectors.py` — import the error; extend `NetworkIdentity` and
   `_unavailable_payload`; wrap the four connectors; send the OpenAlex key (depends on 1, 3).
5. Tests (depends on 1–4).

## Error Handling

| Situation | Behavior after this change |
|---|---|
| Connector HTTP 401/403 | `_unavailable_payload`, `connector_failure="access_denied"`, `http_status` set. OpenAlex without a key also sets `key_required=true`. |
| Connector HTTP 429 | `_unavailable_payload`, `connector_failure="rate_limited"`. |
| Connector HTTP 5xx / other 4xx | `_unavailable_payload`, `connector_failure="http_error"`. |
| Transport error / timeout / bad JSON | `_unavailable_payload`, `connector_failure="connection_failed"`, `http_status=None`. |
| Request succeeds, zero results | `_placeholder_payload` (unchanged) — genuinely empty, **not** unavailable. |
| `request_json` called without `raise_on_error` (other callers) | Returns `None` on failure exactly as before. |

## Test Plan

`tests/test_literature_connector_hardening.py` (`unittest`, no network; patch the
`call`/`http_get_json` callables, never real HTTP):

1. **`request_json` raising:** pass a `call` that raises
   `urllib.error.HTTPError(url, 401, "denied", hdrs=None, fp=None)`; assert
   `request_json(call, host="h", min_interval=0, attempts=1, raise_on_error=True)` raises
   `ConnectorRequestError` with `.status == 401`. With `attempts=1, raise_on_error=False`
   (default) assert it returns `None`. With a `call` returning `{"ok": 1}` assert it
   returns that dict.
2. **`classify_connector_error`:** `status=429 → "rate_limited"`; `status=401 →
   "access_denied"` (regression); `status=200 → "reachable"` (regression).
3. **OpenAlex denial is honest:** construct `OpenAlexConnector` with an identity that has
   no `openalex_api_key`; monkeypatch the module's `request_json` to raise
   `ConnectorRequestError(status=401)`; call `fetch_many("x")`; assert exactly one payload
   with `metadata["resolution_status"] == "unavailable"`,
   `metadata["connector_failure"] == "access_denied"`, `metadata["http_status"] == 401`,
   and `metadata["key_required"] is True`. (It must **not** be a `placeholder`.)
4. **OpenAlex sends the key:** identity with `openalex_api_key="KEY123"`; monkeypatch
   `http_get_json` to capture the URL and return `{"results": []}`; call `fetch_many`;
   assert the captured URL contains `api_key=KEY123`. With a key set, a forced
   `ConnectorRequestError` payload must **not** include `key_required`.
5. **Empty ≠ unavailable:** monkeypatch `request_json` to return `{"results": []}` for
   OpenAlex (and `{"message": {"items": []}}` for Crossref); assert each returns a
   `_placeholder_payload` (`resolution_status == "placeholder"`), proving genuine-empty is
   still distinct from error.
6. **Env override + settings flow:** set `GODSGATE_OPENALEX_API_KEY=ENVKEY` (via
   `unittest.mock.patch.dict(os.environ, ...)`); `Settings.load(None)`; assert
   `settings.retrieval.openalex_api_key == "ENVKEY"`; assert
   `NetworkIdentity.from_settings(settings).openalex_api_key == "ENVKEY"`.
7. **Full suite:** run the repo's test runner; confirm no regression in existing
   literature/connector tests (especially any that assert placeholder behavior on empty
   results, which must still hold).

## Acceptance Criteria

- [ ] `ConnectorRequestError(status, error)` exists in `http_client.py` and is raised by
      `_request` only when `raise_on_error=True`.
- [ ] `request_json` / `request_text` accept `raise_on_error: bool = False`; default
      behavior (return `None` on failure) is unchanged for all existing callers.
- [ ] `classify_connector_error(status=429)` returns `classification="rate_limited"`.
- [ ] `RetrievalSettings.openalex_api_key` exists; `GODSGATE_OPENALEX_API_KEY` populates
      it via `_apply_environment_overrides`; it round-trips through `Settings.load` /
      `settings_to_toml` with no extra edits.
- [ ] `NetworkIdentity` carries `openalex_api_key` and `from_settings` reads it.
- [ ] `PubMed`, `Europe PMC`, `Crossref`, and `OpenAlex` connectors return
      `_unavailable_payload` (with `http_status` + `connector_failure`) on request failure,
      and still return `_placeholder_payload` on a genuine empty result.
- [ ] `OpenAlexConnector` sends `api_key=` when a key is configured, and sets
      `key_required=true` in the unavailable payload when access is denied and no key is set.
- [ ] All new tests pass; the full existing suite passes with no regressions.
- [ ] No other files changed; no behavior change for non-literature callers of
      `request_json`.
