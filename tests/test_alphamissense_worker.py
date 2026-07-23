from __future__ import annotations

import gzip
from pathlib import Path

import pytest

from services.model_gateway.indexes.alphamissense import (
    AlphaMissenseIndexError,
    build_index,
    lookup_prediction,
)
from services.model_gateway.modal_app import worker_definitions
from services.model_gateway.worker_catalog import DeploymentManifest, WorkerCatalog
from services.model_gateway.worker_images import worker_image_definitions
from services.model_gateway.workers import alphamissense as worker


FIXTURE = """#CHROM\tPOS\tREF\tALT\tgenome\tuniprot_id\ttranscript_id\tprotein_variant\tam_pathogenicity\tam_class
chr17\t1\tA\tG\thg38\tP04637\tENST1\tR175H\t0.9876\tlikely_pathogenic
chr17\t2\tA\tC\thg38\tP04637\tENST1\tR175H\t0.9876\tlikely_pathogenic
chr1\t3\tC\tT\thg38\tQ8NH21\tENST2\tV2L\t0.2937\tlikely_benign
"""


def _fixture(tmp_path: Path, content: str = FIXTURE) -> tuple[Path, Path]:
    source = tmp_path / "predictions.tsv.gz"
    with gzip.open(source, "wt", encoding="utf-8", newline="") as handle:
        handle.write(content)
    return source, tmp_path / "alphamissense.sqlite3"


def test_build_and_lookup_returns_constant_shape_provenance(tmp_path: Path) -> None:
    source, database = _fixture(tmp_path)
    manifest = build_index(source, database, dataset_version="hg38-2023")

    result = lookup_prediction(database, accession="p04637", protein_variant="r175h")

    assert result == {
        "uniprot_accession": "P04637",
        "protein_variant": "R175H",
        "am_pathogenicity": 0.9876,
        "am_class": "likely_pathogenic",
        "dataset_version": "hg38-2023",
        "source_url": "https://storage.googleapis.com/dm_alphamissense/AlphaMissense_hg38.tsv.gz",
        "attribution": "AlphaMissense Database, Google DeepMind; CC BY-NC-SA 4.0",
    }
    assert manifest["row_count"] == 3
    assert manifest["unique_prediction_count"] == 2
    assert manifest["smoke_fixture"] == result


@pytest.mark.parametrize("variant", ["", "R0H", "R175", "175H", "R175HH"])
def test_lookup_rejects_invalid_variants(tmp_path: Path, variant: str) -> None:
    source, database = _fixture(tmp_path)
    build_index(source, database, dataset_version="fixture")
    with pytest.raises(AlphaMissenseIndexError):
        lookup_prediction(database, accession="P04637", protein_variant=variant)


def test_index_rejects_conflicting_duplicate_predictions(tmp_path: Path) -> None:
    source, database = _fixture(
        tmp_path,
        FIXTURE.replace(
            "chr17\t2\tA\tC\thg38\tP04637\tENST1\tR175H\t0.9876\tlikely_pathogenic",
            "chr17\t2\tA\tC\thg38\tP04637\tENST1\tR175H\t0.1111\tlikely_benign",
        ),
    )
    with pytest.raises(AlphaMissenseIndexError, match="conflicting"):
        build_index(source, database, dataset_version="fixture")


def test_unknown_accession_variant_and_reference_are_distinct(tmp_path: Path) -> None:
    source, database = _fixture(tmp_path)
    build_index(source, database, dataset_version="fixture")
    with pytest.raises(AlphaMissenseIndexError, match="accession"):
        lookup_prediction(database, accession="UNKNOWN", protein_variant="R175H")
    with pytest.raises(AlphaMissenseIndexError, match="reference residue"):
        lookup_prediction(database, accession="P04637", protein_variant="A175H")
    with pytest.raises(AlphaMissenseIndexError, match="variant"):
        lookup_prediction(database, accession="P04637", protein_variant="R176H")


def test_exact_smoke_manifest_makes_only_real_alphamissense_worker_ready() -> None:
    lookup = next(item for item in worker_image_definitions() if item.family == "lookup")
    manifest = worker.deployment_manifest(
        image_recipe_digest=lookup.image_recipe_digest,
        completed_at="2026-07-22T00:00:00Z",
    )
    definition = next(item for item in worker_definitions() if item.operation == "alphamissense")
    catalog = WorkerCatalog(
        [definition],
        manifests={"alphamissense": DeploymentManifest.from_dict(manifest)},
    )

    assert catalog.ready_operations() == {"alphamissense"}
    assert definition.deployment_name == "alphamissense"
    assert definition.requires_gpu is False
