from __future__ import annotations

import hashlib
import json
import urllib.error
from io import BytesIO
from unittest.mock import Mock

import pytest

from bioagent.config import (
    AlphaMissenseSettings,
    AlphaFold3Settings,
    FunctionPredictionSettings,
    DesignModeSettings,
    LocalComplexSettings,
    ModalGatewaySettings,
    ProteinFeatureSettings,
    StructurePredictionSettings,
)
from bioagent.integrations.alphafold3 import AlphaFold3Client
from bioagent.integrations.alphamissense import AlphaMissenseClient
from bioagent.integrations.function_prediction import FunctionPredictionClient
from bioagent.integrations.design_mode import DesignModeClient
from bioagent.integrations.local_complex import LocalComplexClient
from bioagent.integrations.modal_gateway import ModalGatewayClient
from bioagent.integrations.model_service import ModelServiceRequestError
from bioagent.integrations.protein_features import ProteinFeatureClient
from bioagent.integrations.structure_prediction import StructurePredictionClient


class FakeGateway:
    def __init__(self, outputs: dict[str, dict]) -> None:
        self.outputs = outputs
        self.calls: list[tuple[str, dict]] = []

    def execute(self, operation: str, payload: dict) -> dict:
        self.calls.append((operation, payload))
        return dict(self.outputs[operation])


def _job_responder(responses, *, calls: list[dict] | None = None):
    identity: dict[str, object] = {}

    def request_json(**kwargs):
        if calls is not None:
            calls.append(kwargs)
        if kwargs["method"] == "POST":
            envelope = kwargs["payload"]
            encoded = json.dumps(
                envelope["payload"],
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
            identity.update(
                {
                    "job_id": "job-1",
                    "request_id": envelope["request_id"],
                    "operation": envelope["operation"],
                    "input_sha256": hashlib.sha256(encoded).hexdigest(),
                }
            )
        response = next(responses)
        return {**identity, **response} if isinstance(response, dict) else response

    return request_json


def test_modal_gateway_submits_polls_and_uses_proxy_auth() -> None:
    output = {"predictions": [{"ec": "1.1.1.1", "score": 0.9}]}
    output_bytes = json.dumps(
        output,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    responses = iter(
        [
            {"job_id": "job-1", "state": "queued"},
            {"job_id": "job-1", "state": "succeeded"},
            {
                "job_id": "job-1",
                "operation": "clean",
                "model_version": "1",
                "contract_version": "v1",
                "output": output,
                "artifacts": [
                    {
                        "name": "result.json",
                        "size_bytes": len(output_bytes),
                        "sha256": hashlib.sha256(output_bytes).hexdigest(),
                    }
                ],
            },
        ]
    )
    calls: list[dict] = []

    client = ModalGatewayClient(
        ModalGatewaySettings(
            enabled=True,
            base_url="https://gateway.example.test",
            proxy_token_id="wk-id",
            proxy_token_secret="ws-secret",
            timeout_seconds=10,
        ),
        request_json=_job_responder(responses, calls=calls),
        sleep=lambda _seconds: None,
    )

    result = client.execute("clean", {"sequence": "MKT"})

    assert result["predictions"][0]["ec"] == "1.1.1.1"
    assert [call["method"] for call in calls] == ["POST", "GET", "GET"]
    assert calls[0]["url"] == "https://gateway.example.test/v1/jobs"
    assert calls[1]["url"].endswith("/v1/jobs/job-1/status")
    assert calls[2]["url"].endswith("/v1/jobs/job-1/result")
    assert calls[0]["headers"]["Modal-Key"] == "wk-id"
    assert calls[0]["headers"]["Modal-Secret"] == "ws-secret"


def test_modal_operation_probe_requires_live_worker_metadata() -> None:
    responses = iter(
        [
            {"status": "ready", "contract_version": "v1"},
            {
                "contract_version": "v1",
                "operations": {"clean": "1"},
                "operation_readiness": {"clean": False},
            },
        ]
    )
    client = ModalGatewayClient(
        ModalGatewaySettings(
            enabled=True,
            base_url="https://gateway.example.test",
            proxy_token_id="id",
            proxy_token_secret="secret",
        ),
        request_json=_job_responder(responses),
    )

    readiness = client.probe_operation("clean")

    assert readiness.to_dict()["ready"] is False
    assert readiness.blocker == "managed_endpoint_missing"
    assert readiness.reachable is True
    assert readiness.authenticated is True
    assert readiness.contract_verified is True
    assert readiness.workload_verified is False


def test_modal_probe_treats_blocked_gateway_as_reachable_but_worker_as_missing() -> None:
    responses = iter(
        [
            {"status": "blocked", "contract_version": "v1"},
            {
                "contract_version": "v1",
                "operations": {"clean": "1"},
                "operation_readiness": {"clean": False},
            },
        ]
    )
    client = ModalGatewayClient(
        ModalGatewaySettings(
            enabled=True,
            base_url="https://gateway.example.test",
            proxy_token_id="id",
            proxy_token_secret="secret",
        ),
        request_json=_job_responder(responses),
    )

    readiness = client.probe_operation("clean")

    assert readiness.blocker == "managed_endpoint_missing"
    assert readiness.provider == "modal"
    assert readiness.backend == "clean"


def test_modal_metadata_auth_failure_stays_credential_rejected() -> None:
    calls = [0]

    def request_json(**kwargs):
        calls[0] += 1
        if calls[0] == 1:
            return {"status": "blocked", "contract_version": "v1"}
        raise urllib.error.HTTPError(kwargs["url"], 401, "unauthorized", {}, None)

    client = ModalGatewayClient(
        ModalGatewaySettings(
            enabled=True,
            base_url="https://gateway.example.test",
            proxy_token_id="id",
            proxy_token_secret="secret",
        ),
        request_json=request_json,
    )

    readiness = client.probe_operation("clean")

    assert readiness.blocker == "credential_rejected"


@pytest.mark.parametrize(
    ("state", "error_code", "expected_blocker"),
    [
        ("expired", "", "output_missing"),
        ("failed", "worker_timeout", "provider_unavailable"),
        ("failed", "output_size_exceeded", "output_invalid"),
    ],
)
def test_modal_client_maps_terminal_job_states(
    state: str,
    error_code: str,
    expected_blocker: str,
) -> None:
    responses = iter(
        [
            {"job_id": "job-1", "state": "queued"},
            {"job_id": "job-1", "state": state, "error_code": error_code},
        ]
    )
    client = ModalGatewayClient(
        ModalGatewaySettings(
            enabled=True,
            base_url="https://gateway.example.test",
            proxy_token_id="id",
            proxy_token_secret="secret",
        ),
        request_json=_job_responder(responses),
    )

    with pytest.raises(ModelServiceRequestError) as caught:
        client.execute("clean", {"sequence": "MKT"})

    assert caught.value.blocker == expected_blocker


@pytest.mark.parametrize(
    "result_override",
    [
        {"job_id": "other-job"},
        {"request_id": "other-request"},
        {"input_sha256": "f" * 64},
        {"operation": "deepfri"},
        {"contract_version": "v2"},
        {"model_version": ""},
        {
            "artifacts": [
                {
                    "name": "result.json",
                    "size_bytes": 2,
                    "sha256": "0" * 64,
                }
            ]
        },
    ],
)
def test_modal_client_rejects_result_identity_mismatch(result_override: dict) -> None:
    output: dict[str, object] = {"predictions": []}
    encoded = json.dumps(output, sort_keys=True, separators=(",", ":")).encode()
    result: dict[str, object] = {
        "job_id": "job-1",
        "operation": "clean",
        "contract_version": "v1",
        "model_version": "1",
        "output": output,
        "artifacts": [
            {
                "name": "result.json",
                "size_bytes": len(encoded),
                "sha256": hashlib.sha256(encoded).hexdigest(),
            }
        ],
    }
    result.update(result_override)
    responses = iter(
        [
            {"job_id": "job-1", "state": "queued"},
            {"job_id": "job-1", "state": "succeeded"},
            result,
        ]
    )
    client = ModalGatewayClient(
        ModalGatewaySettings(
            enabled=True,
            base_url="https://gateway.example.test",
            proxy_token_id="id",
            proxy_token_secret="secret",
        ),
        request_json=_job_responder(responses),
    )

    with pytest.raises(ModelServiceRequestError) as caught:
        client.execute("clean", {"sequence": "MKT"})

    assert caught.value.blocker == "response_schema_changed"


def test_modal_client_rejects_status_identity_substitution() -> None:
    responses = iter(
        [
            {"job_id": "job-1", "state": "queued"},
            {"job_id": "other-job", "state": "running"},
        ]
    )
    client = ModalGatewayClient(
        ModalGatewaySettings(
            enabled=True,
            base_url="https://gateway.example.test",
            proxy_token_id="id",
            proxy_token_secret="secret",
        ),
        request_json=_job_responder(responses),
    )

    with pytest.raises(ModelServiceRequestError) as caught:
        client.execute("clean", {"sequence": "MKT"})

    assert caught.value.blocker == "response_schema_changed"


def test_modal_client_preserves_typed_http_blocker() -> None:
    body = json.dumps(
        {
            "detail": {
                "message": "Hosted worker 'clean' is not deployed and ready.",
                "blocker": "managed_endpoint_missing",
            }
        }
    ).encode()

    def request_json(**kwargs):
        raise urllib.error.HTTPError(kwargs["url"], 409, "conflict", {}, BytesIO(body))

    client = ModalGatewayClient(
        ModalGatewaySettings(
            enabled=True,
            base_url="https://gateway.example.test",
            proxy_token_id="id",
            proxy_token_secret="secret",
        ),
        request_json=request_json,
    )

    with pytest.raises(ModelServiceRequestError) as caught:
        client.execute("clean", {"sequence": "MKT"})

    assert caught.value.blocker == "managed_endpoint_missing"


@pytest.mark.parametrize(
    ("error_call", "responses"),
    [
        (2, iter([{"job_id": "job-1", "state": "queued"}])),
        (
            3,
            iter(
                [
                    {"job_id": "job-1", "state": "queued"},
                    {"job_id": "job-1", "state": "succeeded"},
                ]
            ),
        ),
    ],
)
def test_modal_client_preserves_typed_status_and_result_http_blockers(
    error_call: int,
    responses,
) -> None:
    body = json.dumps(
        {
            "detail": {
                "message": "Hosted result expired.",
                "blocker": "output_missing",
            }
        }
    ).encode()
    base = _job_responder(responses)
    count = [0]

    def request_json(**kwargs):
        count[0] += 1
        if count[0] == error_call:
            raise urllib.error.HTTPError(
                kwargs["url"],
                409,
                "conflict",
                {},
                BytesIO(body),
            )
        return base(**kwargs)

    client = ModalGatewayClient(
        ModalGatewaySettings(
            enabled=True,
            base_url="https://gateway.example.test",
            proxy_token_id="id",
            proxy_token_secret="secret",
        ),
        request_json=request_json,
    )

    with pytest.raises(ModelServiceRequestError) as caught:
        client.execute("clean", {"sequence": "MKT"})

    assert caught.value.blocker == "output_missing"


def test_predict_complex_local_name_routes_to_modal_without_local_runner() -> None:
    gateway = FakeGateway(
        {
            "boltz2": {
                "structure_text": "data_complex\n_atom_site.id 1\n",
                "structure_format": "mmcif",
                "mean_confidence": 0.8,
                "affinity_pred_value": -7.1,
                "model": "Boltz-2",
                "model_version": "2.2.1",
            }
        }
    )
    local_runner = Mock()
    local_runner.predict.side_effect = AssertionError("local runner must not execute")
    client = LocalComplexClient(
        LocalComplexSettings(enabled=True, backend="boltz2"),
        boltz_runner=local_runner,
        gateway=gateway,  # type: ignore[arg-type]
    )

    result = client.predict_complex([{"id": "A", "sequence": "MKT"}])

    assert result.model == "Boltz-2"
    assert result.model_version == "2.2.1"
    assert gateway.calls[0][0] == "boltz2"
    local_runner.predict.assert_not_called()


def test_function_prediction_routes_clean_to_modal() -> None:
    gateway = FakeGateway(
        {
            "clean": {
                "predictions": [
                    {"ec_number": "1.1.1.1", "score": 0.88},
                    {"ec_number": "2.2.2.2", "score": 0.7},
                ],
                "model_version": "fixture",
            }
        }
    )
    client = FunctionPredictionClient(
        FunctionPredictionSettings(
            enabled=True,
            backend="clean",
            license_accepted=True,
        ),
        gateway=gateway,  # type: ignore[arg-type]
    )

    result = client.predict_function("MKTAYIAK", "seq1")

    assert result.ec_numbers == ["1.1.1.1", "2.2.2.2"]
    assert gateway.calls == [("clean", {"sequence": "MKTAYIAK", "sequence_id": "seq1"})]


def test_alphafold3_routes_to_modal_without_binary_or_local_weights() -> None:
    gateway = FakeGateway(
        {
            "alphafold3": {
                "structure_text": "data_af3\n_atom_site.id 1\n",
                "structure_format": "mmcif",
                "mean_confidence": 0.91,
                "model": "AlphaFold 3",
                "model_version": "input-v4",
            }
        }
    )
    client = AlphaFold3Client(
        AlphaFold3Settings(
            enabled=True,
            weights_terms_accepted=True,
            non_commercial_ack=True,
        ),
        gateway=gateway,  # type: ignore[arg-type]
    )

    result = client.predict_complex([{"id": "A", "type": "protein", "sequence": "MKT"}])

    assert result.model == "AlphaFold 3"
    assert result.mean_confidence == pytest.approx(0.91)
    assert gateway.calls[0][0] == "alphafold3"


def test_alphamissense_lookup_routes_to_modal_index() -> None:
    gateway = FakeGateway(
        {
            "alphamissense": {
                "uniprot_accession": "P12345",
                "protein_variant": "A12V",
                "am_pathogenicity": 0.81,
                "am_class": "likely_pathogenic",
                "dataset_version": "2026-07",
                "source_url": "https://storage.googleapis.com/dm_alphamissense/",
            }
        }
    )
    client = AlphaMissenseClient(
        AlphaMissenseSettings(enabled=True),
        gateway=gateway,  # type: ignore[arg-type]
    )

    result = client.lookup("P12345", "A12V")

    assert result.am_pathogenicity == pytest.approx(0.81)
    assert result.am_class == "likely_pathogenic"
    assert gateway.calls == [
        ("alphamissense", {"accession": "P12345", "protein_variant": "A12V"})
    ]


def test_deeploc_routes_to_modal_when_biolib_app_is_unpublished() -> None:
    gateway = FakeGateway(
        {
            "deeploc": {
                "top_localization": "Mitochondrion",
                "likelihoods": {"Mitochondrion": 0.92, "Cytoplasm": 0.08},
                "signals": ["Mitochondrial transit peptide"],
                "probability": 0.92,
                "model": "DeepLoc-2.1",
                "model_version": "2.1",
            }
        }
    )
    client = ProteinFeatureClient(
        ProteinFeatureSettings(enabled=True, license_accepted=True),
        gateway=gateway,  # type: ignore[arg-type]
    )

    result = client.predict_localization("MKTAYIAK", "seq1")

    assert result.top_localization == "Mitochondrion"
    assert result.probability == pytest.approx(0.92)
    assert gateway.calls == [
        ("deeploc", {"sequence": "MKTAYIAK", "sequence_id": "seq1"})
    ]


@pytest.mark.parametrize(
    ("backend", "operation"),
    [("esmfold_local", "esmfold"), ("colabfold", "colabfold")],
)
def test_legacy_structure_backend_names_route_to_modal(
    backend: str,
    operation: str,
) -> None:
    gateway = FakeGateway(
        {
            operation: {
                "structure_text": "data_structure\n_atom_site.id 1\n",
                "structure_format": "mmcif",
                "mean_plddt": 0.8,
                "model": operation,
                "model_version": "fixture",
            }
        }
    )
    client = StructurePredictionClient(
        StructurePredictionSettings(enabled=True, backend=backend),
        gateway=gateway,  # type: ignore[arg-type]
    )

    result = client.predict_structure("MKTAYIAK", "seq1")

    assert result.model_version == "fixture"
    assert gateway.calls == [
        (operation, {"sequence": "MKTAYIAK", "query_id": "seq1"})
    ]


def test_design_routes_require_safety_ack_and_use_modal() -> None:
    gateway = FakeGateway(
        {
            "rfdiffusion": {
                "candidates": [
                    {"candidate_id": "c1", "backbone_pdb": "HEADER\nATOM      1"}
                ]
            }
        }
    )
    blocked = DesignModeClient(
        DesignModeSettings(enabled=True, biosecurity_ack=False),
        gateway=gateway,  # type: ignore[arg-type]
    )
    with pytest.raises(Exception) as raised:
        blocked.design_backbone({"length": 50})
    assert getattr(raised.value, "blocker", "") == "unsafe_design_mode_disabled"
    assert gateway.calls == []

    client = DesignModeClient(
        DesignModeSettings(enabled=True, biosecurity_ack=True, max_candidates=2),
        gateway=gateway,  # type: ignore[arg-type]
    )
    candidates = client.design_backbone({"length": 50}, "design-1")

    assert candidates[0].candidate_id == "c1"
    assert gateway.calls == [
        (
            "rfdiffusion",
            {"target_spec": {"length": 50}, "query_id": "design-1", "max_candidates": 2},
        )
    ]
