# Galaxy Integration

Godsgate targets `https://usegalaxy.org` as the default Galaxy host.

## Supported architecture

- API-first submission, polling, and artifact download
- browser fallback reserved for gaps in API coverage
- Galaxy is used through Hermes-orchestrated Godsgate workflows, not as a separate manual path

## Config

Set the `[galaxy]` section in `configs/system.toml`:

```toml
[galaxy]
enabled = true
base_url = "https://usegalaxy.org"
api_key = "..."
history_name_prefix = "godsgate"
browser_fallback = true
```

## Artifacts

Galaxy-backed runs write:

- `analysis/galaxy_jobs.json`
- `analysis/workflow_decisions.json`
- `analysis/execution_summary.json`
- downloaded artifacts under the configured Galaxy download directory
