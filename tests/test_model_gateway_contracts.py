from __future__ import annotations

import hashlib
import json

import pytest

from services.model_gateway.contracts import (
    GatewayContractError,
    GatewayService,
    artifact_manifest,
)
from services.model_gateway.security import safe_log_event


def test_gateway_health_and_metadata_are_provider_neutral() -> None:
    service = GatewayService(
        operations={"alphamissense": "2026-07", "clean": "1.0"},
        dispatch=lambda _operation, payload: {"echo_hash": payload["input_hash"]},
    )

    assert service.health() == {"status": "ready", "contract_version": "v1"}
    metadata = service.metadata()
    assert metadata["inference_location"] == "hosted"
    assert metadata["operations"] == {
        "alphamissense": "2026-07",
        "clean": "1.0",
    }


def test_unconfigured_deployment_does_not_claim_worker_readiness() -> None:
    service = GatewayService(
        operations={"alphamissense": "2026-07", "clean": "1.0"},
        dispatch=lambda _operation, _payload: {},
        ready_operations=set(),
    )

    assert service.health()["status"] == "blocked"
    assert service.metadata()["operation_readiness"] == {
        "alphamissense": False,
        "clean": False,
    }


def test_submit_status_and_result_include_hashes_without_raw_input() -> None:
    biological_sequence = "MKTAYIAKQRQISFVKSHFSRQ"
    service = GatewayService(
        operations={"clean": "1.0"},
        dispatch=lambda _operation, _payload: {
            "predictions": [{"ec": "1.1.1.1", "score": 0.9}]
        },
    )

    submitted = service.submit(
        {
            "operation": "clean",
            "request_id": "req-1",
            "payload": {"sequence": biological_sequence},
        }
    )
    status = service.status(submitted["job_id"])
    result = service.result(submitted["job_id"])

    assert status["state"] == "succeeded"
    assert result["operation"] == "clean"
    assert result["model_version"] == "1.0"
    assert len(result["input_sha256"]) == 64
    assert result["artifacts"][0]["sha256"]
    assert biological_sequence not in json.dumps(submitted)
    assert biological_sequence not in json.dumps(status)
    assert biological_sequence not in json.dumps(result)


def test_submission_is_bounded_and_operation_allowlisted() -> None:
    service = GatewayService(
        operations={"clean": "1.0"},
        dispatch=lambda _operation, _payload: {},
        max_request_bytes=64,
    )

    with pytest.raises(GatewayContractError, match="not registered"):
        service.submit({"operation": "arbitrary", "payload": {}})
    with pytest.raises(GatewayContractError, match="size ceiling"):
        service.submit({"operation": "clean", "payload": {"sequence": "A" * 100}})


def test_artifact_manifest_uses_content_sha256() -> None:
    manifest = artifact_manifest("result.json", b'{"ok":true}', "application/json")

    assert manifest == {
        "name": "result.json",
        "media_type": "application/json",
        "size_bytes": 11,
        "sha256": hashlib.sha256(b'{"ok":true}').hexdigest(),
    }


def test_safe_log_event_excludes_payload_and_secrets() -> None:
    event = safe_log_event(
        event="submit",
        request_id="req-1",
        operation="clean",
        input_sha256="a" * 64,
        payload={"sequence": "MKTSECRET", "token": "credential-secret"},
    )

    rendered = json.dumps(event)
    assert event == {
        "event": "submit",
        "request_id": "req-1",
        "operation": "clean",
        "input_sha256": "a" * 64,
    }
    assert "MKTSECRET" not in rendered
    assert "credential-secret" not in rendered
