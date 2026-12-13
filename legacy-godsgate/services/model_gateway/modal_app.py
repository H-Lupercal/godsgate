from __future__ import annotations

from typing import Callable

from .contracts import GatewayContractError, GatewayService
from .artifacts import VolumeArtifactStore
from .dispatch import HostedDispatchService
from .jobs import MemoryJobStore
from .worker_catalog import DeploymentManifest, WorkerCatalog, WorkerDefinition
from .environment import deployment_environment, environment_name
from .provider_mapping import ProviderMapping
from .worker_images import worker_image_definitions
from .workers import alphamissense as alphamissense_worker


OPERATION_VERSIONS = {
    "alphamissense": "2026-07",
    "alphafold3": "3",
    "boltz2": "2.2.1",
    "chai1": "0.6",
    "clean": "1",
    "colabfold": "1.5",
    "deeploc": "2.1",
    "deepfri": "1",
    "diffdock": "2",
    "esmfold": "1",
    "evo2_score": "1",
    "eggnog_lookup": "1",
    "openfold3": "1.5.0",
    "noncode_lookup": "1",
    "proteinmpnn": "1",
    "rfdiffusion": "1.1",
}


def _unconfigured_dispatch(operation: str, _payload: dict[str, object]) -> dict[str, object]:
    raise GatewayContractError(
        f"Hosted worker '{operation}' is not deployed in this gateway release."
    )


def build_fastapi_app(
    *,
    dispatch: Callable[[str, dict[str, object]], dict[str, object]] | None = None,
    dispatch_service: HostedDispatchService | None = None,
):
    try:
        from fastapi import FastAPI, HTTPException
    except ImportError as exc:  # pragma: no cover - exercised in deployment packaging
        raise RuntimeError("Install the 'gateway' optional dependencies.") from exc

    service = GatewayService(
        operations=OPERATION_VERSIONS,
        dispatch=dispatch or _unconfigured_dispatch,
        ready_operations=set() if dispatch is None else None,
        dispatch_service=dispatch_service,
    )
    api = FastAPI(title="Godsgate Hosted Model Gateway", version="1")

    @api.get("/v1/health/ready")
    def health() -> dict[str, object]:
        return service.health()

    @api.get("/v1/metadata")
    def metadata() -> dict[str, object]:
        return service.metadata()

    @api.post("/v1/jobs")
    def submit(envelope: dict[str, object]) -> dict[str, object]:
        try:
            return service.submit(envelope)
        except GatewayContractError as exc:
            raise HTTPException(
                status_code=409 if exc.blocker == "managed_endpoint_missing" else 422,
                detail={"message": str(exc), "blocker": exc.blocker},
            ) from exc

    @api.get("/v1/jobs/{job_id}/status")
    def status(job_id: str) -> dict[str, object]:
        try:
            return service.status(job_id)
        except GatewayContractError as exc:
            raise HTTPException(
                status_code=404,
                detail={"message": str(exc), "blocker": exc.blocker},
            ) from exc

    @api.get("/v1/jobs/{job_id}/result")
    def result(job_id: str) -> dict[str, object]:
        try:
            return service.result(job_id)
        except GatewayContractError as exc:
            raise HTTPException(
                status_code=409,
                detail={"message": str(exc), "blocker": exc.blocker},
            ) from exc

    return api


def worker_definitions() -> list[WorkerDefinition]:
    lookup = next(
        item for item in worker_image_definitions() if item.family == "lookup"
    )
    return [
        WorkerDefinition(
            operation="alphamissense",
            contract_version=alphamissense_worker.CONTRACT_VERSION,
            deployment_name="alphamissense",
            image_digest=f"sha256:{lookup.image_recipe_digest}",
            model_digest=f"sha256:{alphamissense_worker.DATASET_SHA256}",
            model_version=alphamissense_worker.MODEL_VERSION,
            code_digest=alphamissense_worker.code_digest(),
            timeout_seconds=120,
            max_input_bytes=alphamissense_worker.MAX_INPUT_BYTES,
            max_output_bytes=alphamissense_worker.MAX_OUTPUT_BYTES,
            requires_gpu=False,
            license_gate=alphamissense_worker.LICENSE_GATE,
        )
    ]


def load_manifests(remote: object) -> dict[str, DeploymentManifest]:
    manifests: dict[str, DeploymentManifest] = {}
    for operation in OPERATION_VERSIONS:
        raw = remote.get(f"worker_manifest:{operation}")  # type: ignore[attr-defined]
        if isinstance(raw, dict):
            manifests[operation] = DeploymentManifest.from_dict(raw)
    return manifests


try:  # Modal is deployment-only and intentionally absent from the core runtime.
    import modal  # type: ignore
except ImportError:  # pragma: no cover - normal for the Godsgate client environment
    modal = None


if modal is not None:  # pragma: no cover - evaluated by Modal during deployment
    deploy_env = deployment_environment()
    app = modal.App(environment_name("godsgate-model-gateway", deploy_env))
    image = modal.Image.debian_slim().pip_install("fastapi>=0.115")
    artifact_volume = modal.Volume.from_name(
        environment_name("godsgate-model-artifacts", deploy_env),
        create_if_missing=True,
    )
    job_metadata = modal.Dict.from_name(
        environment_name("godsgate-model-jobs", deploy_env),
        create_if_missing=True,
    )
    worker_manifests = modal.Dict.from_name(
        environment_name("godsgate-worker-manifests", deploy_env),
        create_if_missing=True,
    )

    @app.function(
        image=image,
        cpu=1,
        timeout=60,
        volumes={"/model-artifacts": artifact_volume},
    )
    @modal.asgi_app(requires_proxy_auth=True)
    def api():
        jobs = MemoryJobStore(backing=ProviderMapping(job_metadata))
        artifacts = VolumeArtifactStore(
            "/model-artifacts",
            commit=artifact_volume.commit,
            reload=artifact_volume.reload,
        )
        catalog = WorkerCatalog(
            worker_definitions(),
            manifests=load_manifests(worker_manifests),
        )

        def spawn(**kwargs: object) -> str:
            function = modal.Function.from_name(
                environment_name("godsgate-model-workers", deploy_env),
                str(kwargs["deployment_name"]),
            )
            call = function.spawn(
                job_id=str(kwargs["job_id"]),
                payload=dict(kwargs["payload"]),  # type: ignore[arg-type]
            )
            return str(call.object_id)

        def cancel(external_ref: str) -> None:
            modal.FunctionCall.from_id(external_ref).cancel(terminate_containers=True)

        dispatcher = HostedDispatchService(
            catalog=catalog,
            jobs=jobs,
            artifacts=artifacts,
            spawn=spawn,
            cancel=cancel,
        )
        return build_fastapi_app(dispatch_service=dispatcher)

    @app.function(
        image=image,
        cpu=1,
        timeout=300,
        schedule=modal.Period(hours=1),
        volumes={"/model-artifacts": artifact_volume},
    )
    def cleanup_expired_jobs() -> dict[str, int]:
        jobs = MemoryJobStore(backing=ProviderMapping(job_metadata))
        artifacts = VolumeArtifactStore(
            "/model-artifacts",
            commit=artifact_volume.commit,
            reload=artifact_volume.reload,
        )
        catalog = WorkerCatalog(
            worker_definitions(),
            manifests=load_manifests(worker_manifests),
        )
        dispatcher = HostedDispatchService(
            catalog=catalog,
            jobs=jobs,
            artifacts=artifacts,
            spawn=lambda **_kwargs: "",
            cancel=lambda external_ref: modal.FunctionCall.from_id(
                external_ref
            ).cancel(terminate_containers=True),
        )
        return dispatcher.maintain()
else:
    app = None
