from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import hashlib
import hmac
import json
from pathlib import Path


@dataclass(frozen=True)
class ModelCacheKey:
    backend: str
    model: str
    model_version: str
    input_hash: str
    parameters: Mapping[str, object]
    asset_versions: Mapping[str, str]

    def digest(self) -> str:
        if (
            not str(self.backend).strip()
            or not str(self.model).strip()
            or not _known_version(self.model_version)
            or not str(self.input_hash).strip()
            or any(not _known_version(value) for value in self.asset_versions.values())
        ):
            raise ValueError("model and asset versions are required for cache reuse")
        payload = {
            "backend": self.backend,
            "model": self.model,
            "model_version": self.model_version,
            "input_hash": self.input_hash,
            "parameters": dict(self.parameters),
            "asset_versions": dict(self.asset_versions),
        }
        encoded = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()


def _known_version(value: object) -> bool:
    if not isinstance(value, str):
        return False
    normalized = value.strip().lower()
    return bool(normalized and normalized not in {"none", "unknown", "unversioned"})


def validate_cached_artifacts(
    paths: Sequence[str | Path],
    expected_hashes: Mapping[str | Path, str],
    *,
    cache_root: str | Path,
) -> bool:
    """Return true only when every requested artifact is safe and unchanged."""

    if not paths:
        return False
    root = Path(cache_root).expanduser().resolve()
    expected = {str(path): str(digest).strip().lower() for path, digest in expected_hashes.items()}
    for raw_path in paths:
        candidate = Path(raw_path).expanduser()
        if not candidate.is_absolute():
            candidate = root / candidate
        try:
            resolved = candidate.resolve(strict=True)
            resolved.relative_to(root)
        except (FileNotFoundError, OSError, ValueError):
            return False
        if not resolved.is_file():
            return False
        expected_digest = expected.get(str(raw_path))
        if not expected_digest:
            return False
        actual_digest = _sha256_file(resolved)
        if not hmac.compare_digest(actual_digest, expected_digest):
            return False
    return True


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
