# Slice 1 — Trusted Galaxy Tool Registry (end-to-end on DESeq2)

> Read `specs/galaxy-trusted-tools-overview.md` first for the shared trust model.
> This file is the authoritative, self-contained spec for Slice 1.

## Summary

Add a trusted **tool** registry that mirrors the existing trusted **workflow**
registry, backed by a committed **trusted-source catalog** that delegates trust to
authoritative Galaxy curators (IUC/IWC/WorkflowHub/Dockstore/GTN). Stop the
capability planner from auto-running a merely *discovered* Galaxy tool: a tool may
auto-run only when it matches a trusted registry entry; otherwise it resolves to
`tool_review_required`. Introduce a tiered status (`trusted_provenance` /
`trusted_validated`), a `GalaxyToolReviewRequired` exception with tool-specific
review artifacts, a `galaxy-tools` CLI (`list|validate|promote|disable|sources`),
a doctor tool-coverage check, agent-facing tool-registry tools, and the test
rewrite that flips the current unsafe expectation. Default auto-run policy is
**permissive**: either trust tier auto-runs; validation is recorded but not gated
(a default-OFF `require_validation_for_result_roles` knob can gate it).

The concrete target is DESeq2 for `bulk_rnaseq_count_matrix`: a discovered-only
DESeq2 tool produces a review artifact + promotion command; a DESeq2 tool matched to
a trusted `configs/galaxy_tools.toml` entry auto-runs.

## Constraints & Assumptions

- Python 3.11+ (`tomllib` is available; the workflow registry already uses it).
- TOML is written by hand-rolled serializers (`to_toml` / `_toml_value`), not a
  third-party writer — mirror
  [registry.py:132-141, 371-385](../bioagent/galaxy_workflows/registry.py#L132-L141).
- Tests are hermetic (no network, no live Galaxy). Live binding in `promote`/
  `validate` is best-effort and skipped when Galaxy is not configured.
- The seeded catalog uses **stable public identifiers only**. `source_ref` and
  `content_sha256` are intentionally empty strings in Slice 1 (Slice 2 fills them
  online). An empty `content_sha256` means "not yet content-pinned"; it does **not**
  block promotion to `trusted_provenance`.
- Default auto-run policy is permissive (decided): either tier auto-runs.
- Only `bulk_rnaseq_count_matrix` → `deseq2` is a supported tool template today
  (`SUPPORTED_TOOL_TEMPLATES` in
  [planner.py:8](../bioagent/galaxy_capabilities/planner.py#L8)). Do not add new
  templates in this slice.

**Open questions:** none. If any catalog field value is unknown for the seed, use an
empty string (`""`) — never invent a hash, commit, or version.

## Affected Files

### Create
- `bioagent/galaxy_sources/__init__.py` — package exports for the source catalog.
- `bioagent/galaxy_sources/manifest.py` — `TrustedSourceEntry`, `TrustedSourceCatalog`.
- `bioagent/galaxy_tools/__init__.py` — package exports for the tool registry.
- `bioagent/galaxy_tools/registry.py` — `GalaxyToolRegistryEntry`,
  `GalaxyToolRegistry`, `validate_tool_registry_entry`, `is_placeholder_tool_id`,
  `apply_tool_registry_trust`.
- `configs/galaxy_trusted_sources.toml` — committed source catalog, seeded.
- `configs/galaxy_tools.toml` — empty trusted tool registry (`[registry]` only).
- `tests/test_galaxy_trusted_sources.py`
- `tests/test_galaxy_tool_registry.py`
- `tests/test_galaxy_tools_cli.py`

### Modify
- `bioagent/galaxy_capabilities/models.py` — `from_tool` gains a `source` param.
- `bioagent/galaxy_capabilities/planner.py` — gate tool plans on registry trust.
- `bioagent/config.py` — add `GalaxyToolRegistrySettings`, wire into `Settings`.
- `bioagent/integrations/galaxy.py` — add `GalaxyToolReviewRequired`.
- `bioagent/controller.py` — load tool registry; apply trust; tool review path;
  pipeline methods (`list_galaxy_tools`, `validate_galaxy_tool_registry`,
  `promote_galaxy_tool_candidate`, `disable_galaxy_tool`,
  `list_galaxy_trusted_sources`); `_write_galaxy_tool_artifacts`,
  `_tool_review_payload`.
- `bioagent/workflow/executor.py` — catch `GalaxyToolReviewRequired`; add
  `_write_tool_review_required_pipeline_state`.
- `bioagent/cli.py` — add the `galaxy-tools` subparser + handler.
- `bioagent/validation.py` — replace `_check_galaxy_trusted_workflows` with a unified
  `_check_galaxy_trusted_execution` (workflow OR tool coverage).
- `bioagent/tools/registry.py` — register `list_galaxy_tools`,
  `validate_galaxy_tool_registry`.
- `configs/system.example.toml` — add `[galaxy_tool_registry]`.
- `tests/test_galaxy_capabilities.py` — rewrite the unsafe-auto-run test; add a
  trusted-tool auto-run test.
- `tests/test_galaxy_integration.py` — update the dynamic-analysis tool test.
- `tests/test_galaxy_doctor_diagnostics.py` — retarget the trusted-check tests onto
  `_check_galaxy_trusted_execution`; add tool-only coverage cases.

## Public Interfaces

### `bioagent/galaxy_sources/manifest.py`

```python
TRUSTED_SOURCE_KINDS = {"tool", "workflow"}
TRUSTED_SOURCE_PROVIDERS = {"iwc", "iuc", "workflowhub", "dockstore", "gtn", "manual"}

@dataclass
class TrustedSourceEntry:
    source_id: str
    kind: str = "tool"                 # "tool" | "workflow"
    provider: str = "manual"           # one of TRUSTED_SOURCE_PROVIDERS
    analysis_subtypes: list[str] = field(default_factory=list)
    tool_id: str = ""                  # kind=="tool": Galaxy/ToolShed id incl. version
    tool_version: str = ""
    workflow_trs_id: str = ""          # kind=="workflow": TRS / WorkflowHub id
    source_repo: str = ""              # e.g. https://github.com/galaxyproject/tools-iuc
    source_path: str = ""              # e.g. tools/deseq2
    content_path: str = ""             # repo-relative file whose bytes define content_sha256 (the .ga or wrapper .xml); used by Slice 2
    source_ref: str = ""               # pinned git tag/commit (filled by Slice 2)
    source_url: str = ""               # canonical human URL
    content_sha256: str = ""           # content hash (filled by Slice 2)
    input_roles: dict[str, str] = field(default_factory=dict)
    inputs_by: str = "step_id"         # workflow input addressing mode: "step_id" | "step_index" | "name"
    output_roles: dict[str, str] = field(default_factory=dict)
    parameters: dict[str, Any] = field(default_factory=dict)
    selection_keywords: list[str] = field(default_factory=list)
    description: str = ""
    homepage: str = ""
    license: str = ""

    @classmethod
    def from_dict(cls, source_id: str, payload: dict[str, Any]) -> "TrustedSourceEntry": ...
    def to_dict(self) -> dict[str, Any]: ...
    def supports(self, analysis_subtype: str) -> bool: ...
    @property
    def content_pinned(self) -> bool: ...     # bool(self.content_sha256.strip())
    @property
    def ref_pinned(self) -> bool: ...         # bool(self.source_ref.strip())

class TrustedSourceCatalog:
    def __init__(self, path: str | Path, entries: list[TrustedSourceEntry] | None = None) -> None: ...
    @classmethod
    def load(cls, path: str | Path) -> "TrustedSourceCatalog": ...   # reads [sources.<id>]
    def to_toml(self) -> str: ...                                    # [catalog]\nversion = 1\n[sources.<id>]...
    def save(self) -> None: ...
    def get(self, source_id: str) -> TrustedSourceEntry | None: ...
    def entries_for(self, *, kind: str | None = None, analysis_subtype: str | None = None) -> list[TrustedSourceEntry]: ...
    def tools(self) -> list[TrustedSourceEntry]: ...                 # kind == "tool"
    def workflows(self) -> list[TrustedSourceEntry]: ...             # kind == "workflow"
```

`load` behavior: if the file does not exist, return an empty catalog (mirror
`GalaxyWorkflowRegistry.load`). Read `raw.get("sources", {})`; build one
`TrustedSourceEntry` per `(source_id, payload)` where `payload` is a dict; sort by
`source_id`. Normalize `kind` to a member of `TRUSTED_SOURCE_KINDS` (default
`"tool"`), `provider` to a member of `TRUSTED_SOURCE_PROVIDERS` (default
`"manual"`). Reuse helper functions equivalent to `_string_list` / `_string_dict`
from the workflow registry (either import them or copy small local copies).

`bioagent/galaxy_sources/__init__.py` exports `TrustedSourceCatalog`,
`TrustedSourceEntry`, `TRUSTED_SOURCE_KINDS`, `TRUSTED_SOURCE_PROVIDERS`.

### `bioagent/galaxy_tools/registry.py`

```python
VALID_TOOL_SOURCES = {"iuc", "iwc", "workflowhub", "dockstore", "gtn", "manual", "galaxy_tool"}
VALID_TOOL_STATUSES = {"trusted_validated", "trusted_provenance", "candidate", "disabled"}

@dataclass
class GalaxyToolRegistryEntry:
    registry_id: str
    server_name: str = "base"
    tool_id: str = ""
    tool_version: str = ""
    status: str = "candidate"
    analysis_subtypes: list[str] = field(default_factory=list)
    input_roles: dict[str, str] = field(default_factory=dict)
    output_roles: dict[str, str] = field(default_factory=dict)
    parameters: dict[str, Any] = field(default_factory=dict)
    selection_keywords: list[str] = field(default_factory=list)
    description: str = ""
    source_id: str = ""                                  # catalog key this came from
    provenance: dict[str, Any] = field(default_factory=dict)
    validation: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, registry_id: str, payload: dict[str, Any]) -> "GalaxyToolRegistryEntry": ...
    def to_dict(self) -> dict[str, Any]: ...
    def to_trusted_candidate(self) -> dict[str, Any]: ...   # metadata bundle for the planner
    @property
    def trusted(self) -> bool: ...      # status in {"trusted_provenance","trusted_validated"} and has_valid_tool_id()
    @property
    def validated(self) -> bool: ...    # status == "trusted_validated" and has_valid_tool_id()
    @property
    def enabled(self) -> bool: ...      # status != "disabled" and has_valid_tool_id()
    @property
    def trust_tier(self) -> str: ...    # "validated" | "provenance" | ""
    def supports(self, analysis_subtype: str) -> bool: ...
    def has_valid_tool_id(self) -> bool: ...   # bool(tool_id.strip()) and not is_placeholder_tool_id(tool_id)

class GalaxyToolRegistry:
    def __init__(self, path: str | Path, entries: list[GalaxyToolRegistryEntry] | None = None) -> None: ...
    @classmethod
    def load(cls, path: str | Path) -> "GalaxyToolRegistry": ...     # reads [tools.<id>]
    def to_toml(self) -> str: ...                                    # [registry]\nversion = 1\n[tools.<id>]...
    def save(self) -> None: ...
    def entries_for(self, *, server_name: str, analysis_subtype: str, include_candidates: bool = False) -> list[GalaxyToolRegistryEntry]: ...
    def match(self, *, server_name: str, analysis_subtype: str, tool_id: str) -> GalaxyToolRegistryEntry | None: ...
    def add_entry(self, entry: GalaxyToolRegistryEntry) -> GalaxyToolRegistryEntry: ...
    def promote_from_source(
        self,
        source: "TrustedSourceEntry",
        *,
        server_name: str = "base",
        registry_id: str | None = None,
        status: str = "trusted_provenance",
        validation: dict[str, Any] | None = None,
        analysis_subtype: str | None = None,
    ) -> GalaxyToolRegistryEntry: ...
    def validate(self, *, client: Any | None = None, server_name: str | None = None, analysis_subtype: str | None = None) -> dict[str, Any]: ...

def validate_tool_registry_entry(entry: GalaxyToolRegistryEntry, *, client: Any | None = None) -> dict[str, Any]: ...
def is_placeholder_tool_id(tool_id: str) -> bool: ...
def apply_tool_registry_trust(
    candidates: list["GalaxyCapabilityCandidate"],
    registry: GalaxyToolRegistry,
    *,
    server_name: str,
    analysis_subtype: str,
) -> list["GalaxyCapabilityCandidate"]: ...
```

Semantics:

- `load`: missing file → empty registry. Read `raw.get("tools", {})`; one entry per
  dict payload; sort by `registry_id`. Normalize `status` via a `_normalize_choice`
  equivalent against `VALID_TOOL_STATUSES` (default `"candidate"`).
- `to_toml`: header `[registry]` / `version = 1`, then one `[tools.<registry_id>]`
  table per entry (sorted), `registry_id` popped from the body, each key serialized
  via a `_toml_value` equivalent. Mirror the workflow registry exactly.
- `entries_for`: filter by `server_name` (default `"base"`), `supports(subtype)`,
  `enabled`, and `(include_candidates or trusted)`.
- `match`: among `entries_for(server_name=…, analysis_subtype=…,
  include_candidates=False)` (i.e. trusted+enabled only): (1) if an entry's `tool_id`
  **exactly equals** the given `tool_id`, return it; (2) else if an entry's
  **lineage** equals the given id's lineage (`tool_id_lineage(entry.tool_id) ==
  tool_id_lineage(tool_id)`), return it (a **version drift** match). Return `None`
  otherwise. Version-agnostic lineage matching is REQUIRED: a Galaxy server exposes
  whatever ToolShed patch version it has installed, so exact-only matching would make
  trusted tools fail to bind in practice (real evidence: a discovered
  `…/deseq2/deseq2/2.11.40.7+galaxy1` would never match a registry entry pinned to
  `2.11.40.8`). The drift is recorded (see `apply_tool_registry_trust`), not hidden;
  exact content pinning is the job of `content_sha256` (Slice 2) and the
  `trusted_validated` tier, not of the id string.
- `tool_id_lineage(tool_id)`: drop the trailing `/`-delimited segment when it looks
  like a version, else return the id unchanged. A segment "looks like a version" when
  it is non-empty and (`seg[0].isdigit()` or `"+galaxy" in seg`). Examples:
  `toolshed.g2.bx.psu.edu/repos/iuc/deseq2/deseq2/2.11.40.8` →
  `toolshed.g2.bx.psu.edu/repos/iuc/deseq2/deseq2`; `deseq2` → `deseq2`. Export this
  function from the module.
- `is_placeholder_tool_id`: empty/whitespace → True; contains any of
  `("todo", "example", "placeholder", "your-tool-id", "tool_id")` → True; else
  False. (Mirror `is_placeholder_workflow_id` minus the analysis-subtype arg.)
- `promote_from_source`: build an entry from a `TrustedSourceEntry`:
  - `registry_id` = `registry_id` arg or `_safe_identifier(source.source_id)`,
    de-duplicated against existing ids (mirror `_dedupe_registry_id`).
  - `tool_id = source.tool_id`, `tool_version = source.tool_version`.
  - `status` = the `status` arg (must be in `{"trusted_provenance",
    "trusted_validated"}`; raise `ValueError` otherwise).
  - `analysis_subtypes` = `[analysis_subtype]` if `analysis_subtype` else
    `list(source.analysis_subtypes)`.
  - `input_roles` / `output_roles` / `parameters` / `selection_keywords` /
    `description` copied from `source`.
  - `source_id = source.source_id`.
  - `provenance` = `{"provider": source.provider, "source_repo":
    source.source_repo, "source_path": source.source_path, "source_ref":
    source.source_ref, "source_url": source.source_url, "content_sha256":
    source.content_sha256, "content_pinned": source.content_pinned, "tool_version":
    source.tool_version, "promoted_from_source": source.source_id}`.
  - `validation` = `dict(validation or {})`.
  - `add_entry` (replace any existing entry with the same `registry_id`), return it.
- `validate(client=...)`: per entry, collect issues:
  `invalid_or_placeholder_tool_id` when `not has_valid_tool_id()`;
  `tool_entry_disabled` when status == "disabled"; `missing_analysis_subtypes` when
  empty; `missing_input_role_mapping` when `input_roles` empty;
  `unpinned_content` (informational, status stays ok) is **not** an error — record
  `details["content_pinned"] = entry.provenance.get("content_pinned", False)`
  instead. When `client is not None` and no blocking issues, call
  `client.show_tool(entry.tool_id)`; if it returns falsy add `tool_not_visible`;
  wrap exceptions as `tool_validation_failed:{exc}`. Return
  `{"ok": all checks ok, "path": str(self.path), "entry_count": n, "checks": [...]}`
  with the same per-check shape as `validate_registry_entry`
  (`ok`, `registry_id`, `tool_id`, `server_name`, `status`, `issues`, `details`).
- `to_trusted_candidate()`: return
  `{"trust_tier": self.trust_tier, "registry_id": self.registry_id, "source_id":
  self.source_id, "tool_id": self.tool_id, "input_role_mapping":
  dict(self.input_roles), "output_role_mapping": dict(self.output_roles),
  "parameters": dict(self.parameters), "provenance": dict(self.provenance),
  "validation": dict(self.validation), "selection_mode": "tool_registry"}`.
- `apply_tool_registry_trust(candidates, registry, *, server_name,
  analysis_subtype)`: return a new list where each candidate with
  `capability_type == "tool"` whose `capability_id` matches a trusted entry
  (`registry.match(...)`) is replaced by a re-created candidate via
  `GalaxyCapabilityCandidate.from_tool(tool_id=candidate.capability_id,
  name=candidate.name, section=candidate.section, description=candidate.description,
  inputs=candidate.tool_inputs, source="tool_registry", metadata={**candidate.metadata,
  **entry.to_trusted_candidate(), "version_drift": entry.tool_id !=
  candidate.capability_id, "pinned_tool_id": entry.tool_id, "pinned_tool_version":
  entry.tool_version, "discovered_tool_id": candidate.capability_id})`. (Keep
  `tool_id=candidate.capability_id` — bind to the id the server actually exposes, not
  the pinned id; the pin is recorded as provenance/drift.) Non-tool candidates and
  unmatched tool candidates are passed through unchanged. Import
  `GalaxyCapabilityCandidate` from
  `bioagent.galaxy_capabilities.models` (no import cycle: `galaxy_capabilities` does
  not import `galaxy_tools`).

`bioagent/galaxy_tools/__init__.py` exports `GalaxyToolRegistry`,
`GalaxyToolRegistryEntry`, `validate_tool_registry_entry`, `is_placeholder_tool_id`,
`apply_tool_registry_trust`.

### `bioagent/galaxy_capabilities/models.py` — `from_tool` change

Add a `source` keyword parameter (default preserves current behavior):

```python
@classmethod
def from_tool(
    cls,
    *,
    tool_id: str,
    name: str,
    section: str = "",
    description: str = "",
    inputs: dict[str, Any] | None = None,
    source: str = "galaxy_tool",
    metadata: dict[str, Any] | None = None,
) -> "GalaxyCapabilityCandidate":
    return cls(
        capability_type="tool",
        capability_id=str(tool_id).strip(),
        name=str(name).strip(),
        source=str(source).strip() or "galaxy_tool",
        section=str(section).strip(),
        description=str(description).strip(),
        tool_inputs=dict(inputs or {}),
        runnable=bool(str(tool_id).strip()),
        metadata=dict(metadata or {}),
    )
```

No other change to the dataclass. Existing callers in
[discovery.py:41-48](../bioagent/galaxy_capabilities/discovery.py#L41-L48) pass no
`source`, so they keep `"galaxy_tool"` (discovered/untrusted).

### `bioagent/galaxy_capabilities/planner.py` — trust gating

Thread `policy` into tool planning and require registry trust before auto-run.

- `plan_galaxy_execution` already computes `policy`. Pass it down:
  `_plan_supported_tool(analysis_subtype, contract, candidates, policy)`.
- `_plan_supported_tool(analysis_subtype, contract, candidates, policy)`: unchanged
  except it forwards `policy` to `_plan_deseq2_tool(contract, candidate, policy)`.
- `_plan_deseq2_tool(contract, candidate, policy)`. **Key change (P1.2): for a
  trusted candidate the binding comes from the registry's declared
  `input_role_mapping`, NOT from live `candidate.tool_inputs`.** Real Galaxy
  `show_tool` responses frequently return `tool_inputs: {}` / `input_steps: []`
  (captured evidence:
  [review_required.json:28-29](../outputs/bulk-rna-seq-count-matrix-drought-stress-versus-20260613T234917Z/analysis/galaxy_capabilities/review_required.json#L28-L29)),
  so probing live metadata for bindings would block even a trusted tool. Live
  metadata is used only as an **advisory drift check** when it happens to be
  populated.
  1. **Contract completeness:** if `count_matrix` or `sample_sheet` is not in
     `contract["input_files"]` → `blocked` (`incomplete_input_binding`). (Unchanged.)
  2. **Trust check (before any metadata probing):**
     ```python
     trust_tier = str(candidate.metadata.get("trust_tier") or "").strip()
     is_trusted = candidate.source == "tool_registry" and trust_tier in {"provenance", "validated"}
     ```
     If `not is_trusted` → return `tool_review_required`
     (`blocking_issues=["tool_review_required"]`, `review_required=True`,
     `reason="Discovered DESeq2 Galaxy tool is not in the trusted tool registry;
     promote it before auto-run."`, `metadata={"candidate": candidate.to_dict()}`).
     A discovered-only tool reviews regardless of whether its live metadata exposes
     bindings — the old "metadata not exposing bindings → review" branch is removed
     because untrusted always reviews and trusted never depends on live metadata.
  3. **Optional validation gate (default OFF)** — unchanged from before:
     ```python
     if bool(policy.get("require_validation_for_result_roles")) and trust_tier != "validated":
         result_roles = {str(r) for r in policy.get("result_bearing_output_roles", [])}
         if {"differential_expression"} & result_roles:
             return GalaxyExecutionPlan(
                 execution_kind="tool_review_required",
                 capability_id=candidate.capability_id,
                 reason="DESeq2 is provenance-trusted but produces result-bearing outputs; record a successful run to reach trusted_validated, or set require_validation_for_result_roles=false.",
                 review_required=True,
                 blocking_issues=["tool_validation_required"],
                 metadata={"candidate": candidate.to_dict()},
             )
     ```
  4. **Build bindings from the registry, validate drift advisorily:**
     ```python
     registry_input_map = dict(candidate.metadata.get("input_role_mapping") or {})
     input_bindings = {role: str(registry_input_map.get(role, role))
                       for role in ("count_matrix", "sample_sheet")}
     binding_drift = []
     live_inputs = dict(candidate.tool_inputs or {})
     if live_inputs:  # advisory only; empty metadata (the common case) is fine
         for role, remote_name in input_bindings.items():
             if not _find_tool_input(live_inputs, (remote_name,)):
                 binding_drift.append(role)
     output_expectations = dict(candidate.metadata.get("output_role_mapping")
                                or {"differential_expression": "differential_expression"})
     parameter_bindings = {**_deseq2_parameters(contract),
                           **dict(candidate.metadata.get("parameters") or {})}
     # contract-derived params win on conflict:
     parameter_bindings.update(_deseq2_parameters(contract))
     ```
  5. Return the auto-run plan: `execution_kind="tool"`, `auto_run_eligible=True`,
     `capability_id=candidate.capability_id`, `confidence=0.9`,
     `input_bindings=input_bindings`, `parameter_bindings=parameter_bindings`,
     `output_expectations=output_expectations`, and
     `metadata={"candidate": candidate.to_dict(), "tool_template": "deseq2",
     "trust_tier": trust_tier, "registry_id": candidate.metadata.get("registry_id"),
     "source_id": candidate.metadata.get("source_id"),
     "version_drift": bool(candidate.metadata.get("version_drift")),
     "binding_drift": binding_drift}`.
     `binding_drift` / `version_drift` are recorded for the artifacts and provenance;
     under the default permissive policy they do **not** block (an actually-wrong
     binding surfaces as an honest Galaxy submit error / non-`ok` job, never a false
     "completed").

`blocking_issues` value `"tool_validation_required"` is new; the controller and
executor treat any plan with `review_required=True` and no `workflow_review_required`
issue as a **tool** review (see below), regardless of whether the issue is
`tool_review_required` or `tool_validation_required`.

### `bioagent/config.py`

```python
@dataclass
class GalaxyToolRegistrySettings:
    tool_registry_path: str = "configs/galaxy_tools.toml"
    trusted_sources_path: str = "configs/galaxy_trusted_sources.toml"
    review_required_for_untrusted: bool = True
    require_validation_for_result_roles: bool = False
    result_bearing_output_roles: list[str] = field(
        default_factory=lambda: [
            "differential_expression",
            "enrichment",
            "clusters",
            "marker_genes",
            "taxonomic_profile",
            "abundance_summary",
            "annotation",
            "segmentation",
        ]
    )
```

Wire-up:
- Add field to `Settings`:
  `galaxy_tool_registry: GalaxyToolRegistrySettings = field(default_factory=GalaxyToolRegistrySettings)`
  (place it next to `galaxy_workflow_registry`,
  [config.py:404](../bioagent/config.py#L404)).
- In `Settings.load`, add to the constructor call:
  `galaxy_tool_registry=GalaxyToolRegistrySettings(**_filter_known_keys(GalaxyToolRegistrySettings, raw.get("galaxy_tool_registry", {})))`
  (mirror [config.py:429](../bioagent/config.py#L429)).
- In the settings serialization dict (the block containing
  `"galaxy_workflow_registry": settings.galaxy_workflow_registry.__dict__`,
  [config.py:450](../bioagent/config.py#L450)) add:
  `"galaxy_tool_registry": settings.galaxy_tool_registry.__dict__`.

### `bioagent/integrations/galaxy.py`

Add, directly after `GalaxyWorkflowReviewRequired`
([galaxy.py:28-32](../bioagent/integrations/galaxy.py#L28-L32)):

```python
class GalaxyToolReviewRequired(GalaxyIntegrationError):
    def __init__(self, review_payload: dict[str, Any]) -> None:
        self.review_payload = dict(review_payload or {})
        message = str(self.review_payload.get("message") or "Galaxy tool review is required before auto-run.")
        super().__init__(message)
```

### `bioagent/controller.py`

Imports:
- Add `from bioagent.galaxy_tools import GalaxyToolRegistry, apply_tool_registry_trust`.
- Add `from bioagent.galaxy_sources import TrustedSourceCatalog`.
- Extend the galaxy integration import to include `GalaxyToolReviewRequired`.

`__post_init__` (after [controller.py:60](../bioagent/controller.py#L60)):
```python
self.tool_registry = GalaxyToolRegistry.load(self.settings.galaxy_tool_registry.tool_registry_path)
```

New pipeline methods (place near the workflow ones,
[controller.py:188-325](../bioagent/controller.py#L188-L325)):

```python
def list_galaxy_tools(self, analysis_subtype=None, galaxy_server=None) -> dict[str, object]:
    # mirror list_galaxy_workflows; entries filtered by server; include_candidates=True
    # returns {"server_name", "registry_path", "entries": [...]}

def validate_galaxy_tool_registry(self, analysis_subtype=None, galaxy_server=None) -> dict[str, object]:
    server_name, client = self.galaxy.client_for(requested=galaxy_server)
    return self.tool_registry.validate(client=client, server_name=server_name, analysis_subtype=analysis_subtype)

def list_galaxy_trusted_sources(self, kind=None, analysis_subtype=None) -> dict[str, object]:
    catalog = TrustedSourceCatalog.load(self.settings.galaxy_tool_registry.trusted_sources_path)
    return {"path": str(catalog.path),
            "entries": [e.to_dict() for e in catalog.entries_for(kind=kind, analysis_subtype=analysis_subtype)]}

def promote_galaxy_tool_candidate(self, source_id, analysis_subtype=None, galaxy_server=None,
                                  registry_id=None, validated=False, evidence=None) -> dict[str, object]:
    server_name, client = self.galaxy.client_for(requested=galaxy_server)
    catalog = TrustedSourceCatalog.load(self.settings.galaxy_tool_registry.trusted_sources_path)
    source = catalog.get(source_id)
    if source is None or source.kind != "tool":
        raise LookupError(f"Trusted source '{source_id}' was not found as a tool entry in {catalog.path}.")
    status = "trusted_provenance"
    validation_payload: dict[str, object] = {}
    if validated:
        if not evidence:
            raise ValueError("Promotion to trusted_validated requires --evidence pointing at a successful run artifact.")
        status = "trusted_validated"
        validation_payload = {"evidence_path": str(evidence), "recorded_by": "galaxy-tools promote --validated"}
    entry = self.tool_registry.promote_from_source(
        source, server_name=server_name, registry_id=registry_id, status=status,
        validation=validation_payload, analysis_subtype=analysis_subtype)
    self.tool_registry.save()
    return {"ok": True, "registry_path": str(self.tool_registry.path), "entry": entry.to_dict()}

def disable_galaxy_tool(self, registry_id, galaxy_server=None) -> dict[str, object]:
    # find entry by registry_id; set status="disabled"; save; return {"ok", "registry_path", "entry"}
    # raise LookupError if registry_id not present.
```

`list_galaxy_tools` returns shape:
`{"server_name": server_name, "registry_path": str(self.tool_registry.path),
"entries": [...]}`. When `analysis_subtype` given, filter via
`entries_for(server_name=…, analysis_subtype=…, include_candidates=True)`; else all
entries with matching `server_name`. (Mirror
[controller.py:188-208](../bioagent/controller.py#L188-L208) minus legacy entries.)

`run_dynamic_galaxy_analysis` changes (within
[controller.py:454-643](../bioagent/controller.py#L454-L643)):
- After `capability_candidates = discover_galaxy_capability_candidates(...)`
  ([controller.py:540](../bioagent/controller.py#L540)), apply trust:
  ```python
  capability_candidates = apply_tool_registry_trust(
      capability_candidates, self.tool_registry,
      server_name=server_name, analysis_subtype=analysis_subtype)
  ```
- Pass the gate policy to the planner
  ([controller.py:543-549](../bioagent/controller.py#L543-L549)):
  ```python
  policy={
      "allow_high_confidence_tools": True,
      "require_validation_for_result_roles": bool(self.settings.galaxy_tool_registry.require_validation_for_result_roles),
      "result_bearing_output_roles": list(self.settings.galaxy_tool_registry.result_bearing_output_roles),
  }
  ```
- Replace the review branch
  ([controller.py:556-578](../bioagent/controller.py#L556-L578)) so tool reviews
  raise `GalaxyToolReviewRequired` and write tool artifacts:
  ```python
  tool_artifact_dir = Path(output_dir).parent / "galaxy_tools"
  if capability_plan.review_required:
      is_workflow_review = "workflow_review_required" in capability_plan.blocking_issues
      # Pass the workflow registry path for workflow reviews, the tool registry path
      # for tool reviews — otherwise _workflow_review_payload would embed the wrong path.
      review_config_path = (
          self.settings.galaxy_workflow_registry.workflow_registry_path
          if is_workflow_review
          else self.settings.galaxy_tool_registry.tool_registry_path)
      review_payload = _capability_review_payload(
          capability_plan.to_dict(), workflow_resolution,
          server_name=server_name, analysis_subtype=analysis_subtype,
          config_path=review_config_path)
      _write_galaxy_capability_artifacts(
          capability_artifact_dir,
          candidates=[c.to_dict() for c in capability_candidates],
          selected_plan=capability_plan.to_dict(),
          review_required=review_payload)
      if is_workflow_review:
          _write_galaxy_workflow_artifacts(
              workflow_artifact_dir, candidates=discovered_candidates,
              selected_workflow=workflow_resolution,
              registry_validation=registry_validation, review_required=review_payload)
          raise GalaxyWorkflowReviewRequired(review_payload)
      tool_review_payload = _tool_review_payload(
          capability_plan.to_dict(), server_name=server_name,
          analysis_subtype=analysis_subtype,
          tool_registry_path=self.settings.galaxy_tool_registry.tool_registry_path,
          trusted_sources_path=self.settings.galaxy_tool_registry.trusted_sources_path)
      _write_galaxy_tool_artifacts(
          tool_artifact_dir,
          candidates=[c.to_dict() for c in capability_candidates],
          selected_plan=capability_plan.to_dict(),
          review_required=tool_review_payload)
      raise GalaxyToolReviewRequired(tool_review_payload)
  ```
  (`_capability_review_payload` already returns a tool review body for non-workflow
  reviews — [controller.py:854-876](../bioagent/controller.py#L854-L876) — but we
  use a richer `_tool_review_payload` for the tool artifact so it carries the
  promotion command. Keep `_capability_review_payload` for the capability artifact
  to avoid disturbing existing capability tests.)

Also apply trust in the planning **preview** method `plan_galaxy_execution`
([controller.py:266-272](../bioagent/controller.py#L266-L272)): after
`candidates = discover_galaxy_capability_candidates(client, analysis_subtype)`,
insert `candidates = apply_tool_registry_trust(candidates, self.tool_registry,
server_name=server_name, analysis_subtype=analysis_subtype)` and pass the same gate
`policy` keys, so a previewed plan reflects registry trust consistently with the live
run path.

New module-level helpers in `controller.py` (near
[controller.py:794-876](../bioagent/controller.py#L794-L876)):

```python
def _write_galaxy_tool_artifacts(artifact_dir, *, candidates, selected_plan,
                                 review_required=None, blocking_payload=None) -> None:
    # mkdir; write candidates.json, selected_plan.json,
    # input_bindings.json, parameter_bindings.json (mirror _write_galaxy_capability_artifacts),
    # and tool_review_required.json when review_required is not None,
    # tool_blocking_issues.json when blocking_payload is not None.

def _tool_review_payload(capability_plan, *, server_name, analysis_subtype,
                         tool_registry_path, trusted_sources_path) -> dict[str, object]:
    candidate = dict(dict(capability_plan.get("metadata", {}) or {}).get("candidate", {}) or {})
    tool_id = str(candidate.get("capability_id") or "").strip()
    promotion_command = (
        "python3 -m bioagent.cli galaxy-tools promote "
        "--source-id <source-id-from configs/galaxy_trusted_sources.toml> "
        f"--analysis-subtype {analysis_subtype}")
    return {
        "message": "Galaxy tool review is required before auto-run.",
        "server_name": server_name,
        "analysis_subtype": analysis_subtype,
        "tool_registry_path": tool_registry_path,
        "trusted_sources_path": trusted_sources_path,
        "discovered_tool_id": tool_id,
        "selected_plan": capability_plan,
        "blocking_issues": list(capability_plan.get("blocking_issues", []) or []),
        "promotion_command": promotion_command,
        "blocking_issue": "tool_review_required",
    }
```

### `bioagent/workflow/executor.py`

- Import `GalaxyToolReviewRequired` (extend the existing galaxy import that already
  brings in `GalaxyWorkflowReviewRequired` / `GalaxyIntegrationError`).
- In the `run_dynamic_galaxy_analysis` call site
  ([executor.py:1512-1543](../bioagent/workflow/executor.py#L1512-L1543)), add a new
  `except` clause **before** `except GalaxyIntegrationError`:
  ```python
  except GalaxyToolReviewRequired as exc:
      fallback = self._attempt_local_bulk_rnaseq(context, branch, "tool_review_required")
      if fallback is not None:
          return fallback
      context.execution_decision = dict(context.execution_decision or {})
      context.execution_decision["execution_mode"] = "blocked"
      context.execution_decision["executable"] = False
      context.execution_decision["required_prerequisites"] = ["Galaxy tool review is required before auto-run."]
      context.execution_decision["blocking_issues"] = ["tool_review_required"]
      context.execution_decision["result_mode"] = "tool_review_required"
      return self._write_tool_review_required_pipeline_state(context, branch, exc.review_payload)
  ```
  Order is unchanged for the existing `GalaxyWorkflowReviewRequired` /
  `GalaxyIntegrationError` clauses; the new clause must come before the generic
  `GalaxyIntegrationError` clause because `GalaxyToolReviewRequired` subclasses it.
- Add `_write_tool_review_required_pipeline_state(self, context, branch,
  review_payload)` mirroring `_write_workflow_review_required_pipeline_state`
  ([executor.py:1198-1258](../bioagent/workflow/executor.py#L1198-L1258)) with these
  differences: write `analysis/galaxy_tools/tool_review_required.json` (not
  `galaxy_workflows/…`); set `result_mode` / `mode` /`event_name` to
  `"tool_review_required"`; set `violated_execution_contracts` to
  `["trusted_tool_or_promoted_review"]`; include
  `decision["blocking_issues"] = ["tool_review_required"]`; the report.md heading is
  `# Tool Review Required` and references
  `review_payload.get("promotion_command", "not recorded")`.

### `bioagent/cli.py`

Add a `galaxy-tools` subparser mirroring `galaxy-workflows`
([cli.py:129-143](../bioagent/cli.py#L129-L143)):

```python
galaxy_tools_parser = subparsers.add_parser("galaxy-tools", help="Inspect and curate the trusted Galaxy tool registry.")
_add_runtime_arguments(galaxy_tools_parser, include_agent=False, include_workflow=False)
galaxy_tools_sub = galaxy_tools_parser.add_subparsers(dest="galaxy_tools_command")

gt_list = galaxy_tools_sub.add_parser("list", help="List trusted Galaxy tool registry entries.")
gt_list.add_argument("--analysis-subtype", default=None)

gt_validate = galaxy_tools_sub.add_parser("validate", help="Validate tool registry entries against Galaxy tool metadata.")
gt_validate.add_argument("--analysis-subtype", default=None)

gt_sources = galaxy_tools_sub.add_parser("sources", help="List the committed trusted-source catalog.")
gt_sources.add_argument("--kind", choices=["tool", "workflow"], default=None)
gt_sources.add_argument("--analysis-subtype", default=None)

gt_promote = galaxy_tools_sub.add_parser("promote", help="Promote a trusted-source tool entry into the tool registry.")
gt_promote.add_argument("--source-id", required=True)
gt_promote.add_argument("--analysis-subtype", default=None)
gt_promote.add_argument("--registry-id", default=None)
gt_promote.add_argument("--validated", action="store_true")
gt_promote.add_argument("--evidence", default=None)

gt_disable = galaxy_tools_sub.add_parser("disable", help="Disable a trusted tool registry entry by registry id.")
gt_disable.add_argument("--registry-id", required=True)
```

Handler in `main()` (mirror [cli.py:297-321](../bioagent/cli.py#L297-L321)),
inserted after the `galaxy-workflows` block:

```python
if args.command == "galaxy-tools":
    assert pipeline is not None
    if args.galaxy_tools_command == "list":
        print(json.dumps(pipeline.list_galaxy_tools(analysis_subtype=args.analysis_subtype, galaxy_server=args.galaxy_server), indent=2)); return
    if args.galaxy_tools_command == "validate":
        print(json.dumps(pipeline.validate_galaxy_tool_registry(analysis_subtype=args.analysis_subtype, galaxy_server=args.galaxy_server), indent=2)); return
    if args.galaxy_tools_command == "sources":
        print(json.dumps(pipeline.list_galaxy_trusted_sources(kind=args.kind, analysis_subtype=args.analysis_subtype), indent=2)); return
    if args.galaxy_tools_command == "promote":
        print(json.dumps(pipeline.promote_galaxy_tool_candidate(args.source_id, analysis_subtype=args.analysis_subtype, galaxy_server=args.galaxy_server, registry_id=args.registry_id, validated=bool(args.validated), evidence=args.evidence), indent=2)); return
    if args.galaxy_tools_command == "disable":
        print(json.dumps(pipeline.disable_galaxy_tool(args.registry_id, galaxy_server=args.galaxy_server), indent=2)); return
    parser.error("galaxy-tools requires a subcommand (list|validate|sources|promote|disable)")
```

**Argv normalization (REQUIRED — otherwise `galaxy-tools` is mis-routed to `run`).**
`_normalize_argv` ([cli.py:559-574](../bioagent/cli.py#L559-L574)) returns
`["run", *argv]` for any `argv[0]` not in `KNOWN_COMMANDS`
([cli.py:28-45](../bioagent/cli.py#L28-L45)), and only `galaxy-workflows` has a
runtime-arg reshuffler ([cli.py:562, 577-605](../bioagent/cli.py#L577-L605)). Do
both of:
1. Add `"galaxy-tools"` to the `KNOWN_COMMANDS` set.
2. Generalize the reshuffler and route `galaxy-tools` through it. Add a parametrized
   helper and call it from `_normalize_argv`:
   ```python
   def _normalize_galaxy_subcommand_argv(argv, command, subcommands):
       # identical body to _normalize_galaxy_workflows_argv but parametrized on
       # `command` (replaces the literal "galaxy-workflows" in the return) and
       # `subcommands` (replaces the literal subcommand set).
       ...
   ```
   In `_normalize_argv`, keep the existing `galaxy-workflows` branch working
   (either leave `_normalize_galaxy_workflows_argv` as-is, or have it delegate to the
   new helper) and add:
   ```python
   if argv[0] == "galaxy-tools":
       return _normalize_galaxy_subcommand_argv(argv, "galaxy-tools", {"list", "validate", "sources", "promote", "disable"})
   ```
   Place this branch alongside the existing `if argv[0] == "galaxy-workflows":`
   branch ([cli.py:562-563](../bioagent/cli.py#L562-L563)).

### `bioagent/validation.py`

**Replace** the workflow-only trusted check with ONE unified execution-coverage check
(fixes P1.4 — otherwise a trusted tool could make a subtype executable while doctor
still warns "No trusted Galaxy workflow"). Concretely:

1. **Remove** `_check_galaxy_trusted_workflows`
   ([validation.py:466-567](../bioagent/validation.py#L466-L567)) and its call at
   [validation.py:33](../bioagent/validation.py#L33).
2. **Add** `_check_galaxy_trusted_execution(settings) -> list[EnvironmentCheck]` and
   call it in its place: `checks.extend(_check_galaxy_trusted_execution(settings))`.
   Do **not** add a separate `_check_galaxy_trusted_tools` — coverage by tool OR
   workflow lives in this one check.

Behavior of `_check_galaxy_trusted_execution` (mirror the structure/handling of the
removed function):
- No Galaxy server enabled → single `skipped` check named `galaxy.trusted_execution`.
- Load BOTH registries: the workflow registry from
  `settings.galaxy_workflow_registry.workflow_registry_path` and the tool registry
  from `settings.galaxy_tool_registry.tool_registry_path`. A missing/unloadable
  workflow registry behaves as the old check did (single `warning` named
  `galaxy.trusted_execution` referencing the path). A missing tool registry is
  treated as "no trusted tools" (optional coverage, not an error).
- Candidate subtypes per enabled server = the server's workflow-mapping subtypes ∪
  the supported tool subtypes (keys of `SUPPORTED_TOOL_TEMPLATES`, imported from
  `bioagent.galaxy_capabilities.planner`). A subtype is **executable** when it has a
  trusted workflow (`workflow_registry.entries_for(..., include_candidates=False)` or
  a trusted legacy entry) **or** a trusted tool
  (`tool_registry.entries_for(..., include_candidates=False)`).
- Per enabled server emit `galaxy.<server>.trusted_execution`:
  - `skipped` when the server is disabled;
  - `ok` when every candidate subtype is executable (or there are none);
  - `warning` listing the non-executable subtypes, remediation naming BOTH paths:
    `Promote a trusted workflow (python3 -m bioagent.cli galaxy-workflows promote --candidate-id <id> --analysis-subtype <subtype>) or a trusted tool (python3 -m bioagent.cli galaxy-tools promote --source-id <source-id> --analysis-subtype <subtype>).`
  - metadata: `{server_name, workflow_registry_path, tool_registry_path,
    executable_subtypes, blocked_subtypes, subtype_coverage}` where
    `subtype_coverage` maps each candidate subtype to `"workflow" | "tool" | "none"`.

### `bioagent/tools/registry.py`

Register two new tools after `validate_galaxy_workflow_registry`
([tools/registry.py:266](../bioagent/tools/registry.py#L266)):

```python
ToolSpec(
    name="list_galaxy_tools",
    description="List trusted Galaxy tool registry entries for a server or analysis subtype.",
    parameters={"analysis_subtype": "str|None", "galaxy_server": "str|None"},
    input_schema={"type": "object", "properties": {
        "analysis_subtype": {"type": ["string", "null"]},
        "galaxy_server": {"type": ["string", "null"]}}, "additionalProperties": False},
    output_schema={"type": "object"},
    handler=lambda analysis_subtype=None, galaxy_server=None: pipeline.list_galaxy_tools(
        analysis_subtype=analysis_subtype, galaxy_server=galaxy_server)),

ToolSpec(
    name="validate_galaxy_tool_registry",
    description="Validate trusted Galaxy tool registry entries against the configured Galaxy server.",
    parameters={"analysis_subtype": "str|None", "galaxy_server": "str|None"},
    input_schema={"type": "object", "properties": {
        "analysis_subtype": {"type": ["string", "null"]},
        "galaxy_server": {"type": ["string", "null"]}}, "additionalProperties": False},
    output_schema={"type": "object"},
    handler=lambda analysis_subtype=None, galaxy_server=None: pipeline.validate_galaxy_tool_registry(
        analysis_subtype=analysis_subtype, galaxy_server=galaxy_server)),
```

Do **not** expose `promote`/`disable` as agent tools (matches the workflow
registry's exposure level — curation stays CLI-only).

### `configs/galaxy_trusted_sources.toml` (new, committed, seeded)

```toml
[catalog]
version = 1

[sources.iuc_deseq2]
kind = "tool"
provider = "iuc"
analysis_subtypes = ["bulk_rnaseq_count_matrix"]
tool_id = "toolshed.g2.bx.psu.edu/repos/iuc/deseq2/deseq2/2.11.40.8"
tool_version = "2.11.40.8"
source_repo = "https://github.com/galaxyproject/tools-iuc"
source_path = "tools/deseq2"
content_path = "tools/deseq2/deseq2.xml"
source_ref = ""
source_url = "https://github.com/galaxyproject/tools-iuc/tree/main/tools/deseq2"
content_sha256 = ""
homepage = "https://bioconductor.org/packages/DESeq2/"
license = "MIT"
input_roles = { count_matrix = "count_matrix", sample_sheet = "sample_sheet" }
output_roles = { differential_expression = "differential_expression" }
parameters = {}
selection_keywords = ["deseq2", "differential expression", "count matrix", "bulk rna-seq"]
description = "IUC DESeq2: differential expression from a count matrix and sample sheet."

# NOTE: the IWC rnaseq-de workflow does NOT match Godsgate's bulk_rnaseq_count_matrix
# contract (single count matrix + sample sheet). Its real inputs are two per-condition
# raw count files plus a GTF annotation, and its file is rnaseq-de-filtering-plotting.ga
# (verified against the live IWC repo). It is therefore bound to a DISTINCT analysis
# subtype that Godsgate has no contract loader for yet, so it will never be
# auto-selected/auto-run. It is seeded only to exercise the workflow promotion
# mechanics in Slice 3. Do not map it to bulk_rnaseq_count_matrix.
[sources.iwc_rnaseq_de]
kind = "workflow"
provider = "iwc"
analysis_subtypes = ["bulk_rnaseq_two_condition_counts"]
workflow_trs_id = ""
source_repo = "https://github.com/galaxyproject/iwc"
source_path = "workflows/transcriptomics/rnaseq-de"
content_path = "workflows/transcriptomics/rnaseq-de/rnaseq-de-filtering-plotting.ga"
source_ref = ""
source_url = "https://github.com/galaxyproject/iwc/tree/main/workflows/transcriptomics/rnaseq-de"
content_sha256 = ""
homepage = "https://workflowhub.eu/"
license = "MIT"
inputs_by = "name"
input_roles = { changed_condition_counts = "Counts from changed condition", reference_condition_counts = "Counts from reference condition", gene_annotation = "Gene Annotaton" }
output_roles = {}
parameters = {}
selection_keywords = ["rna-seq", "differential expression", "deseq2", "edger", "limma"]
description = "IWC transcriptomics rnaseq-de workflow (rnaseq-de-filtering-plotting.ga). Inputs: counts from changed condition, counts from reference condition, GTF gene annotation; requires exactly two conditions with >=2 replicates each. Not wired to a Godsgate contract."
```

> **DESeq2 tool seed honesty note.** The `input_roles` remote names
> (`count_matrix`, `sample_sheet`) on `iuc_deseq2` are the LOCAL→remote mapping
> Godsgate's contract + existing tests use
> ([test_galaxy_capabilities.py:30-34](../tests/test_galaxy_capabilities.py#L30-L34));
> they are provisional placeholders for the real IUC DESeq2 wrapper input names.
> Under permissive provenance-trust, a `trusted_provenance` DESeq2 auto-runs with
> these bindings; if a remote name is wrong, the Galaxy submit fails honestly (the
> job is not marked completed). Confirming the real remote names against the live
> tool wrapper is exactly what the `trusted_validated` tier (a recorded successful
> run) and the `validate` drift check exist for. The `2.11.40.8` version matches the
> value used across the test suite; it is an example pin, and version drift against a
> server's installed patch is handled by lineage matching (see `match`). `source_ref`
> and `content_sha256` are intentionally empty (filled by Slice 2).

### `configs/galaxy_tools.toml` (new, committed, empty registry)

```toml
[registry]
version = 1

# Trusted Galaxy tools are added here by:
# python3 -m bioagent.cli galaxy-tools promote --source-id <source-id> --analysis-subtype bulk_rnaseq_count_matrix
#
# Source identifiers come from configs/galaxy_trusted_sources.toml.
# Example shape (do not uncomment without a real promotion):
# [tools.iuc_deseq2]
# server_name = "base"
# tool_id = "toolshed.g2.bx.psu.edu/repos/iuc/deseq2/deseq2/2.11.40.8"
# tool_version = "2.11.40.8"
# status = "trusted_provenance"
# analysis_subtypes = ["bulk_rnaseq_count_matrix"]
# input_roles = { count_matrix = "count_matrix", sample_sheet = "sample_sheet" }
# output_roles = { differential_expression = "differential_expression" }
# source_id = "iuc_deseq2"
```

### `configs/system.example.toml`

Add a `[galaxy_tool_registry]` section immediately after the existing
`[galaxy_workflow_registry]` block
([system.example.toml:42-46](../configs/system.example.toml#L42-L46)):

```toml
[galaxy_tool_registry]
tool_registry_path = "configs/galaxy_tools.toml"
trusted_sources_path = "configs/galaxy_trusted_sources.toml"
review_required_for_untrusted = true
require_validation_for_result_roles = false
result_bearing_output_roles = ["differential_expression", "enrichment", "clusters", "marker_genes", "taxonomic_profile", "abundance_summary", "annotation", "segmentation"]
```

> **Do NOT edit `configs/system.toml`.** It is gitignored as local, secret-bearing
> config ([.gitignore](../.gitignore): "Local config files that may contain API keys
> …"). The defaults baked into `GalaxyToolRegistrySettings` apply to any config that
> omits the `[galaxy_tool_registry]` block, so existing local configs keep working
> with zero edits. Only `configs/system.example.toml` (the committed template) gets
> the new section. Tests that need the section use temp config files.

## Implementation Plan

Ordered; later steps depend on earlier ones.

1. `bioagent/galaxy_sources/manifest.py` + `__init__.py` + seed
   `configs/galaxy_trusted_sources.toml`. (Independent; do first.)
2. `bioagent/galaxy_tools/registry.py` + `__init__.py` + empty
   `configs/galaxy_tools.toml`. (Depends on step 1 for `promote_from_source`.)
3. `bioagent/config.py` `GalaxyToolRegistrySettings` + wiring + both config files.
4. `bioagent/galaxy_capabilities/models.py` `from_tool` source param. (Independent;
   may run in parallel with 1-3.)
5. `bioagent/galaxy_capabilities/planner.py` trust gating. (Depends on 4.)
6. `bioagent/integrations/galaxy.py` `GalaxyToolReviewRequired`. (Independent.)
7. `bioagent/controller.py` registry load, `apply_tool_registry_trust`, policy,
   review branch, pipeline methods, helpers. (Depends on 2,3,5,6.)
8. `bioagent/workflow/executor.py` catch + pipeline-state writer. (Depends on 6,7.)
9. `bioagent/cli.py` subparser + handler. (Depends on 7.)
10. `bioagent/validation.py` doctor check. (Depends on 2,3.)
11. `bioagent/tools/registry.py` agent tools. (Depends on 7.)
12. Tests (new + rewrites). (Depends on all.)

## Error Handling

| Condition | Behavior |
|-----------|----------|
| Discovered tool not in trusted registry, inputs bindable | planner → `tool_review_required` (`blocking_issues=["tool_review_required"]`); controller writes `analysis/galaxy_tools/tool_review_required.json` + raises `GalaxyToolReviewRequired`; executor falls back to local bulk RNA-seq if enabled, else writes `tool_review_required` pipeline state. |
| Discovered tool, inputs NOT bindable (metadata lacks count/sample) | planner → `tool_review_required` (existing behavior, [planner.py:154-161](../bioagent/galaxy_capabilities/planner.py#L154-L161)); same controller/executor handling. |
| Trusted tool (`trusted_provenance` or `trusted_validated`), inputs bindable | planner → `tool` auto-run. |
| Trusted `trusted_provenance` tool, `require_validation_for_result_roles=true`, result-bearing output role | planner → `tool_review_required` (`blocking_issues=["tool_validation_required"]`); treated as a tool review. |
| `promote --source-id` not found / not a tool kind | `LookupError` (CLI prints the traceback as today; the workflow promote path does the same for unknown candidates, [controller.py:299-300](../bioagent/controller.py#L299-L300)). |
| `promote --validated` without `--evidence` | `ValueError`. |
| `promote` with `status` not in the two trusted tiers (internal) | `ValueError` from `promote_from_source`. |
| `disable --registry-id` not present | `LookupError`. |
| Tool registry file missing | `GalaxyToolRegistry.load` returns empty registry (no error); doctor emits a `warning`. |
| Trusted-source catalog file missing | `TrustedSourceCatalog.load` returns empty catalog; `promote` then raises `LookupError` for any `source-id`. |
| Galaxy not configured during `validate`/`promote` | `client.show_tool`/`tool_exists` return falsy/short-circuit (see [galaxy.py:189-192](../bioagent/integrations/galaxy.py#L189-L192)); validation records `tool_not_visible` but does not crash. |

## Test Plan

All tests are hermetic (no network, no live Galaxy). Use `unittest` to match the
existing suite. Use `tempfile.TemporaryDirectory` for registry/catalog files.

### `tests/test_galaxy_trusted_sources.py` (new)
- `TrustedSourceCatalog.load` of a written catalog round-trips entries; `get`,
  `tools()`, `workflows()`, `entries_for(kind=…, analysis_subtype=…)` work.
- The committed `configs/galaxy_trusted_sources.toml` loads, contains `iuc_deseq2`
  (kind tool, provider iuc, supports `bulk_rnaseq_count_matrix`, tool_id ends with
  `/deseq2/2.11.40.8`) and `iwc_rnaseq_de` (kind workflow). Assert `content_pinned`
  is False and `ref_pinned` is False for both (Slice 1 leaves them empty).
- Assert `iwc_rnaseq_de` does **NOT** support `bulk_rnaseq_count_matrix`
  (`supports("bulk_rnaseq_count_matrix") is False`) — it is bound to
  `bulk_rnaseq_two_condition_counts`, a subtype Godsgate has no contract for, so the
  IWC workflow can never be auto-selected for the count-matrix contract (locks in the
  P1.3 fix).

### `tests/test_galaxy_tool_registry.py` (new)
- Entry properties: `trusted`/`validated`/`enabled`/`trust_tier` for each status;
  placeholder tool ids are not `has_valid_tool_id()`.
- `to_toml`/`load` round-trip for a `trusted_provenance` entry.
- `promote_from_source(source, status="trusted_provenance")` produces an entry with
  copied roles, `source_id`, and a provenance dict carrying `provider`,
  `source_ref`, `content_sha256`, `content_pinned`.
- `promote_from_source(..., status="trusted_validated", validation={...})` sets
  status and validation; `promote_from_source(..., status="candidate")` raises
  `ValueError`.
- `tool_id_lineage("toolshed.g2.bx.psu.edu/repos/iuc/deseq2/deseq2/2.11.40.8")` ==
  `"toolshed.g2.bx.psu.edu/repos/iuc/deseq2/deseq2"`; `tool_id_lineage("deseq2") ==
  "deseq2"`.
- `match(...)`: exact `tool_id` returns the entry; a **different patch version**
  (`…/deseq2/deseq2/2.11.40.7+galaxy1` vs a pinned `…/2.11.40.8`) still returns the
  entry via lineage match; a different owner/tool (`…/repos/devteam/other/…`) returns
  `None`.
- `apply_tool_registry_trust`: a discovered DESeq2 candidate becomes
  `source="tool_registry"` with `trust_tier`, `input_role_mapping`, and
  `version_drift` in metadata when a matching trusted entry exists (`version_drift is
  True` when the discovered version differs from the pinned version, `False` when
  equal); passes through unchanged otherwise.
- `validate()` reports issues for placeholder/disabled/missing-roles entries.

### `tests/test_galaxy_tools_cli.py` (new)
- Construct a `Settings()` pointing `galaxy_tool_registry.tool_registry_path` and
  `trusted_sources_path` at temp files (copy the seeded catalog into the temp dir),
  build `AutonomousBioPipeline(settings)`, call `promote_galaxy_tool_candidate(
  "iuc_deseq2", analysis_subtype="bulk_rnaseq_count_matrix")`; assert the saved
  registry now has a `trusted_provenance` entry whose `tool_id` matches the source.
- `list_galaxy_tools` returns the promoted entry; `disable_galaxy_tool(registry_id)`
  flips status to `disabled`; `list_galaxy_trusted_sources(kind="tool")` returns the
  DESeq2 source.
- `promote_galaxy_tool_candidate("iuc_deseq2", validated=True)` without evidence
  raises `ValueError`; with `evidence="/tmp/run.json"` produces `trusted_validated`.
- **CLI normalization (covers P1.1):** import `_normalize_argv` and `build_parser`
  from `bioagent.cli`.
  - `_normalize_argv(["galaxy-tools", "promote", "--source-id", "iuc_deseq2",
    "--config", "x.toml"])` returns a list whose first element is `"galaxy-tools"`
    (NOT `"run"`) and where `--config x.toml` appears before `"promote"`.
  - `build_parser().parse_args(_normalize_argv(["galaxy-tools", "list",
    "--config", "x.toml"]))` yields `args.command == "galaxy-tools"` and
    `args.galaxy_tools_command == "list"`.
  - `_normalize_argv(["galaxy-tools"])` keeps `"galaxy-tools"` as argv[0] (no
    subcommand → returned unchanged).

### `tests/test_galaxy_capabilities.py` (rewrite + add)
- **Rewrite** `test_planner_uses_deseq2_tool_when_no_workflow_can_auto_run` →
  `test_planner_requires_review_for_discovered_untrusted_tool`: same inputs, but the
  DESeq2 candidate is discovered-only (`from_tool` default source). Assert
  `plan.execution_kind == "tool_review_required"`, `plan.review_required is True`,
  `"tool_review_required" in plan.blocking_issues`, `plan.auto_run_eligible is
  False`.
- **Add** `test_planner_auto_runs_trusted_registry_tool`: same inputs, but the
  DESeq2 candidate is built with `source="tool_registry"` and
  `metadata={"trust_tier": "provenance", "registry_id": "iuc_deseq2",
  "output_role_mapping": {"differential_expression": "differential_expression"}}`.
  Assert `plan.execution_kind == "tool"`, `plan.auto_run_eligible is True`,
  `plan.input_bindings == {"count_matrix": "count_matrix", "sample_sheet":
  "sample_sheet"}`, and `plan.parameter_bindings["contrast"] == "stress_vs_control"`.
- **Add** `test_planner_auto_runs_trusted_tool_with_empty_live_metadata` (covers
  P1.2): same as above but build the trusted candidate with `inputs={}` (empty live
  `tool_inputs`, the real-world case). Assert it still auto-runs
  (`execution_kind == "tool"`) and `input_bindings` come from the registry's
  `input_role_mapping`. This is the core regression guard: a trusted tool must not
  require live metadata to bind.
- **Add** `test_planner_validation_gate_blocks_provenance_when_required`: trusted
  `provenance` candidate, `policy={"allow_high_confidence_tools": True,
  "require_validation_for_result_roles": True, "result_bearing_output_roles":
  ["differential_expression"]}`. Assert `tool_review_required` with
  `"tool_validation_required" in plan.blocking_issues`. With `trust_tier:
  "validated"` and the same policy, assert auto-run.
- The other capability tests
  (`test_planner_prefers_trusted_workflow_over_supported_tool`,
  `test_planner_blocks_false_positive_tool_without_supported_template`,
  `test_planner_blocks_unsupported_analysis_subtype_even_with_similar_tool`,
  `test_workflow_and_tool_candidates_share_execution_fields`,
  `test_discovery_combines_workflows_and_filters_false_positive_tools`) must remain
  unchanged and still pass.

### `tests/test_galaxy_integration.py` (update)
- **Update** `test_dynamic_galaxy_analysis_uses_supported_deseq2_tool_when_no_workflow_is_safe`:
  seed a trusted tool registry so the DESeq2 tool still auto-runs. After building the
  pipeline, set `pipeline.tool_registry` to a `GalaxyToolRegistry` containing a
  `trusted_provenance` entry for the fake tool id
  (`toolshed.g2.bx.psu.edu/repos/iuc/deseq2/deseq2/2.11.40.8`, server `base`,
  subtype `bulk_rnaseq_count_matrix`, input_roles `{count_matrix: count_matrix,
  sample_sheet: sample_sheet}`, output_roles `{differential_expression:
  differential_expression}`). Keep the existing assertions (`execution_kind ==
  "tool"`, `submitted_tool["input_bindings"] == {...}`, `selected_plan.json`
  exists).
- **Add** `test_dynamic_galaxy_analysis_blocks_discovered_untrusted_tool`: same fake
  client, but `pipeline.tool_registry` is empty and the local bulk RNA-seq fallback
  is disabled (`settings.dataset_acquisition.local_bulk_rnaseq_fallback = False` if
  present; otherwise call `run_dynamic_galaxy_analysis` directly and assert it raises
  `GalaxyToolReviewRequired`). Assert
  `analysis/galaxy_tools/tool_review_required.json` is written. (Calling
  `pipeline.run_dynamic_galaxy_analysis` directly raises `GalaxyToolReviewRequired`;
  assert that and the artifact.)

### Doctor (`tests/test_galaxy_doctor_diagnostics.py` — retarget existing tests)
The 5 existing `test_trusted_workflow_check_*` tests import and call
`_check_galaxy_trusted_workflows` ([test_galaxy_doctor_diagnostics.py:9, 63-118](../tests/test_galaxy_doctor_diagnostics.py#L63-L118)).
Retarget them onto `_check_galaxy_trusted_execution` (update the import) and the new
check name/metadata keys:
- Empty workflow registry **and** empty tool registry, enabled base, one mapped
  subtype → `galaxy.base.trusted_execution` status `warning`; detail contains a
  promote command; metadata `blocked_subtypes` includes `bulk_rnaseq_count_matrix`.
- Missing workflow registry file → single `warning` named `galaxy.trusted_execution`
  referencing the path.
- Trusted **workflow** registry entry → `ok`; metadata `executable_subtypes`
  includes `bulk_rnaseq_count_matrix`; `subtype_coverage["bulk_rnaseq_count_matrix"]
  == "workflow"`.
- Partial coverage (add a second mapped subtype with no trusted backing) → `warning`;
  `blocked_subtypes` includes the uncovered subtype.
- Galaxy disabled (`Settings()`) → single `skipped` named `galaxy.trusted_execution`.
- **NEW (the P1.4 regression guard):** empty workflow registry but a trusted **tool**
  entry promoted for `bulk_rnaseq_count_matrix` → `ok` (subtype covered by the tool),
  `subtype_coverage["bulk_rnaseq_count_matrix"] == "tool"`. Doctor must NOT warn about
  a missing workflow when a trusted tool covers the subtype.

### Focused command
```bash
python3 -m pytest -q \
  tests/test_galaxy_trusted_sources.py \
  tests/test_galaxy_tool_registry.py \
  tests/test_galaxy_tools_cli.py \
  tests/test_galaxy_capabilities.py \
  tests/test_galaxy_integration.py \
  tests/test_galaxy_doctor_diagnostics.py
```

## Acceptance Criteria

- [ ] `python3 -m pytest -q` passes (full suite green).
- [ ] A discovered-only DESeq2 tool never auto-runs: planner returns
      `tool_review_required`; controller raises `GalaxyToolReviewRequired`;
      `analysis/galaxy_tools/tool_review_required.json` is written.
- [ ] A DESeq2 tool matched to a `trusted_provenance` (or `trusted_validated`)
      registry entry auto-runs (`execution_kind == "tool"`).
- [ ] `configs/galaxy_trusted_sources.toml` exists, is committed, loads, and
      contains `iuc_deseq2` + `iwc_rnaseq_de` with empty `source_ref`/
      `content_sha256`.
- [ ] `configs/galaxy_tools.toml` exists with only `[registry]` (no live entries).
- [ ] `python3 -m bioagent.cli galaxy-tools sources --config configs/system.example.toml`
      lists the catalog; `... galaxy-tools list ...` returns `entries: []` before any
      promotion.
- [ ] `python3 -m bioagent.cli galaxy-tools promote --source-id iuc_deseq2
      --analysis-subtype bulk_rnaseq_count_matrix --config configs/system.example.toml`
      writes a `trusted_provenance` entry into the configured registry path. (Run
      against a temp registry path in tests; do not commit a populated
      `configs/galaxy_tools.toml`.)
- [ ] `bioagent doctor` emits a unified `galaxy.<server>.trusted_execution` check
      (workflow OR tool coverage); a trusted tool alone makes its subtype `ok` with no
      contradictory workflow warning.
- [ ] `show-tools` manifest includes `list_galaxy_tools` and
      `validate_galaxy_tool_registry`.
- [ ] `GalaxyToolReviewRequired` is defined and caught by the executor before the
      generic `GalaxyIntegrationError`.
- [ ] Default policy is permissive: with `require_validation_for_result_roles=false`
      (default), a `trusted_provenance` DESeq2 auto-runs.
- [ ] No non-Galaxy code paths changed; `tests/test_portability.py` still passes.
