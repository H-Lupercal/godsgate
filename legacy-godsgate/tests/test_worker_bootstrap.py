from __future__ import annotations

from pathlib import Path

import pytest

from services.model_gateway.bootstrap import (
    BootstrapBlockedError,
    build_bootstrap_requests,
)


ROOT = Path(__file__).resolve().parents[1]


def test_bootstrap_builds_cloud_instructions_without_local_asset_content() -> None:
    requests = build_bootstrap_requests(
        locks_dir=ROOT / "services/model_gateway/locks",
        environment="prod",
        accepted_gates={
            "alphamissense-dataset-license",
            "annotation-model-licenses",
            "structure-model-licenses",
            "design-biosecurity-ack",
            "alphafold3-weights-terms",
        },
    )

    assert requests
    for request in requests:
        assert request.environment == "prod"
        assert request.source_urls
        assert all(len(commit) == 40 for commit in request.source_commits)
        assert len(request.asset_urls) == len(request.asset_sha256)
        assert not hasattr(request, "asset_content")
        assert all(url.startswith("https://") for url in request.asset_urls)


def test_bootstrap_stops_before_unaccepted_gated_assets() -> None:
    with pytest.raises(BootstrapBlockedError, match="license gate"):
        build_bootstrap_requests(
            locks_dir=ROOT / "services/model_gateway/locks",
            environment="prod",
            accepted_gates=set(),
        )


def test_bootstrap_can_select_one_family_without_accepting_unrelated_terms() -> None:
    requests = build_bootstrap_requests(
        locks_dir=ROOT / "services/model_gateway/locks",
        environment="dev",
        families={"lookup"},
        accepted_gates={"alphamissense-dataset-license"},
    )
    assert [request.family for request in requests] == ["lookup"]


def test_bootstrap_rejects_unknown_environment() -> None:
    with pytest.raises(ValueError, match="environment"):
        build_bootstrap_requests(
            locks_dir=ROOT / "services/model_gateway/locks",
            environment="arbitrary",
            accepted_gates={"alphamissense-dataset-license"},
        )


def test_make_exposes_cloud_only_worker_lifecycle_commands() -> None:
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    local_bootstrap = (ROOT / "services/model_gateway/bootstrap.py").read_text(
        encoding="utf-8"
    )

    assert "bootstrap-model-workers:" in makefile
    assert "deploy-model-workers:" in makefile
    assert "smoke-model-workers:" in makefile
    assert "services.model_gateway.bootstrap bootstrap" in makefile
    assert "modal deploy -m services.model_gateway.control_app" in makefile
    assert "modal deploy -m services.model_gateway.worker_build_app" in makefile
    assert "GODSGATE_DEPLOY_ENV=" in makefile
    assert "urllib.request" not in local_bootstrap
    assert "subprocess" not in local_bootstrap


def test_bootstrap_requests_carry_remote_gate_and_exact_deployment_identity() -> None:
    requests = build_bootstrap_requests(
        locks_dir=ROOT / "services/model_gateway/locks",
        environment="staging",
        accepted_gates={
            "alphamissense-dataset-license",
            "annotation-model-licenses",
            "structure-model-licenses",
            "design-biosecurity-ack",
            "alphafold3-weights-terms",
        },
    )
    for request in requests:
        assert request.accepted_gate == request.license_gate
        assert request.operation_versions
        assert len(request.image_recipe_digest) == 64
