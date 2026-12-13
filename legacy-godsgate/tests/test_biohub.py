from __future__ import annotations

import math
import json
from pathlib import Path
import tempfile
import unittest

from bioagent.config import EsmSettings
from bioagent.integrations.biohub import BiohubFacade
from bioagent.integrations.biohub import BiohubEmbeddingResult, BiohubStructureResult
from bioagent.integrations.esm_embeddings import EsmClient
from bioagent.integrations.model_service import (
    CapabilityReadiness,
    ModelBlocker,
    ModelServiceAuthError,
    ModelServiceRequestError,
)


class _EmbeddingOutput:
    def __init__(self, embeddings: object) -> None:
        self.embeddings = embeddings


class _EmbeddingClient:
    def __init__(self, embeddings: object, error: Exception | None = None) -> None:
        self.embeddings = embeddings
        self.error = error
        self.calls: list[tuple[str, object]] = []

    def encode(self, sequence: str) -> object:
        self.calls.append(("encode", sequence))
        return {"encoded": sequence}

    def logits(self, encoded: object, *, return_embeddings: bool) -> object:
        self.calls.append(("logits", (encoded, return_embeddings)))
        if self.error:
            raise self.error
        return _EmbeddingOutput(self.embeddings)


class _Factory:
    def __init__(self, client: object) -> None:
        self.client = client
        self.calls: list[tuple[str, str, str]] = []

    def embedding_client(self, *, model: str, url: str, token: str) -> object:
        self.calls.append((model, url, token))
        return self.client


class _StructureClient:
    def __init__(self, result: object) -> None:
        self.result = result
        self.sequence = ""

    def fold(self, sequence: str) -> object:
        self.sequence = sequence
        return self.result


class _StructureFactory:
    def __init__(self, client: _StructureClient) -> None:
        self.client = client
        self.calls: list[tuple[str, str, str]] = []

    def structure_client(self, *, model: str, url: str, token: str) -> object:
        self.calls.append((model, url, token))
        return self.client


class _ProviderError(RuntimeError):
    def __init__(self, message: str, status_code: int) -> None:
        super().__init__(message)
        self.status_code = status_code


class BiohubFacadeTests(unittest.TestCase):
    def test_configured_biohub_client_is_not_live_ready_before_workload(self) -> None:
        client = EsmClient(
            EsmSettings(enabled=True, token="token"),
            facade=object(),  # type: ignore[arg-type]
        )

        readiness = client.readiness()

        self.assertIsInstance(readiness, CapabilityReadiness)
        self.assertTrue(readiness.configured)
        self.assertFalse(readiness.to_dict()["ready"])
        self.assertEqual(readiness.blocker, ModelBlocker.LIVE_PROBE_UNSUPPORTED.value)
        self.assertEqual(readiness.provider, "biohub")
        self.assertEqual(readiness.model, "esmc-600m-2024-12")

    def test_embed_passes_explicit_config_and_mean_pools_residues(self) -> None:
        client = _EmbeddingClient(
            [[[99.0, 99.0], [1.0, 3.0], [3.0, 5.0], [88.0, 88.0]]]
        )
        factory = _Factory(client)
        facade = BiohubFacade(token="secret-token", base_url="https://biohub.ai", sdk_factory=factory)

        result = facade.embed("AC", model="esmc-600m-2024-12")

        self.assertEqual(factory.calls, [("esmc-600m-2024-12", "https://biohub.ai", "secret-token")])
        self.assertEqual(client.calls[0], ("encode", "AC"))
        self.assertEqual(result.residue_embeddings, [[1.0, 3.0], [3.0, 5.0]])
        self.assertEqual(result.sequence_embedding, [2.0, 4.0])
        self.assertEqual(result.dimensions, 2)
        self.assertEqual(result.model, "ESM C")
        self.assertEqual(result.model_version, "esmc-600m-2024-12")
        self.assertNotIn("secret-token", repr(facade))

    def test_embed_rejects_missing_nonfinite_and_wrong_rank_data(self) -> None:
        cases = (None, [], [[1.0, math.nan]], [1.0, 2.0], [[[1.0]], [[2.0]]])
        for embeddings in cases:
            with self.subTest(embeddings=embeddings):
                facade = BiohubFacade(
                    token="token",
                    base_url="https://biohub.ai",
                    sdk_factory=_Factory(_EmbeddingClient(embeddings)),
                )
                with self.assertRaises(ModelServiceRequestError) as caught:
                    facade.embed("AC", model="esmc-600m-2024-12")
                self.assertEqual(caught.exception.blocker, ModelBlocker.OUTPUT_INVALID.value)

    def test_blank_token_and_provider_errors_are_typed_and_redacted(self) -> None:
        with self.assertRaises(ModelServiceAuthError):
            BiohubFacade(token="", base_url="https://biohub.ai", sdk_factory=_Factory(object()))

        cases = (
            (401, ModelBlocker.CREDENTIAL_REJECTED.value),
            (429, ModelBlocker.PROVIDER_RATE_LIMITED.value),
            (500, ModelBlocker.PROVIDER_UNAVAILABLE.value),
        )
        for status, blocker in cases:
            token = "super-secret-token"
            error = _ProviderError(f"provider failed with {token}", status)
            facade = BiohubFacade(
                token=token,
                base_url="https://biohub.ai",
                sdk_factory=_Factory(_EmbeddingClient([], error=error)),
            )
            with self.subTest(status=status), self.assertRaises(Exception) as caught:
                facade.embed("AC", model="esmc-600m-2024-12")
            self.assertEqual(getattr(caught.exception, "blocker", None), blocker)
            self.assertNotIn(token, str(caught.exception))

    def test_esm_client_persists_binary_residue_artifact_and_metadata(self) -> None:
        class FakeFacade:
            def embed(self, sequence: str, *, model: str) -> BiohubEmbeddingResult:
                return BiohubEmbeddingResult(
                    residue_embeddings=[[1.0, 3.0], [3.0, 5.0]],
                    sequence_embedding=[2.0, 4.0],
                    model="ESM C",
                    model_version=model,
                    dimensions=2,
                )

        with tempfile.TemporaryDirectory() as tempdir:
            settings = EsmSettings(
                enabled=True,
                token="token",
                model="esmc-600m-2024-12",
                embedding_store_dir=tempdir,
            )
            prediction = EsmClient(settings, facade=FakeFacade()).embed("AC", "seq1")  # type: ignore[arg-type]
            artifact = Path(prediction.vector_path)
            metadata = json.loads(artifact.with_suffix(".json").read_text(encoding="utf-8"))

            self.assertEqual(artifact.stat().st_size, 16)
            self.assertEqual(prediction.pooled, [2.0, 4.0])
            self.assertEqual(prediction.dimensions, 2)
            self.assertEqual(metadata["pooling"], "mean_over_residues")
            self.assertEqual(metadata["dtype"], "float32-little-endian")
            self.assertEqual(len(metadata["artifact_sha256"]), 64)

    def test_fold_preserves_verified_structure_fields(self) -> None:
        provider_result = BiohubStructureResult(
            structure_text="data_model\n_atom_site.id 1\n",
            structure_format="mmcif",
            mean_plddt=82.5,
            model="ignored-provider-label",
            model_version="ignored-provider-version",
        )
        client = _StructureClient(provider_result)
        factory = _StructureFactory(client)
        facade = BiohubFacade(token="token", base_url="https://biohub.ai", sdk_factory=factory)

        result = facade.fold("AC", model="esmfold2-fast-2026-05")

        self.assertEqual(factory.calls, [("esmfold2-fast-2026-05", "https://biohub.ai", "token")])
        self.assertEqual(client.sequence, "AC")
        self.assertEqual(result.structure_text, provider_result.structure_text)
        self.assertEqual(result.structure_format, "mmcif")
        self.assertAlmostEqual(result.mean_plddt or 0.0, 0.825)
        self.assertEqual(result.model, "ESMFold2")
        self.assertEqual(result.model_version, "esmfold2-fast-2026-05")

    def test_fold_rejects_missing_structure_and_invalid_confidence(self) -> None:
        cases = (
            BiohubStructureResult("", "mmcif", 0.8, "", ""),
            BiohubStructureResult("data_x\n_atom_site.id 1\n", "mmcif", float("nan"), "", ""),
            object(),
        )
        for result in cases:
            with self.subTest(result=result):
                facade = BiohubFacade(
                    token="token",
                    base_url="https://biohub.ai",
                    sdk_factory=_StructureFactory(_StructureClient(result)),
                )
                with self.assertRaises(ModelServiceRequestError):
                    facade.fold("AC", model="esmfold2-fast-2026-05")


if __name__ == "__main__":
    unittest.main()
