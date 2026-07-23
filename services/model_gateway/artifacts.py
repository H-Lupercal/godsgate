from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
from typing import Callable, MutableMapping, Protocol


class ArtifactError(ValueError):
    """A hosted result artifact violates storage or integrity policy."""


@dataclass(frozen=True)
class StoredArtifact:
    ref: str
    manifest: dict[str, object]


class ArtifactStore(Protocol):
    def put(
        self,
        *,
        job_id: str,
        name: str,
        content: bytes,
        media_type: str,
        max_bytes: int,
    ) -> StoredArtifact: ...

    def read(self, ref: str, *, expected_sha256: str) -> bytes: ...

    def delete(self, ref: str) -> None: ...


class MemoryArtifactStore:
    """Bounded artifact store used by tests and local gateway contract checks.

    The optional backing mapping models a provider Volume shared across gateway
    instance restarts. Production deployment supplies a persistent adapter.
    """

    def __init__(self, *, backing: MutableMapping[str, bytes] | None = None) -> None:
        self._backing = backing if backing is not None else {}

    def put(
        self,
        *,
        job_id: str,
        name: str,
        content: bytes,
        media_type: str,
        max_bytes: int,
    ) -> StoredArtifact:
        value = bytes(content)
        if len(value) > int(max_bytes):
            raise ArtifactError(f"Artifact exceeds the {int(max_bytes)}-byte size ceiling.")
        safe_job = _safe_segment(job_id)
        safe_name = _safe_name(name)
        digest = hashlib.sha256(value).hexdigest()
        ref = f"jobs/{safe_job}/{digest}-{safe_name}"
        self._backing[ref] = value
        return StoredArtifact(
            ref=ref,
            manifest={
                "name": safe_name,
                "media_type": str(media_type),
                "size_bytes": len(value),
                "sha256": digest,
                "ref": ref,
            },
        )

    def read(self, ref: str, *, expected_sha256: str) -> bytes:
        try:
            value = bytes(self._backing[str(ref)])
        except KeyError as exc:
            raise ArtifactError(f"Unknown artifact '{ref}'.") from exc
        digest = hashlib.sha256(value).hexdigest()
        if digest != str(expected_sha256):
            raise ArtifactError("Artifact digest verification failed.")
        return value

    def delete(self, ref: str) -> None:
        self._backing.pop(str(ref), None)


class VolumeArtifactStore:
    """Artifact adapter for a persistent provider Volume mount."""

    def __init__(
        self,
        root: str | Path,
        *,
        commit: Callable[[], None] | None = None,
        reload: Callable[[], None] | None = None,
    ) -> None:
        self._root = Path(root)
        self._root.mkdir(parents=True, exist_ok=True)
        self._commit = commit or (lambda: None)
        self._reload = reload or (lambda: None)

    def put(
        self,
        *,
        job_id: str,
        name: str,
        content: bytes,
        media_type: str,
        max_bytes: int,
    ) -> StoredArtifact:
        value = bytes(content)
        if len(value) > int(max_bytes):
            raise ArtifactError(f"Artifact exceeds the {int(max_bytes)}-byte size ceiling.")
        safe_name = _safe_name(name)
        digest = hashlib.sha256(value).hexdigest()
        ref = f"jobs/{_safe_segment(job_id)}/{digest}-{safe_name}"
        target = self._path(ref)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(target.suffix + ".tmp")
        temporary.write_bytes(value)
        temporary.replace(target)
        self._commit()
        return StoredArtifact(
            ref=ref,
            manifest={
                "name": safe_name,
                "media_type": str(media_type),
                "size_bytes": len(value),
                "sha256": digest,
                "ref": ref,
            },
        )

    def read(self, ref: str, *, expected_sha256: str) -> bytes:
        self._reload()
        try:
            value = self._path(ref).read_bytes()
        except OSError as exc:
            raise ArtifactError(f"Unknown artifact '{ref}'.") from exc
        if hashlib.sha256(value).hexdigest() != str(expected_sha256):
            raise ArtifactError("Artifact digest verification failed.")
        return value

    def delete(self, ref: str) -> None:
        self._reload()
        target = self._path(ref)
        if target.exists():
            target.unlink()
            self._commit()
            self._reload()
        if target.exists():
            raise ArtifactError(f"Artifact '{ref}' could not be deleted from the Volume.")

    def _path(self, ref: str) -> Path:
        parts = str(ref).split("/")
        if len(parts) != 3 or parts[0] != "jobs":
            raise ArtifactError("Artifact reference is invalid.")
        return self._root / "jobs" / _safe_segment(parts[1]) / _safe_name(parts[2])


def _safe_segment(value: object) -> str:
    normalized = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(value or "").strip()).strip("-")
    if not normalized:
        raise ArtifactError("Artifact job identifier is required.")
    return normalized[:128]


def _safe_name(value: object) -> str:
    name = str(value or "").strip().rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    normalized = re.sub(r"[^A-Za-z0-9_.-]+", "-", name).strip(".-")
    if not normalized:
        raise ArtifactError("Artifact name is required.")
    return normalized[:128]
