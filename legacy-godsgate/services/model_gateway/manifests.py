from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import tomllib
from urllib.parse import urlsplit


SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
PACKAGE_PIN_RE = re.compile(r"^[A-Za-z0-9_.-]+==[^<>=!~\s]+$")


class ManifestError(ValueError):
    """A worker lock contains mutable or unverifiable acquisition inputs."""


@dataclass(frozen=True)
class SourceLock:
    url: str
    commit: str


@dataclass(frozen=True)
class AssetLock:
    url: str
    sha256: str


@dataclass(frozen=True)
class WorkerLock:
    family: str
    base_image: str
    license_gate: str
    license_url: str
    license_digest: str
    python_packages: tuple[str, ...]
    sources: tuple[SourceLock, ...]
    assets: tuple[AssetLock, ...]
    operation_versions: tuple[tuple[str, str], ...]


def _require_public_https_url(value: str, *, label: str) -> None:
    parsed = urlsplit(value)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ManifestError(f"{label} must be a credential-free HTTPS URL.")


def load_worker_lock(path: str | Path) -> WorkerLock:
    lock_path = Path(path)
    try:
        payload = tomllib.loads(lock_path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ManifestError(f"Could not read worker lock '{lock_path}'.") from exc
    family = str(payload.get("family") or "").strip()
    base_image = str(payload.get("base_image") or "").strip()
    if not family:
        raise ManifestError("Worker lock family is required.")
    if "@sha256:" not in base_image:
        raise ManifestError("Worker base image must use an immutable SHA-256 digest.")
    image_digest = base_image.rsplit("@sha256:", 1)[1]
    if not SHA256_RE.fullmatch(image_digest):
        raise ManifestError("Worker base image digest is invalid.")
    sources = tuple(
        SourceLock(url=str(item.get("url") or ""), commit=str(item.get("commit") or ""))
        for item in payload.get("sources", [])
        if isinstance(item, dict)
    )
    if not sources:
        raise ManifestError("Worker lock must pin at least one source repository.")
    for source in sources:
        _require_public_https_url(source.url, label="Worker source")
        if not COMMIT_RE.fullmatch(source.commit):
            raise ManifestError("Worker sources require HTTPS URLs and full commit hashes.")
    assets = tuple(
        AssetLock(url=str(item.get("url") or ""), sha256=str(item.get("sha256") or ""))
        for item in payload.get("assets", [])
        if isinstance(item, dict)
    )
    for asset in assets:
        _require_public_https_url(asset.url, label="Worker asset")
        if not SHA256_RE.fullmatch(asset.sha256):
            raise ManifestError("Worker assets require HTTPS URLs and SHA-256 digests.")
    packages = tuple(str(item) for item in payload.get("python_packages", []) if str(item))
    if any(not PACKAGE_PIN_RE.fullmatch(package) for package in packages):
        raise ManifestError("Worker packages must use exact name==version pins.")
    license_url = str(payload.get("license_url") or "")
    license_digest = str(payload.get("license_digest") or "")
    _require_public_https_url(license_url, label="Worker license terms")
    if not SHA256_RE.fullmatch(license_digest):
        raise ManifestError("Worker license terms require an HTTPS URL and SHA-256 digest.")
    raw_versions = payload.get("operation_versions", {})
    if not isinstance(raw_versions, dict) or not raw_versions:
        raise ManifestError("Worker lock must declare at least one operation version.")
    operation_versions = tuple(
        sorted((str(operation), str(version)) for operation, version in raw_versions.items())
    )
    if any(not operation or not version for operation, version in operation_versions):
        raise ManifestError("Worker operation versions must be non-empty.")
    return WorkerLock(
        family=family,
        base_image=base_image,
        license_gate=str(payload.get("license_gate") or ""),
        license_url=license_url,
        license_digest=license_digest,
        python_packages=packages,
        sources=sources,
        assets=assets,
        operation_versions=operation_versions,
    )
