from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re

from ..indexes.alphamissense import build_index, index_manifest, lookup_prediction


OPERATION = "alphamissense"
CONTRACT_VERSION = "v1"
MODEL_VERSION = "2026-07"
DATASET_VERSION = "hg38-2023-09"
DATASET_SHA256 = "0516cfd71c0767ac8f9c469252d429000e94e02c008b6e3a46d4b4646fcd3475"
LICENSE_GATE = "alphamissense-dataset-license"
MAX_INPUT_BYTES = 8_192
MAX_OUTPUT_BYTES = 16_384
VARIANT_RE = re.compile(r"^[A-Z]\d+[A-Z]$")


def database_path(asset_root: str | Path) -> Path:
    return Path(asset_root) / "lookup" / "indexes" / "alphamissense.sqlite3"


def dataset_path(asset_root: str | Path) -> Path:
    return Path(asset_root) / "lookup" / "assets" / f"asset-0-{DATASET_SHA256}"


def bootstrap_index(asset_root: str | Path) -> dict[str, object]:
    source = dataset_path(asset_root)
    destination = database_path(asset_root)
    if destination.is_file():
        manifest = index_manifest(destination)
        if manifest.get("dataset_version") == DATASET_VERSION:
            return manifest
    return build_index(source, destination, dataset_version=DATASET_VERSION)


def execute(payload: dict[str, object], *, asset_root: str | Path) -> dict[str, object]:
    accession = str(payload.get("accession") or "").strip().upper()
    variant = str(payload.get("protein_variant") or "").strip().upper()
    if not accession or len(accession) > 32 or not VARIANT_RE.fullmatch(variant):
        raise ValueError("AlphaMissense requires a bounded accession and amino-acid substitution.")
    return lookup_prediction(
        database_path(asset_root),
        accession=accession,
        protein_variant=variant,
    )


def smoke(asset_root: str | Path) -> dict[str, object]:
    manifest = index_manifest(database_path(asset_root))
    fixture = manifest.get("smoke_fixture")
    if not isinstance(fixture, dict):
        raise ValueError("AlphaMissense index has no self-derived smoke fixture.")
    result = execute(
        {
            "accession": fixture.get("uniprot_accession"),
            "protein_variant": fixture.get("protein_variant"),
        },
        asset_root=asset_root,
    )
    if result != fixture:
        raise ValueError("AlphaMissense smoke result did not equal its source-derived fixture.")
    return result


def code_digest() -> str:
    digest = hashlib.sha256()
    for path in (
        Path(__file__),
        Path(__file__).parents[1] / "indexes" / "alphamissense.py",
    ):
        digest.update(path.read_bytes())
    return "sha256:" + digest.hexdigest()


def deployment_manifest(*, image_recipe_digest: str, completed_at: str) -> dict[str, object]:
    image_digest = f"sha256:{image_recipe_digest}"
    model_digest = f"sha256:{DATASET_SHA256}"
    return {
        "operation": OPERATION,
        "contract_version": CONTRACT_VERSION,
        "deployment_name": OPERATION,
        "image_digest": image_digest,
        "model_digest": model_digest,
        "model_version": MODEL_VERSION,
        "code_digest": code_digest(),
        "accepted_gates": [LICENSE_GATE],
        "smoke_receipt": {
            "operation": OPERATION,
            "contract_version": CONTRACT_VERSION,
            "image_digest": image_digest,
            "model_digest": model_digest,
            "passed": True,
            "completed_at": completed_at,
        },
    }


def canonical_output_bytes(output: dict[str, object]) -> bytes:
    return json.dumps(output, allow_nan=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
