from __future__ import annotations

import json
from pathlib import Path
import urllib.error
from unittest.mock import patch

import pytest

from bioagent.config import BioNeMoSettings, NimEndpointSettings, Settings
from bioagent.integrations.bionemo_nim import (
    BioNeMoClient,
    parse_complex_response,
    parse_structure_response,
)
from bioagent.integrations.model_service import (
    ModelBlocker,
    ModelServiceAuthError,
    ModelServiceRequestError,
)
from bioagent.research.execution import build_capability_status


FIXTURES = Path(__file__).parent / "fixtures" / "hosted_models"


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _client() -> BioNeMoClient:
    return BioNeMoClient(
        BioNeMoSettings(enabled=True, api_key="secret-token", timeout_seconds=12)
    )


def test_each_nim_has_an_independent_endpoint_contract() -> None:
    settings = BioNeMoSettings(
        enabled=True,
        api_key="secret-token",
        boltz2=NimEndpointSettings(
            enabled=True,
            base_url="https://boltz.example.test",
            operation_path="/predict",
            deployment_kind="hosted",
            model_version="boltz-fixture",
        ),
        openfold3=NimEndpointSettings(
            enabled=True,
            base_url="https://of3.example.test",
            operation_path="/fold",
            deployment_kind="managed",
            model_version="of3-fixture",
        ),
    )
    client = BioNeMoClient(settings)

    with patch(
        "bioagent.integrations.bionemo_nim.http_post_json",
        side_effect=[_fixture("nim_boltz2.json"), _fixture("nim_openfold3.json")],
    ) as post:
        complex_result = client.predict_complex(
            [{"id": "A", "sequence": "MKT", "molecule_type": "protein"}]
        )
        structure_result = client.fold("MKT")

    assert post.call_args_list[0].args[0] == "https://boltz.example.test/predict"
    assert post.call_args_list[1].args[0] == "https://of3.example.test/fold"
    assert complex_result.model_version == "boltz-fixture"
    assert structure_result.model_version == "of3-fixture"


def test_managed_nim_without_endpoint_has_precise_blocker() -> None:
    settings = BioNeMoSettings(
        enabled=True,
        api_key="secret-token",
        rfdiffusion=NimEndpointSettings(
            enabled=True,
            deployment_kind="managed",
            base_url="",
            operation_path="/v1/rfdiffusion",
            model_version="1",
        ),
    )

    readiness = BioNeMoClient(settings).operation_readiness("rfdiffusion")

    assert readiness.to_dict()["ready"] is False
    assert readiness.blocker == ModelBlocker.MANAGED_ENDPOINT_MISSING.value
    assert readiness.backend == "rfdiffusion"


def test_configured_nim_is_not_ready_until_exact_endpoint_probe_succeeds() -> None:
    client = _client()
    client.settings.boltz2.health_path = "/ready"

    configured = client.operation_readiness("boltz2")
    live = client.operation_readiness(
        "boltz2",
        live=True,
        request_json=lambda **_kwargs: {"status": "ready"},
    )

    assert configured.configured is True
    assert configured.to_dict()["ready"] is False
    assert configured.blocker == ModelBlocker.LIVE_PROBE_UNSUPPORTED.value
    assert live.to_dict()["ready"] is True
    assert live.authenticated is True
    assert live.contract_verified is True


def test_hosted_nim_without_documented_health_route_is_not_falsely_unavailable() -> None:
    settings = BioNeMoSettings(
        enabled=True,
        api_key="secret-token",
        boltz2=NimEndpointSettings(
            enabled=True,
            base_url="https://health.api.nvidia.com",
            operation_path="/v1/biology/mit/boltz2/predict",
            deployment_kind="hosted",
            health_path="",
        ),
    )
    requester = patch("bioagent.integrations.bionemo_nim._health_request")

    with requester as health_request:
        readiness = BioNeMoClient(settings).operation_readiness("boltz2", live=True)

    health_request.assert_not_called()
    assert readiness.configured is True
    assert readiness.to_dict()["ready"] is False
    assert readiness.blocker == ModelBlocker.LIVE_PROBE_UNSUPPORTED.value
    assert "workload" in readiness.detail.lower()


def test_boltz2_uses_documented_payload_and_parses_ligand_affinity() -> None:
    components = [
        {"id": "A", "sequence": "MKT", "molecule_type": "protein"},
        {"id": "L", "smiles": "CCO"},
    ]
    with patch(
        "bioagent.integrations.bionemo_nim.http_post_json",
        return_value=_fixture("nim_boltz2.json"),
    ) as post:
        result = _client().predict_complex(
            components, predict_affinity=True, query_id="complex-1"
        )

    post.assert_called_once_with(
        "https://health.api.nvidia.com/v1/biology/mit/boltz2/predict",
        {
            "polymers": [
                {"id": "A", "sequence": "MKT", "molecule_type": "protein"}
            ],
            "ligands": [{"id": "L", "smiles": "CCO", "predict_affinity": True}],
            "output_format": "mmcif",
        },
        timeout=12,
        headers={
            "Authorization": "Bearer secret-token",
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
    )
    assert result.query_id == "complex-1"
    assert result.mean_confidence == pytest.approx(0.80)
    assert result.affinity_pred_value == pytest.approx(-8.2)
    assert result.affinity_probability_binary == pytest.approx(0.73)
    assert result.model_version == "2.2.1"


def test_openfold3_uses_documented_envelope_and_response_schema() -> None:
    with patch(
        "bioagent.integrations.bionemo_nim.http_post_json",
        return_value=_fixture("nim_openfold3.json"),
    ) as post:
        result = _client().fold("MKT", query_id="protein-1")

    post.assert_called_once_with(
        "https://health.api.nvidia.com/v1/biology/openfold/openfold3/predict",
        {
            "request_id": "protein-1",
            "inputs": [
                {
                    "input_id": "protein-1",
                    "molecules": [
                        {
                            "type": "protein",
                            "id": "A",
                            "sequence": "MKT",
                            "msa": {
                                "main": {
                                    "a3m": {
                                        "alignment": ">query\nMKT",
                                        "format": "a3m",
                                    }
                                }
                            },
                        }
                    ],
                    "output_format": "cif",
                }
            ],
        },
        timeout=12,
        headers={
            "Authorization": "Bearer secret-token",
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
    )
    assert result.query_id == "protein-1"
    assert result.structure_format == "cif"
    assert result.mean_plddt == pytest.approx(0.79)
    assert result.model_version == "1.5.0"


def test_operation_parsers_reject_cross_model_and_malformed_envelopes() -> None:
    with pytest.raises(ModelServiceRequestError) as complex_error:
        parse_complex_response(_fixture("nim_openfold3.json"))
    assert complex_error.value.blocker == ModelBlocker.RESPONSE_SCHEMA_CHANGED.value

    with pytest.raises(ModelServiceRequestError) as structure_error:
        parse_structure_response(_fixture("nim_boltz2.json"))
    assert structure_error.value.blocker == ModelBlocker.RESPONSE_SCHEMA_CHANGED.value


def test_invalid_coordinate_output_is_rejected() -> None:
    payload = _fixture("nim_boltz2.json")
    payload["structures"][0]["structure"] = "not coordinates"
    with pytest.raises(ModelServiceRequestError) as error:
        parse_complex_response(payload)
    assert error.value.blocker == ModelBlocker.OUTPUT_INVALID.value


@pytest.mark.parametrize("status", [401, 403])
def test_authentication_errors_use_stable_blocker(status: int) -> None:
    error = urllib.error.HTTPError("https://example.test", status, "error", {}, None)
    with patch(
        "bioagent.integrations.bionemo_nim.http_post_json", side_effect=error
    ):
        with pytest.raises(ModelServiceAuthError) as raised:
            _client().fold("MKT")
    assert raised.value.blocker == ModelBlocker.CREDENTIAL_REJECTED.value
    assert "secret-token" not in str(raised.value)


def test_rate_limit_uses_stable_blocker() -> None:
    error = urllib.error.HTTPError("https://example.test", 429, "error", {}, None)
    with patch(
        "bioagent.integrations.bionemo_nim.http_post_json", side_effect=error
    ):
        with pytest.raises(ModelServiceRequestError) as raised:
            _client().fold("MKT")
    assert raised.value.blocker == ModelBlocker.PROVIDER_RATE_LIMITED.value


def test_evo2_generate_response_is_not_invented_as_a_genomic_score() -> None:
    with patch("bioagent.integrations.bionemo_nim.http_post_json") as post:
        with pytest.raises(ModelServiceRequestError) as raised:
            _client().score_genomic("ACGT", query_id="variant-1")
    post.assert_not_called()
    assert raised.value.blocker == ModelBlocker.UNSUPPORTED_MODEL_VERSION.value
    assert "scoring contract" in str(raised.value)


def test_evo2_capability_is_blocked_even_when_other_nims_are_configured() -> None:
    settings = Settings()
    settings.bionemo = BioNeMoSettings(enabled=True, api_key="secret-token")

    status = build_capability_status(settings)

    assert status["complex_affinity_boltz2_nim"]["ready"] is False
    assert status["complex_affinity_boltz2_nim"]["configured"] is True
    assert status["structure_prediction_openfold3_nim"]["ready"] is False
    assert status["structure_prediction_openfold3_nim"]["configured"] is True
    assert status["genomic_scoring_evo2_nim"]["ready"] is False
    assert (
        status["genomic_scoring_evo2_nim"]["blocker"]
        == ModelBlocker.UNSUPPORTED_MODEL_VERSION.value
    )
