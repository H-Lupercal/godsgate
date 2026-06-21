# Slice 2 — `galaxy-sources` Online Refresh (provenance pinning)

> Read `specs/galaxy-trusted-tools-overview.md` and
> `specs/galaxy-trusted-tools-slice-1-tool-registry.md` first. This slice depends on
> Slice 1's `TrustedSourceCatalog` / `TrustedSourceEntry` and must not start until
> Slice 1's full suite (`python3 -m pytest -q`) is green.

## Summary

Add a `galaxy-sources` CLI that can pull authoritative source metadata online
(IWC / `tools-iuc` on GitHub; optionally WorkflowHub/Dockstore TRS), compute each
entry's `content_sha256`, resolve a pinned `source_ref` (git commit SHA), and write
a **proposed** updated catalog to a separate file. A human reviews the proposal and
applies it offline. The trusted promote/run path from Slice 1 is unchanged and still
reads only the committed `configs/galaxy_trusted_sources.toml`. **All network access
is confined to the single `refresh` subcommand**; everything else (and all tests)
stays offline. This is what lets Slice 1's entries move from "not content-pinned"
(`content_sha256 == ""`) to honestly hash-pinned.

## Constraints & Assumptions

- Network is allowed **only** inside `galaxy-sources refresh`, behind one function
  (`_fetch_source_artifact`) so tests mock exactly that boundary. Reuse the existing
  HTTP helper `http_get_text` from
  [bioagent/utils.py](../bioagent/utils.py) (imported today by
  [controller.py:36](../bioagent/controller.py#L36)); add a bytes-returning sibling
  only if needed for hashing (see below).
- `refresh` never mutates `configs/galaxy_trusted_sources.toml` directly. It writes a
  proposal file. `apply` copies the proposal into the catalog offline.
- Content hashing is over the **raw bytes** of the file named by the entry's
  `content_path` (added to `TrustedSourceEntry` in Slice 1). The two seeded entries
  already carry it: `iuc_deseq2.content_path = "tools/deseq2/deseq2.xml"` and
  `iwc_rnaseq_de.content_path =
  "workflows/transcriptomics/rnaseq-de/rnaseq-de-filtering-plotting.ga"`. Fetch
  `{source_repo}/raw/{ref}/{content_path}` and hash the bytes. If a `content_path`
  turns out to be wrong at refresh time, that entry resolves to `unresolved` (network
  error / 404) rather than producing a bogus hash; a human corrects `content_path` in
  the catalog and re-runs. Do not guess filenames in code.
- `source_ref` resolution: when `--ref` is given, use it verbatim; otherwise resolve
  the default branch tip commit SHA via the GitHub API
  (`https://api.github.com/repos/<owner>/<repo>/commits/<branch>`), branch defaulting
  to `main`. Network failures degrade gracefully: the entry is reported as
  `unresolved` in the proposal and its existing values are preserved.
- No secrets. GitHub is queried unauthenticated; handle rate-limit/HTTP errors by
  marking the entry `unresolved`, never crash the whole command.

**Open questions:** none required to implement. If WorkflowHub/Dockstore TRS
resolution is impractical, implement GitHub-only refresh and record
`workflow_trs_id` only when supplied via `--trs-id`; document the gap in `log`-style
output.

## Affected Files

### Create
- `bioagent/galaxy_sources/refresh.py` — online fetch + hash + ref resolution; pure
  proposal builder.
- `tests/test_galaxy_sources_refresh.py`

### Modify
- `bioagent/galaxy_sources/manifest.py` — `content_path` already exists on
  `TrustedSourceEntry` (added in Slice 1); add the catalog `diff_catalogs` helper
  here. (If, due to slice reordering, `content_path` is absent, add it as
  `content_path: str = ""` threaded through `from_dict`/`to_dict`.)
- `bioagent/galaxy_sources/__init__.py` — export the refresh entry points.
- `bioagent/cli.py` — add the `galaxy-sources` subparser + handler.
- `bioagent/controller.py` — pipeline methods `refresh_galaxy_trusted_sources`,
  `apply_galaxy_trusted_sources_proposal`, `diff_galaxy_trusted_sources`.
- `configs/galaxy_trusted_sources.toml` — add `content_path` to the two seeded
  entries (still leave `source_ref`/`content_sha256` empty until a real refresh is
  committed by a human).
- `configs/system.example.toml` — add `proposed_sources_path` to
  `[galaxy_tool_registry]` (default
  `configs/galaxy_trusted_sources.proposed.toml`). **Do NOT edit
  `configs/system.toml`** (gitignored, secret-bearing); the
  `GalaxyToolRegistrySettings` default applies to configs that omit the key.
- `bioagent/config.py` — add `proposed_sources_path` to `GalaxyToolRegistrySettings`.

## Public Interfaces

### `bioagent/galaxy_sources/manifest.py` additions

`content_path` already exists on `TrustedSourceEntry` (Slice 1). Add a module
function:
```python
def diff_catalogs(current: TrustedSourceCatalog, proposed: TrustedSourceCatalog) -> list[dict[str, Any]]:
    """Per-source field-level diff. Returns [{source_id, changes: {field: {from, to}}, status}]."""
```

### `bioagent/galaxy_sources/refresh.py`

```python
@dataclass
class SourceRefreshResult:
    source_id: str
    status: str          # "updated" | "unchanged" | "unresolved"
    resolved_ref: str = ""
    content_sha256: str = ""
    detail: str = ""

def _fetch_source_artifact(*, source_repo: str, ref: str, content_path: str, timeout: float = 30.0) -> bytes:
    """THE network boundary. Fetch raw bytes of {source_repo}/raw/{ref}/{content_path}. Tests patch this."""

def _resolve_ref(*, source_repo: str, ref: str | None, branch: str = "main", timeout: float = 30.0) -> str:
    """Return ref verbatim if given; else the branch-tip commit SHA via the GitHub API. Network boundary."""

def refresh_catalog(
    catalog: TrustedSourceCatalog,
    *,
    only_source_ids: list[str] | None = None,
    ref: str | None = None,
    branch: str = "main",
) -> tuple[TrustedSourceCatalog, list[SourceRefreshResult]]:
    """Build a NEW proposed catalog (does not mutate `catalog`). For each in-scope
    entry: resolve ref, fetch the content_path bytes, compute sha256 hex, set
    source_ref/content_sha256 on the proposed entry. On any network error set status
    'unresolved' and keep the entry's existing values. Returns (proposed, results)."""
```

`__init__.py` additionally exports `refresh_catalog`, `SourceRefreshResult`,
`diff_catalogs`.

### `bioagent/controller.py` pipeline methods

```python
def refresh_galaxy_trusted_sources(self, source_ids=None, ref=None, branch="main") -> dict[str, object]:
    catalog = TrustedSourceCatalog.load(self.settings.galaxy_tool_registry.trusted_sources_path)
    proposed, results = refresh_catalog(catalog, only_source_ids=source_ids, ref=ref, branch=branch)
    proposed.path = Path(self.settings.galaxy_tool_registry.proposed_sources_path)
    proposed.save()
    return {"proposed_path": str(proposed.path),
            "results": [r.__dict__ for r in results],
            "diff": diff_catalogs(catalog, proposed)}

def diff_galaxy_trusted_sources(self) -> dict[str, object]:
    current = TrustedSourceCatalog.load(self.settings.galaxy_tool_registry.trusted_sources_path)
    proposed = TrustedSourceCatalog.load(self.settings.galaxy_tool_registry.proposed_sources_path)
    return {"diff": diff_catalogs(current, proposed)}

def apply_galaxy_trusted_sources_proposal(self) -> dict[str, object]:
    proposed = TrustedSourceCatalog.load(self.settings.galaxy_tool_registry.proposed_sources_path)
    if not proposed.entries:
        raise LookupError("No proposed trusted-source catalog to apply.")
    proposed.path = Path(self.settings.galaxy_tool_registry.trusted_sources_path)
    proposed.save()
    return {"applied_path": str(proposed.path), "entry_count": len(proposed.entries)}
```

### `bioagent/config.py`

Add to `GalaxyToolRegistrySettings`:
`proposed_sources_path: str = "configs/galaxy_trusted_sources.proposed.toml"`.

### `bioagent/cli.py` — `galaxy-sources` subparser

```
galaxy-sources list                      --kind tool|workflow  --analysis-subtype X
galaxy-sources refresh [--source-id ...]  [--ref REF] [--branch main]   (ONLINE)
galaxy-sources diff
galaxy-sources apply
```

`--source-id` may be repeated (`action="append"`). Handler mirrors the
`galaxy-tools` handler from Slice 1, calling the pipeline methods and
`pipeline.list_galaxy_trusted_sources` for `list`. `refresh` prints the proposal path
+ per-source results; `apply` prints the applied path.

**Argv normalization (REQUIRED — same trap as Slice 1's P1.1).** Add
`"galaxy-sources"` to `KNOWN_COMMANDS` ([cli.py:28-45](../bioagent/cli.py#L28-L45))
and add a branch in `_normalize_argv` ([cli.py:559-574](../bioagent/cli.py#L559-L574))
that routes through the parametrized helper Slice 1 introduced:
```python
if argv[0] == "galaxy-sources":
    return _normalize_galaxy_subcommand_argv(argv, "galaxy-sources", {"list", "refresh", "diff", "apply"})
```
(If Slice 1's `_normalize_galaxy_subcommand_argv` is not present because slices were
reordered, add the same parametrized helper here.)

## Implementation Plan

1. `diff_catalogs` in `manifest.py` (`content_path` already exists from Slice 1).
2. (covered by step 1)
3. `refresh.py` with the two network-boundary functions + `refresh_catalog`.
4. `config.py` `proposed_sources_path` + both config files.
5. `controller.py` pipeline methods.
6. `cli.py` subparser + handler.
7. Tests.

## Error Handling

| Condition | Behavior |
|-----------|----------|
| Network error fetching content/ref | that entry's `SourceRefreshResult.status = "unresolved"`, proposed entry keeps existing `source_ref`/`content_sha256`; command still succeeds for the rest. |
| `--source-id` not in catalog | `LookupError`. |
| `apply` with no proposal file / empty proposal | `LookupError`. |
| GitHub rate limit / non-200 | treated as network error → `unresolved`. |
| `refresh` run offline (e.g. CI) | every in-scope entry → `unresolved`; proposal equals current; exit 0. Tests assert this via a patched boundary that raises. |

## Test Plan

All hermetic. Patch `_fetch_source_artifact` and `_resolve_ref` (or
`bioagent.galaxy_sources.refresh._fetch_source_artifact`) — never hit the network.

### `tests/test_galaxy_sources_refresh.py` (new)
- `refresh_catalog` with patched boundary returning fixed bytes + a fixed ref:
  proposed entries gain the expected `content_sha256` (`hashlib.sha256(bytes)
  .hexdigest()`) and `source_ref`; `results` are `updated`; the input catalog is
  unmutated.
- Patched boundary raising → all `unresolved`; proposed equals current
  (`content_sha256`/`source_ref` unchanged); command returns without error.
- `diff_catalogs` reports field-level changes between current and proposed.
- `refresh_galaxy_trusted_sources` writes the proposal to
  `proposed_sources_path`; `apply_galaxy_trusted_sources_proposal` copies it onto
  `trusted_sources_path`; a subsequent Slice 1 `promote` records the now-pinned
  `content_sha256` in the registry entry's provenance (`content_pinned is True`).
- `apply` with no proposal → `LookupError`.
- **CLI normalization:** `_normalize_argv(["galaxy-sources", "refresh",
  "--config", "x.toml"])` keeps `"galaxy-sources"` as argv[0] (not `"run"`) and moves
  `--config` before `"refresh"`; `build_parser().parse_args(...)` sets
  `args.command == "galaxy-sources"`, `args.galaxy_sources_command == "refresh"`.

### Focused command
```bash
python3 -m pytest -q tests/test_galaxy_sources_refresh.py tests/test_galaxy_trusted_sources.py
```

## Acceptance Criteria

- [ ] `python3 -m pytest -q` passes (full suite green).
- [ ] No test reaches the network; the only network calls live in
      `_fetch_source_artifact` / `_resolve_ref`, both patched in tests.
- [ ] `galaxy-sources refresh` writes a proposal file and never mutates the committed
      catalog; `galaxy-sources apply` performs the offline copy.
- [ ] After `refresh` + `apply` with real (or fixture) bytes, a promoted registry
      entry's `provenance.content_pinned` is `True` and `content_sha256` is non-empty.
- [ ] Offline `refresh` degrades to `unresolved` without error.
- [ ] The Slice 1 promote/run path still reads only the committed catalog; its tests
      are unaffected.
