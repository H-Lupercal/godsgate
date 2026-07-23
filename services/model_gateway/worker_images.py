from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

from .manifests import WorkerLock, load_worker_lock


LOCK_ROOT = Path(__file__).with_name("locks")
LOCK_REPOSITORY_ROOT = Path("services/model_gateway/locks")


@dataclass(frozen=True)
class WorkerImageDefinition:
    family: str
    lock_path: str
    base_image: str
    python_packages: tuple[str, ...]
    source_commits: tuple[str, ...]
    operation_versions: tuple[tuple[str, str], ...]

    @property
    def image_recipe_digest(self) -> str:
        return _recipe_digest(
            base_image=self.base_image,
            python_packages=self.python_packages,
            source_commits=self.source_commits,
            operation_versions=self.operation_versions,
        )

    def modal_image(self):
        try:
            import modal
        except ImportError as exc:
            raise RuntimeError("Install the gateway extra before building worker images.") from exc
        image = modal.Image.from_registry(self.base_image)
        if self.python_packages:
            image = image.pip_install(*self.python_packages)
        return image


def _recipe_digest(
    *,
    base_image: str,
    python_packages: tuple[str, ...],
    source_commits: tuple[str, ...],
    operation_versions: tuple[tuple[str, str], ...],
) -> str:
    encoded = json.dumps(
        {
            "base_image": base_image,
            "python_packages": python_packages,
            "source_commits": source_commits,
            "operation_versions": operation_versions,
        },
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def lock_image_recipe_digest(lock_path: str | Path) -> str:
    lock = load_worker_lock(lock_path)
    return worker_lock_image_recipe_digest(lock)


def worker_lock_image_recipe_digest(lock: WorkerLock) -> str:
    return _recipe_digest(
        base_image=lock.base_image,
        python_packages=lock.python_packages,
        source_commits=tuple(source.commit for source in lock.sources),
        operation_versions=lock.operation_versions,
    )

def worker_image_definitions() -> list[WorkerImageDefinition]:
    definitions: list[WorkerImageDefinition] = []
    for family in ("lookup", "annotation", "structure", "design", "restricted"):
        relative = LOCK_REPOSITORY_ROOT / f"{family}.toml"
        lock = load_worker_lock(LOCK_ROOT / f"{family}.toml")
        definitions.append(
            WorkerImageDefinition(
                family=family,
                lock_path=str(relative),
                base_image=lock.base_image,
                python_packages=lock.python_packages,
                source_commits=tuple(source.commit for source in lock.sources),
                operation_versions=lock.operation_versions,
            )
        )
    return definitions
