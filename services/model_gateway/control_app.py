from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import urllib.request
from uuid import uuid4
from urllib.parse import urlsplit

from .environment import deployment_environment, environment_name
from .manifests import WorkerLock, load_worker_lock
from .worker_images import worker_lock_image_recipe_digest

try:
    import modal
except ImportError:  # pragma: no cover - deployment-only module
    modal = None


ASSET_ROOT = Path("/worker-assets")
FAMILY_RE = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
LOCK_ROOT = Path(__file__).with_name("locks")
REMOTE_LOCK_ROOT = Path("/godsgate-locks")


def _credential_free_https(value: str) -> bool:
    parsed = urlsplit(value)
    return bool(
        parsed.scheme == "https"
        and parsed.hostname
        and parsed.username is None
        and parsed.password is None
        and not parsed.query
        and not parsed.fragment
    )


def _validate_against_lock(payload: dict[str, object], lock: WorkerLock) -> None:
    expected: dict[str, object] = {
        "family": lock.family,
        "base_image": lock.base_image,
        "license_gate": lock.license_gate,
        "license_url": lock.license_url,
        "license_digest": lock.license_digest,
        "source_urls": tuple(item.url for item in lock.sources),
        "source_commits": tuple(item.commit for item in lock.sources),
        "asset_urls": tuple(item.url for item in lock.assets),
        "asset_sha256": tuple(item.sha256 for item in lock.assets),
        "operation_versions": lock.operation_versions,
    }
    for key, value in expected.items():
        actual = payload.get(key)
        if isinstance(value, tuple):
            actual = tuple(tuple(item) if isinstance(item, list) else item for item in (actual or ()))
        if actual != value:
            raise ValueError(f"Bootstrap field '{key}' does not match the deployed worker lock.")
    expected_recipe = worker_lock_image_recipe_digest(lock)
    if str(payload.get("image_recipe_digest") or "") != expected_recipe:
        raise ValueError("Bootstrap image recipe digest does not match the deployed worker lock.")


def bootstrap_request(
    payload: dict[str, object],
    *,
    root: Path,
    expected_lock: WorkerLock | None = None,
    gate_receipt: dict[str, object] | None = None,
) -> dict[str, object]:
    """Acquire immutable worker sources/assets inside a provider Volume."""

    family = str(payload.get("family") or "")
    if not FAMILY_RE.fullmatch(family):
        raise ValueError("Worker family is invalid.")
    source_urls = tuple(str(item) for item in payload.get("source_urls", ()))
    source_commits = tuple(str(item) for item in payload.get("source_commits", ()))
    asset_urls = tuple(str(item) for item in payload.get("asset_urls", ()))
    asset_sha256 = tuple(str(item) for item in payload.get("asset_sha256", ()))
    license_url = str(payload.get("license_url") or "")
    license_digest = str(payload.get("license_digest") or "")
    if not source_urls or len(source_urls) != len(source_commits):
        raise ValueError("Worker sources and commits must be paired.")
    if len(asset_urls) != len(asset_sha256):
        raise ValueError("Worker assets and SHA-256 values must be paired.")
    environment = deployment_environment(str(payload.get("environment") or ""))
    if expected_lock is not None:
        _validate_against_lock(payload, expected_lock)
        if expected_lock.license_gate:
            if not gate_receipt or gate_receipt.get("license_digest") != expected_lock.license_digest:
                raise PermissionError("The matching remote license-gate receipt is missing.")
            if gate_receipt.get("gate") != expected_lock.license_gate:
                raise PermissionError("The remote license-gate receipt does not match this worker.")
    if not all(_credential_free_https(url) for url in source_urls + asset_urls):
        raise ValueError("Worker acquisition URLs must be credential-free HTTPS URLs.")
    if not all(COMMIT_RE.fullmatch(commit) for commit in source_commits):
        raise ValueError("Worker sources require full commit hashes.")
    if not all(SHA256_RE.fullmatch(digest) for digest in asset_sha256):
        raise ValueError("Worker assets require SHA-256 digests.")
    if not _credential_free_https(license_url) or not SHA256_RE.fullmatch(license_digest):
        raise ValueError("Worker license terms require an HTTPS URL and SHA-256 digest.")

    family_root = root / family
    source_root = family_root / "sources"
    asset_root = family_root / "assets"
    source_root.mkdir(parents=True, exist_ok=True)
    asset_root.mkdir(parents=True, exist_ok=True)
    license_path = family_root / f"license-{license_digest}.txt"
    if not license_path.exists() or _sha256_file(license_path) != license_digest:
        temporary_license = family_root / f".tmp-license-{uuid4()}"
        urllib.request.urlretrieve(license_url, temporary_license)
        if _sha256_file(temporary_license) != license_digest:
            temporary_license.unlink(missing_ok=True)
            raise ValueError("Worker license terms failed SHA-256 verification.")
        temporary_license.replace(license_path)
    for index, (url, commit) in enumerate(zip(source_urls, source_commits, strict=True)):
        destination = source_root / f"source-{index}-{commit}"
        if destination.exists():
            continue
        temporary = source_root / f".tmp-{uuid4()}"
        temporary.mkdir()
        subprocess.run(["git", "init", str(temporary)], check=True)
        subprocess.run(["git", "-C", str(temporary), "remote", "add", "origin", url], check=True)
        subprocess.run(
            ["git", "-C", str(temporary), "fetch", "--depth", "1", "origin", commit],
            check=True,
        )
        subprocess.run(["git", "-C", str(temporary), "checkout", "--detach", "FETCH_HEAD"], check=True)
        temporary.replace(destination)
    for index, (url, expected) in enumerate(zip(asset_urls, asset_sha256, strict=True)):
        destination = asset_root / f"asset-{index}-{expected}"
        if destination.exists() and _sha256_file(destination) == expected:
            continue
        temporary = asset_root / f".tmp-{uuid4()}"
        urllib.request.urlretrieve(url, temporary)
        if _sha256_file(temporary) != expected:
            temporary.unlink(missing_ok=True)
            raise ValueError(f"Worker asset {index} failed SHA-256 verification.")
        temporary.replace(destination)
    operation_versions = tuple(
        (str(item[0]), str(item[1]))
        for item in payload.get("operation_versions", ())
        if isinstance(item, (list, tuple)) and len(item) == 2
    )
    image_recipe_digest = str(payload.get("image_recipe_digest") or "")
    if not operation_versions or not SHA256_RE.fullmatch(image_recipe_digest):
        raise ValueError("Worker operation versions and image recipe digest are required.")
    immutable = {
        "family": family,
        "environment": environment,
        "base_image": str(payload.get("base_image") or ""),
        "image_recipe_digest": image_recipe_digest,
        "license_gate": str(payload.get("license_gate") or ""),
        "license_url": license_url,
        "license_digest": license_digest,
        "source_urls": list(source_urls),
        "source_commits": list(source_commits),
        "asset_urls": list(asset_urls),
        "asset_sha256": list(asset_sha256),
        "operation_versions": dict(operation_versions),
    }
    manifest_digest = hashlib.sha256(
        json.dumps(immutable, separators=(",", ":"), sort_keys=True).encode("utf-8")
    ).hexdigest()
    manifest_path = family_root / "manifests" / f"{manifest_digest}.json"
    if manifest_path.exists():
        return json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest = {
        **immutable,
        "manifest_digest": manifest_digest,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_manifest = manifest_path.with_name(f".tmp-{uuid4()}")
    temporary_manifest.write_text(
        json.dumps(manifest, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    temporary_manifest.replace(manifest_path)
    return manifest


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


if modal is not None:  # pragma: no cover - runs only in Modal
    deploy_env = deployment_environment()
    app = modal.App(environment_name("godsgate-model-control", deploy_env))
    volume = modal.Volume.from_name(
        environment_name("godsgate-worker-assets", deploy_env), create_if_missing=True
    )
    gate_receipts = modal.Dict.from_name(
        environment_name("godsgate-worker-gates", deploy_env), create_if_missing=True
    )
    image = modal.Image.from_registry(
        "python@sha256:d50fb7611f86d04a3b0471b46d7557818d88983fc3136726336b2a4c657aa30b"
    ).apt_install("git").add_local_dir(str(LOCK_ROOT), str(REMOTE_LOCK_ROOT))

    def _remote_lock(payload: dict[str, object]) -> WorkerLock:
        family = str(payload.get("family") or "")
        if not FAMILY_RE.fullmatch(family):
            raise ValueError("Worker family is invalid.")
        lock = load_worker_lock(REMOTE_LOCK_ROOT / f"{family}.toml")
        _validate_against_lock(payload, lock)
        if deployment_environment(str(payload.get("environment") or "")) != deploy_env:
            raise ValueError("Bootstrap request environment does not match this deployment.")
        return lock

    @app.function(image=image, timeout=60)
    def accept_worker_gate(payload: dict[str, object]) -> dict[str, object]:
        lock = _remote_lock(payload)
        if str(payload.get("accepted_gate") or "") != lock.license_gate:
            raise PermissionError("The submitted acknowledgement does not match the worker gate.")
        receipt = {
            "family": lock.family,
            "gate": lock.license_gate,
            "license_digest": lock.license_digest,
            "environment": deploy_env,
            "accepted_at": datetime.now(timezone.utc).isoformat(),
        }
        gate_receipts[f"{lock.family}:{lock.license_digest}"] = receipt
        return receipt

    @app.function(image=image, timeout=3600, volumes={str(ASSET_ROOT): volume})
    def bootstrap_worker_assets(payload: dict[str, object]) -> dict[str, object]:
        lock = _remote_lock(payload)
        receipt = gate_receipts.get(f"{lock.family}:{lock.license_digest}")
        manifest = bootstrap_request(
            payload,
            root=ASSET_ROOT,
            expected_lock=lock,
            gate_receipt=receipt,
        )
        volume.commit()
        return manifest
else:
    app = None
