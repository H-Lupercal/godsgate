from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from urllib.parse import quote, urlparse

from bioagent.galaxy_sources.manifest import TrustedSourceCatalog, TrustedSourceEntry
from bioagent.utils import http_get_bytes, http_get_json


@dataclass
class SourceRefreshResult:
    source_id: str
    status: str
    resolved_ref: str = ""
    content_sha256: str = ""
    detail: str = ""


def _fetch_source_artifact(*, source_repo: str, ref: str, content_path: str, timeout: float = 30.0) -> bytes:
    """Network boundary: fetch raw bytes for a source artifact."""

    repo = str(source_repo or "").strip().rstrip("/")
    resolved_ref = str(ref or "").strip()
    path = quote(str(content_path or "").strip().lstrip("/"), safe="/")
    if not repo or not resolved_ref or not path:
        raise ValueError("source_repo, ref, and content_path are required to fetch a source artifact.")
    return http_get_bytes(f"{repo}/raw/{quote(resolved_ref, safe='')}/{path}", timeout=int(timeout))


def _resolve_ref(*, source_repo: str, ref: str | None, branch: str = "main", timeout: float = 30.0) -> str:
    """Network boundary: resolve a GitHub branch to a commit SHA unless ref is supplied."""

    explicit_ref = str(ref or "").strip()
    if explicit_ref:
        return explicit_ref
    owner_repo = _github_owner_repo(source_repo)
    if owner_repo is None:
        raise ValueError(f"Cannot resolve a source_ref automatically for non-GitHub source repo: {source_repo}")
    owner, repo = owner_repo
    payload = http_get_json(
        f"https://api.github.com/repos/{quote(owner, safe='')}/{quote(repo, safe='')}/commits/{quote(str(branch or 'main'), safe='')}",
        timeout=int(timeout),
    )
    resolved = str(dict(payload or {}).get("sha") or "").strip() if isinstance(payload, dict) else ""
    if not resolved:
        raise RuntimeError(f"GitHub commit response for {owner}/{repo} did not include a sha.")
    return resolved


def refresh_catalog(
    catalog: TrustedSourceCatalog,
    *,
    only_source_ids: list[str] | None = None,
    ref: str | None = None,
    branch: str = "main",
) -> tuple[TrustedSourceCatalog, list[SourceRefreshResult]]:
    """Build a proposed catalog with resolved source refs and content hashes."""

    desired_ids = {_safe_source_id(source_id) for source_id in list(only_source_ids or []) if str(source_id).strip()}
    known_ids = {entry.source_id for entry in catalog.entries}
    missing_ids = sorted(desired_ids - known_ids)
    if missing_ids:
        raise LookupError(f"Trusted source id(s) not found in {catalog.path}: {', '.join(missing_ids)}")

    proposed_entries = [_clone_entry(entry) for entry in catalog.entries]
    proposed = TrustedSourceCatalog(catalog.path, proposed_entries)
    proposed_by_id = {entry.source_id: entry for entry in proposed.entries}
    current_by_id = {entry.source_id: entry for entry in catalog.entries}
    results: list[SourceRefreshResult] = []

    for source_id in sorted(desired_ids or known_ids):
        current = current_by_id[source_id]
        proposed_entry = proposed_by_id[source_id]
        try:
            if not current.source_repo.strip():
                raise ValueError("source_repo is empty")
            if not current.content_path.strip():
                raise ValueError("content_path is empty")
            resolved_ref = _resolve_ref(source_repo=current.source_repo, ref=ref, branch=branch)
            payload = _fetch_source_artifact(
                source_repo=current.source_repo,
                ref=resolved_ref,
                content_path=current.content_path,
            )
            digest = sha256(payload).hexdigest()
            proposed_entry.source_ref = resolved_ref
            proposed_entry.content_sha256 = digest
            status = "unchanged" if current.source_ref == resolved_ref and current.content_sha256 == digest else "updated"
            results.append(
                SourceRefreshResult(
                    source_id=source_id,
                    status=status,
                    resolved_ref=resolved_ref,
                    content_sha256=digest,
                    detail=f"Resolved {current.content_path} at {resolved_ref}.",
                )
            )
        except Exception as exc:
            results.append(
                SourceRefreshResult(
                    source_id=source_id,
                    status="unresolved",
                    resolved_ref=current.source_ref,
                    content_sha256=current.content_sha256,
                    detail=str(exc),
                )
            )

    return proposed, results


def _clone_entry(entry: TrustedSourceEntry) -> TrustedSourceEntry:
    return TrustedSourceEntry.from_dict(entry.source_id, entry.to_dict())


def _github_owner_repo(source_repo: str) -> tuple[str, str] | None:
    parsed = urlparse(str(source_repo or "").strip())
    if parsed.netloc.lower() != "github.com":
        return None
    parts = [part for part in parsed.path.strip("/").split("/") if part]
    if len(parts) < 2:
        return None
    repo = parts[1]
    if repo.endswith(".git"):
        repo = repo[:-4]
    return parts[0], repo


def _safe_source_id(value: str) -> str:
    return "_".join(str(value or "").strip().lower().replace("-", "_").split())
