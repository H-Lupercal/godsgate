from __future__ import annotations

import inspect
from pathlib import Path
import subprocess

import pytest

from bioagent.config import (
    AlphaFold3Settings,
    DesignModeSettings,
    FunctionPredictionSettings,
    LocalComplexSettings,
    ProteinFeatureSettings,
    StructurePredictionSettings,
)
from bioagent.integrations.alphafold3 import AlphaFold3Client
from bioagent.integrations.design_mode import DesignModeClient
from bioagent.integrations.function_prediction import FunctionPredictionClient
from bioagent.integrations.local_complex import LocalComplexClient
from bioagent.integrations.model_service import (
    CapabilityReadiness,
    ModelBlocker,
    ModelServiceRequestError,
)
from bioagent.integrations.modal_gateway import ModalGatewayClient
from bioagent.config import ModalGatewaySettings
from bioagent.integrations.protein_features import ProteinFeatureClient
from bioagent.integrations.structure_prediction import StructurePredictionClient


class ExplodingRunner:
    def __getattr__(self, name: str):
        raise AssertionError(f"local runner attribute must not be accessed: {name}")


def _blocker(value: CapabilityReadiness | tuple[bool, str | None]) -> str | None:
    if isinstance(value, CapabilityReadiness):
        return value.blocker
    return value[1]


@pytest.mark.parametrize(
    "client",
    [
        StructurePredictionClient(
            StructurePredictionSettings(enabled=True, backend="esmfold_local"),
            esmfold_runner=ExplodingRunner(),  # type: ignore[arg-type]
        ),
        StructurePredictionClient(
            StructurePredictionSettings(enabled=True, backend="colabfold"),
            colabfold_runner=ExplodingRunner(),  # type: ignore[arg-type]
        ),
        LocalComplexClient(
            LocalComplexSettings(enabled=True, backend="boltz2"),
            boltz_runner=ExplodingRunner(),  # type: ignore[arg-type]
        ),
        FunctionPredictionClient(
            FunctionPredictionSettings(
                enabled=True,
                backend="deepfri",
                license_accepted=True,
            ),
            deepfri_runner=ExplodingRunner(),  # type: ignore[arg-type]
        ),
        DesignModeClient(
            DesignModeSettings(enabled=True, biosecurity_ack=True),
        ),
        AlphaFold3Client(
            AlphaFold3Settings(
                enabled=True,
                weights_terms_accepted=True,
                non_commercial_ack=True,
            )
        ),
    ],
)
def test_model_clients_without_gateway_report_managed_endpoint_missing(client) -> None:
    assert _blocker(client.readiness()) == ModelBlocker.MANAGED_ENDPOINT_MISSING.value


def test_deeploc_without_gateway_reports_managed_endpoint_missing() -> None:
    client = ProteinFeatureClient(
        ProteinFeatureSettings(enabled=True, license_accepted=True)
    )

    assert (
        _blocker(client.localization_readiness())
        == ModelBlocker.MANAGED_ENDPOINT_MISSING.value
    )
    with pytest.raises(ModelServiceRequestError) as caught:
        client.predict_localization("MKTAYIAK")
    assert caught.value.blocker == ModelBlocker.MANAGED_ENDPOINT_MISSING.value


def test_enabled_model_execution_entrypoints_fail_before_local_runner_access() -> None:
    clients_and_calls = [
        (
            StructurePredictionClient(
                StructurePredictionSettings(enabled=True, backend="esmfold_local"),
                esmfold_runner=ExplodingRunner(),  # type: ignore[arg-type]
            ),
            lambda client: client.predict_structure("MKTAYIAK"),
        ),
        (
            LocalComplexClient(
                LocalComplexSettings(enabled=True, backend="boltz2"),
                boltz_runner=ExplodingRunner(),  # type: ignore[arg-type]
            ),
            lambda client: client.predict_complex(
                [{"id": "A", "sequence": "MKTAYIAK"}]
            ),
        ),
        (
            FunctionPredictionClient(
                FunctionPredictionSettings(
                    enabled=True,
                    backend="deepfri",
                    license_accepted=True,
                ),
                deepfri_runner=ExplodingRunner(),  # type: ignore[arg-type]
            ),
            lambda client: client.predict_function("MKTAYIAK"),
        ),
        (
            DesignModeClient(
                DesignModeSettings(enabled=True, biosecurity_ack=True),
            ),
            lambda client: client.design_backbone({"length": 20}),
        ),
        (
            AlphaFold3Client(
                AlphaFold3Settings(
                    enabled=True,
                    weights_terms_accepted=True,
                    non_commercial_ack=True,
                )
            ),
            lambda client: client.predict_complex(
                [{"id": "A", "type": "protein", "sequence": "MKT"}]
            ),
        ),
    ]

    for client, execute in clients_and_calls:
        with pytest.raises(ModelServiceRequestError) as caught:
            execute(client)
        assert caught.value.blocker == ModelBlocker.MANAGED_ENDPOINT_MISSING.value


def test_model_execution_never_calls_process_or_cuda_hooks(monkeypatch) -> None:
    def explode(*_args, **_kwargs):
        raise AssertionError("local process and CUDA hooks must not execute")

    monkeypatch.setattr(subprocess, "run", explode)
    monkeypatch.setattr("bioagent.integrations.process_runner.run_model_process", explode)
    monkeypatch.setattr("bioagent.integrations.local_models.gpu_available", explode)

    calls = [
        lambda: StructurePredictionClient(
            StructurePredictionSettings(enabled=True, backend="esmfold_local")
        ).predict_structure("MKTAYIAK"),
        lambda: LocalComplexClient(
            LocalComplexSettings(enabled=True, backend="boltz2")
        ).predict_complex([{"id": "A", "sequence": "MKTAYIAK"}]),
        lambda: FunctionPredictionClient(
            FunctionPredictionSettings(
                enabled=True,
                backend="deepfri",
                license_accepted=True,
            )
        ).predict_function("MKTAYIAK"),
        lambda: DesignModeClient(
            DesignModeSettings(enabled=True, biosecurity_ack=True)
        ).design_backbone({"length": 20}),
        lambda: DesignModeClient(
            DesignModeSettings(enabled=True, biosecurity_ack=True)
        ).design_sequence("ATOM      1"),
        lambda: DesignModeClient(
            DesignModeSettings(enabled=True, biosecurity_ack=True)
        ).dock_ligand("ATOM      1", "CCO"),
        lambda: AlphaFold3Client(
            AlphaFold3Settings(
                enabled=True,
                weights_terms_accepted=True,
                non_commercial_ack=True,
            )
        ).predict_complex([{"id": "A", "type": "protein", "sequence": "MKT"}]),
        lambda: ProteinFeatureClient(
            ProteinFeatureSettings(enabled=True, license_accepted=True)
        ).predict_localization("MKTAYIAK"),
        lambda: ProteinFeatureClient(
            ProteinFeatureSettings(enabled=True, license_accepted=True)
        ).predict_topology("MKTAYIAK"),
        lambda: ProteinFeatureClient(
            ProteinFeatureSettings(enabled=True, license_accepted=True)
        ).predict_signal_peptide("MKTAYIAK"),
    ]

    for execute in calls:
        with pytest.raises(ModelServiceRequestError) as caught:
            execute()
        assert caught.value.blocker == ModelBlocker.MANAGED_ENDPOINT_MISSING.value


def test_available_accepts_typed_modal_readiness_without_crashing() -> None:
    gateway = ModalGatewayClient(
        ModalGatewaySettings(
            enabled=True,
            base_url="https://gateway.example.test",
            proxy_token_id="id",
            proxy_token_secret="secret",
        )
    )
    clients = [
        StructurePredictionClient(
            StructurePredictionSettings(enabled=True, backend="esmfold_local"),
            gateway=gateway,
        ),
        LocalComplexClient(
            LocalComplexSettings(enabled=True, backend="boltz2"),
            gateway=gateway,
        ),
        FunctionPredictionClient(
            FunctionPredictionSettings(
                enabled=True,
                backend="deepfri",
                license_accepted=True,
            ),
            gateway=gateway,
        ),
        DesignModeClient(
            DesignModeSettings(enabled=True, biosecurity_ack=True),
            gateway=gateway,
        ),
        AlphaFold3Client(
            AlphaFold3Settings(
                enabled=True,
                weights_terms_accepted=True,
                non_commercial_ack=True,
            ),
            gateway=gateway,
        ),
    ]

    assert [client.available() for client in clients] == [False] * len(clients)


@pytest.mark.parametrize(
    ("client", "expected_blocker"),
    [
        (
            StructurePredictionClient(
                StructurePredictionSettings(enabled=True, backend="unknown")
            ),
            ModelBlocker.UNSUPPORTED_MODEL_VERSION.value,
        ),
        (
            LocalComplexClient(
                LocalComplexSettings(enabled=True, backend="unknown")
            ),
            ModelBlocker.UNSUPPORTED_MODEL_VERSION.value,
        ),
        (
            FunctionPredictionClient(
                FunctionPredictionSettings(
                    enabled=True,
                    backend="deepfri",
                    license_accepted=False,
                )
            ),
            ModelBlocker.LICENSE_NOT_ACCEPTED.value,
        ),
        (
            DesignModeClient(
                DesignModeSettings(enabled=True, biosecurity_ack=False)
            ),
            ModelBlocker.UNSAFE_DESIGN_MODE_DISABLED.value,
        ),
    ],
)
def test_readiness_emits_stable_blocker_vocabulary(
    client,
    expected_blocker: str,
) -> None:
    assert _blocker(client.readiness()) == expected_blocker


@pytest.mark.parametrize(
    ("client", "execute", "expected_blocker"),
    [
        (
            StructurePredictionClient(
                StructurePredictionSettings(enabled=False, backend="esmfold_local")
            ),
            lambda client: client.predict_structure("MKTAYIAK"),
            ModelBlocker.DISABLED.value,
        ),
        (
            LocalComplexClient(LocalComplexSettings(enabled=False, backend="boltz2")),
            lambda client: client.predict_complex(
                [{"id": "A", "sequence": "MKTAYIAK"}]
            ),
            ModelBlocker.DISABLED.value,
        ),
        (
            FunctionPredictionClient(
                FunctionPredictionSettings(
                    enabled=True,
                    backend="deepfri",
                    license_accepted=False,
                )
            ),
            lambda client: client.predict_function("MKTAYIAK"),
            ModelBlocker.LICENSE_NOT_ACCEPTED.value,
        ),
        (
            AlphaFold3Client(
                AlphaFold3Settings(
                    enabled=True,
                    weights_terms_accepted=False,
                    non_commercial_ack=False,
                )
            ),
            lambda client: client.predict_complex(
                [{"id": "A", "type": "protein", "sequence": "MKT"}]
            ),
            ModelBlocker.LICENSE_NOT_ACCEPTED.value,
        ),
        (
            ProteinFeatureClient(
                ProteinFeatureSettings(enabled=True, license_accepted=False)
            ),
            lambda client: client.predict_localization("MKTAYIAK"),
            ModelBlocker.LICENSE_NOT_ACCEPTED.value,
        ),
    ],
)
def test_execution_entrypoints_enforce_config_gates_before_gateway(
    client,
    execute,
    expected_blocker: str,
) -> None:
    with pytest.raises(ModelServiceRequestError) as caught:
        execute(client)
    assert caught.value.blocker == expected_blocker


@pytest.mark.parametrize(
    "module",
    [
        "bioagent.integrations.alphafold3",
        "bioagent.integrations.design_mode",
        "bioagent.integrations.function_prediction",
        "bioagent.integrations.local_complex",
        "bioagent.integrations.protein_features",
        "bioagent.integrations.structure_prediction",
    ],
)
def test_model_facing_clients_do_not_contain_local_execution_hooks(module: str) -> None:
    imported = __import__(module, fromlist=["*"])
    source = Path(inspect.getsourcefile(imported) or "").read_text(encoding="utf-8")

    for forbidden in (
        "run_model_process",
        "gpu_available",
        "paths_present",
        "subprocess",
        "LocalRunner",
        "torch.cuda",
        "weights_dir",
        "repo_path",
        "run_bin",
    ):
        assert forbidden not in source
