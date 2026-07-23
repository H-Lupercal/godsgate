from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from .environment import deployment_environment, environment_name
from .artifacts import VolumeArtifactStore
from .jobs import MemoryJobStore
from .provider_mapping import ProviderMapping
from .worker_runtime import complete_worker_job
from .worker_images import WorkerImageDefinition, worker_image_definitions
from .workers import alphamissense as alphamissense_worker

try:
    import modal
except ImportError:  # pragma: no cover - deployment-only module
    modal = None


ASSET_ROOT = Path("/worker-assets")


def _matching_bootstrap_manifest(
    definition: WorkerImageDefinition,
    payload: dict[str, object],
    *,
    root: Path,
    environment: str,
) -> dict[str, object]:
    if str(payload.get("family") or "") != definition.family:
        raise ValueError("Smoke family does not match the deployed worker image.")
    if str(payload.get("environment") or "") != environment:
        raise ValueError("Smoke environment does not match the deployed worker image.")
    if str(payload.get("image_recipe_digest") or "") != definition.image_recipe_digest:
        raise ValueError("Smoke image recipe digest does not match the deployed worker image.")
    expected_versions = dict(definition.operation_versions)
    supplied_versions = dict(payload.get("operation_versions") or ())
    if supplied_versions != expected_versions:
        raise ValueError("Smoke operation versions do not match the deployed worker image.")
    manifest_root = root / definition.family / "manifests"
    matches: list[dict[str, object]] = []
    for path in manifest_root.glob("*.json"):
        candidate = json.loads(path.read_text(encoding="utf-8"))
        if (
            candidate.get("environment") == environment
            and candidate.get("image_recipe_digest") == definition.image_recipe_digest
            and candidate.get("operation_versions") == expected_versions
        ):
            matches.append(candidate)
    if not matches:
        raise FileNotFoundError("No exact version-matched cloud bootstrap manifest exists.")
    return max(matches, key=lambda item: str(item.get("created_at") or ""))


if modal is not None:  # pragma: no cover - runs only in Modal
    deploy_env = deployment_environment()
    app = modal.App(environment_name("godsgate-model-workers", deploy_env))
    volume = modal.Volume.from_name(
        environment_name("godsgate-worker-assets", deploy_env), create_if_missing=True
    )
    artifact_volume = modal.Volume.from_name(
        environment_name("godsgate-model-artifacts", deploy_env), create_if_missing=True
    )
    job_metadata = modal.Dict.from_name(
        environment_name("godsgate-model-jobs", deploy_env), create_if_missing=True
    )
    worker_manifests = modal.Dict.from_name(
        environment_name("godsgate-worker-manifests", deploy_env), create_if_missing=True
    )

    definitions = {item.family: item for item in worker_image_definitions()}

    def _smoke(definition: WorkerImageDefinition, payload: dict[str, object]) -> dict[str, object]:
        volume.reload()
        bootstrap_manifest = _matching_bootstrap_manifest(
            definition,
            payload,
            root=ASSET_ROOT,
            environment=deploy_env,
        )
        image_id = str(modal.config.get("image_id") or "")
        if not image_id:
            raise RuntimeError("Modal did not expose the final hydrated image ID.")
        receipt = {
            "family": definition.family,
            "environment": deploy_env,
            "modal_image_id": image_id,
            "image_digest": hashlib.sha256(image_id.encode("utf-8")).hexdigest(),
            "image_recipe_digest": definition.image_recipe_digest,
            "operation_versions": dict(definition.operation_versions),
            "bootstrap_manifest_digest": bootstrap_manifest["manifest_digest"],
            "smoked_at": datetime.now(timezone.utc).isoformat(),
            "ready": True,
        }
        receipt_digest = hashlib.sha256(
            json.dumps(receipt, separators=(",", ":"), sort_keys=True).encode("utf-8")
        ).hexdigest()
        path = ASSET_ROOT / definition.family / "smoke-receipts" / f"{receipt_digest}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text(json.dumps(receipt, indent=2, sort_keys=True), encoding="utf-8")
            volume.commit()
        return receipt

    @app.function(image=definitions["lookup"].modal_image(), timeout=300, volumes={str(ASSET_ROOT): volume})
    def smoke_lookup(payload: dict[str, object]) -> dict[str, object]:
        image_receipt = _smoke(definitions["lookup"], payload)
        alpha_result = alphamissense_worker.smoke(ASSET_ROOT)
        manifest = alphamissense_worker.deployment_manifest(
            image_recipe_digest=definitions["lookup"].image_recipe_digest,
            completed_at=str(image_receipt["smoked_at"]),
        )
        worker_manifests["worker_manifest:alphamissense"] = manifest
        return {**image_receipt, "alphamissense": alpha_result}

    @app.function(image=definitions["lookup"].modal_image(), timeout=21_600, volumes={str(ASSET_ROOT): volume})
    def bootstrap_lookup(payload: dict[str, object]) -> dict[str, object]:
        volume.reload()
        _matching_bootstrap_manifest(
            definitions["lookup"], payload, root=ASSET_ROOT, environment=deploy_env
        )
        manifest = alphamissense_worker.bootstrap_index(ASSET_ROOT)
        volume.commit()
        return manifest

    @app.function(
        name="alphamissense",
        image=definitions["lookup"].modal_image(),
        timeout=120,
        volumes={str(ASSET_ROOT): volume, "/model-artifacts": artifact_volume},
    )
    def alphamissense(job_id: str, payload: dict[str, object]) -> dict[str, object]:
        jobs = MemoryJobStore(backing=ProviderMapping(job_metadata))
        artifacts = VolumeArtifactStore(
            "/model-artifacts",
            commit=artifact_volume.commit,
            reload=artifact_volume.reload,
        )
        try:
            output = alphamissense_worker.execute(payload, asset_root=ASSET_ROOT)
            return complete_worker_job(
                job_id=job_id,
                operation="alphamissense",
                output=output,
                jobs=jobs,
                artifacts=artifacts,
                max_output_bytes=alphamissense_worker.MAX_OUTPUT_BYTES,
            )
        except Exception:
            current = jobs.get(job_id)
            if current.state.value == "running":
                jobs.mark_failed(job_id, error_code="worker_execution_failed")
            raise

    @app.function(image=definitions["annotation"].modal_image(), timeout=300, volumes={str(ASSET_ROOT): volume})
    def smoke_annotation(payload: dict[str, object]) -> dict[str, object]:
        return _smoke(definitions["annotation"], payload)

    @app.function(image=definitions["structure"].modal_image(), timeout=300, volumes={str(ASSET_ROOT): volume})
    def smoke_structure(payload: dict[str, object]) -> dict[str, object]:
        return _smoke(definitions["structure"], payload)

    @app.function(image=definitions["design"].modal_image(), timeout=300, volumes={str(ASSET_ROOT): volume})
    def smoke_design(payload: dict[str, object]) -> dict[str, object]:
        return _smoke(definitions["design"], payload)

    @app.function(image=definitions["restricted"].modal_image(), timeout=300, volumes={str(ASSET_ROOT): volume})
    def smoke_restricted(payload: dict[str, object]) -> dict[str, object]:
        return _smoke(definitions["restricted"], payload)
else:
    app = None
