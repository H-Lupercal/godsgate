from __future__ import annotations

from pathlib import Path

import pytest

from services.model_gateway.manifests import ManifestError, load_worker_lock
from services.model_gateway.worker_images import worker_image_definitions


ROOT = Path(__file__).resolve().parents[1]


def test_every_worker_family_has_an_immutable_lock_and_isolated_image() -> None:
    definitions = worker_image_definitions()

    assert {item.family for item in definitions} == {
        "lookup",
        "annotation",
        "structure",
        "design",
        "restricted",
    }
    assert len({item.lock_path for item in definitions}) == len(definitions)
    for definition in definitions:
        lock = load_worker_lock(ROOT / definition.lock_path)
        assert lock.family == definition.family
        assert "@sha256:" in lock.base_image
        assert len(lock.base_image.rsplit("@sha256:", 1)[1]) == 64
        assert all(len(source.commit) == 40 for source in lock.sources)
        assert all(len(asset.sha256) == 64 for asset in lock.assets)
        assert lock.license_url.startswith("https://")
        assert len(lock.license_digest) == 64
        assert definition.operation_versions
        assert len(definition.image_recipe_digest) == 64


@pytest.mark.parametrize(
    "content",
    [
        'family="bad"\nbase_image="python:latest"\n',
        'family="bad"\nbase_image="sha256:' + "a" * 64 + '"\n[[sources]]\nurl="https://example.test/repo.git"\ncommit="main"\n',
        'family="bad"\nbase_image="sha256:' + "a" * 64 + '"\n[[assets]]\nurl="https://example.test/model.bin"\nsha256=""\n',
    ],
)
def test_worker_lock_rejects_mutable_or_unverified_inputs(
    tmp_path: Path,
    content: str,
) -> None:
    path = tmp_path / "bad.toml"
    path.write_text(content, encoding="utf-8")

    with pytest.raises(ManifestError):
        load_worker_lock(path)


def test_image_families_do_not_share_model_runtime_packages() -> None:
    definitions = {item.family: item for item in worker_image_definitions()}

    assert "torch" not in definitions["lookup"].python_packages
    assert "jax" not in definitions["lookup"].python_packages
    assert definitions["design"].python_packages != definitions["annotation"].python_packages


@pytest.mark.parametrize(
    "package",
    ["torch", "torch>=2", "torch~=2.7", "torch@main", "torch @ git+https://example.test/x.git@main"],
)
def test_worker_lock_rejects_non_exact_package_pins(tmp_path: Path, package: str) -> None:
    path = tmp_path / "bad.toml"
    path.write_text(
        '\n'.join(
            [
                'family="bad"',
                'base_image="python@sha256:' + "a" * 64 + '"',
                'license_gate="gate"',
                'license_url="https://example.test/license"',
                'license_digest="' + "b" * 64 + '"',
                f'python_packages=["{package}"]',
                '[operation_versions]',
                'test="1"',
                '[[sources]]',
                'url="https://example.test/repo.git"',
                'commit="' + "c" * 40 + '"',
            ]
        ),
        encoding="utf-8",
    )
    with pytest.raises(ManifestError, match="exact"):
        load_worker_lock(path)


@pytest.mark.parametrize(
    "url",
    [
        "https://user:pass@example.test/repo.git",
        "https://example.test/repo.git?token=secret",
        "https://example.test/repo.git#signed",
    ],
)
def test_worker_lock_rejects_secret_bearing_urls(tmp_path: Path, url: str) -> None:
    path = tmp_path / "bad.toml"
    path.write_text(
        '\n'.join(
            [
                'family="bad"',
                'base_image="python@sha256:' + "a" * 64 + '"',
                'license_gate="gate"',
                'license_url="https://example.test/license"',
                'license_digest="' + "b" * 64 + '"',
                'python_packages=[]',
                '[operation_versions]',
                'test="1"',
                '[[sources]]',
                f'url="{url}"',
                'commit="' + "c" * 40 + '"',
            ]
        ),
        encoding="utf-8",
    )
    with pytest.raises(ManifestError, match="credential-free"):
        load_worker_lock(path)


def test_worker_images_are_attached_to_a_deployable_modal_app() -> None:
    source = (ROOT / "services/model_gateway/worker_build_app.py").read_text(encoding="utf-8")
    assert 'modal.App(environment_name("godsgate-model-workers"' in source
    assert 'image=definitions["lookup"].modal_image()' in source
    for family in ("lookup", "annotation", "structure", "design", "restricted"):
        assert f"def smoke_{family}" in source
