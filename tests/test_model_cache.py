from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from bioagent.integrations.model_cache import (
    ModelCacheKey,
    validate_cached_artifacts,
)


def _key(**overrides: object) -> ModelCacheKey:
    values: dict[str, object] = {
        "backend": "esmfold-local",
        "model": "esmfold_v1",
        "model_version": "1.0",
        "input_hash": "input-digest",
        "parameters": {"recycles": 3, "chunk_size": 128},
        "asset_versions": {"weights": "sha256:abc", "database": "2026-01"},
    }
    values.update(overrides)
    return ModelCacheKey(**values)  # type: ignore[arg-type]


def test_cache_digest_is_canonical_across_mapping_order() -> None:
    first = _key(
        parameters={"recycles": 3, "chunk_size": 128},
        asset_versions={"weights": "sha256:abc", "database": "2026-01"},
    )
    second = _key(
        parameters={"chunk_size": 128, "recycles": 3},
        asset_versions={"database": "2026-01", "weights": "sha256:abc"},
    )

    assert first.digest() == second.digest()


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("model", "esmfold_v2"),
        ("model_version", "2.0"),
        ("parameters", {"recycles": 4, "chunk_size": 128}),
        ("asset_versions", {"weights": "sha256:def", "database": "2026-01"}),
    ],
)
def test_cache_digest_changes_with_reuse_sensitive_input(field: str, value: object) -> None:
    assert _key().digest() != _key(**{field: value}).digest()


@pytest.mark.parametrize(
    "key",
    [
        _key(model_version=""),
        _key(model_version="unknown"),
        _key(asset_versions={"weights": ""}),
        _key(asset_versions={"weights": "unknown"}),
        _key(asset_versions={"weights": None}),  # type: ignore[dict-item]
    ],
)
def test_unknown_model_or_asset_version_prevents_reuse(key: ModelCacheKey) -> None:
    with pytest.raises(ValueError, match="versions are required"):
        key.digest()


def test_cached_artifacts_must_be_inside_root_and_match_hashes(tmp_path: Path) -> None:
    cache_root = tmp_path / "cache"
    cache_root.mkdir()
    artifact = cache_root / "result.pdb"
    artifact.write_bytes(b"MODEL\nEND\n")
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()

    assert validate_cached_artifacts(
        (artifact,),
        {str(artifact): digest},
        cache_root=cache_root,
    )
    assert not validate_cached_artifacts(
        (artifact,),
        {str(artifact): "0" * 64},
        cache_root=cache_root,
    )


def test_cached_artifacts_reject_path_traversal(tmp_path: Path) -> None:
    cache_root = tmp_path / "cache"
    cache_root.mkdir()
    outside = tmp_path / "outside.pdb"
    outside.write_text("MODEL\nEND\n", encoding="utf-8")

    assert not validate_cached_artifacts(
        (outside,),
        {str(outside): hashlib.sha256(outside.read_bytes()).hexdigest()},
        cache_root=cache_root,
    )
