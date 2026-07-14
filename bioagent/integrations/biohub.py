from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from bioagent.integrations.model_service import (
    ModelBlocker,
    ModelServiceAuthError,
    ModelServiceRequestError,
    redact_text,
)


@dataclass(frozen=True)
class BiohubEmbeddingResult:
    residue_embeddings: object
    sequence_embedding: list[float]
    model: str
    model_version: str
    dimensions: int


@dataclass(frozen=True)
class BiohubStructureResult:
    structure_text: str
    structure_format: str
    mean_plddt: float | None
    model: str
    model_version: str


class BiohubFacade:
    def __init__(self, *, token: str, base_url: str, sdk_factory: object | None = None) -> None:
        value = str(token or "").strip()
        if not value:
            raise ModelServiceAuthError(
                "Biohub API token is required.",
                blocker=ModelBlocker.CREDENTIAL_MISSING.value,
            )
        self._token = value
        self._base_url = str(base_url or "https://biohub.ai").rstrip("/")
        self._factory = sdk_factory or _ProductionSdkFactory()

    def __repr__(self) -> str:
        return f"BiohubFacade(base_url={self._base_url!r}, token=[REDACTED])"

    def embed(self, sequence: str, *, model: str) -> BiohubEmbeddingResult:
        try:
            client = self._factory.embedding_client(
                model=model,
                url=self._base_url,
                token=self._token,
            )
            encoded = client.encode(sequence)
            output = client.logits(encoded, return_embeddings=True)
        except Exception as exc:
            self._raise_provider_error(exc)
        rows = _validated_embedding_rows(getattr(output, "embeddings", None), len(sequence))
        dimensions = len(rows[0])
        pooled = [sum(row[index] for row in rows) / len(rows) for index in range(dimensions)]
        return BiohubEmbeddingResult(
            residue_embeddings=rows,
            sequence_embedding=pooled,
            model="ESM C",
            model_version=str(model),
            dimensions=dimensions,
        )

    def fold(self, sequence: str, *, model: str) -> BiohubStructureResult:
        try:
            client = self._factory.structure_client(
                model=model,
                url=self._base_url,
                token=self._token,
            )
            output = client.fold(sequence)
        except Exception as exc:
            self._raise_provider_error(exc)
        try:
            structure_text = str(output.structure_text)
            structure_format = str(output.structure_format).lower()
            mean_plddt = None if output.mean_plddt is None else float(output.mean_plddt)
        except (AttributeError, TypeError, ValueError) as exc:
            raise ModelServiceRequestError(
                "Biohub structure response schema changed.",
                blocker=ModelBlocker.RESPONSE_SCHEMA_CHANGED.value,
            ) from exc
        if not structure_text.strip() or structure_format not in {"pdb", "cif", "mmcif"}:
            raise ModelServiceRequestError(
                "Biohub structure response contained no supported coordinate artifact.",
                blocker=ModelBlocker.OUTPUT_INVALID.value,
            )
        if mean_plddt is not None:
            if not math.isfinite(mean_plddt) or not 0.0 <= mean_plddt <= 100.0:
                raise ModelServiceRequestError(
                    "Biohub structure confidence was outside [0, 100].",
                    blocker=ModelBlocker.OUTPUT_INVALID.value,
                )
            if mean_plddt > 1.0:
                mean_plddt /= 100.0
        return BiohubStructureResult(
            structure_text=structure_text,
            structure_format="mmcif" if structure_format == "cif" else structure_format,
            mean_plddt=mean_plddt,
            model="ESMFold2",
            model_version=str(model),
        )

    def _raise_provider_error(self, exc: Exception) -> None:
        if isinstance(exc, (ModelServiceAuthError, ModelServiceRequestError)):
            raise exc
        status = getattr(exc, "status_code", None) or getattr(exc, "status", None)
        message = redact_text(str(exc), (self._token,))
        lowered = message.lower()
        if status in {401, 403}:
            raise ModelServiceAuthError(
                f"Biohub rejected the configured credential: {message}",
                blocker=ModelBlocker.CREDENTIAL_REJECTED.value,
            ) from exc
        if status == 429:
            raise ModelServiceRequestError(
                f"Biohub rate limited the request: {message}",
                status=429,
                blocker=ModelBlocker.PROVIDER_RATE_LIMITED.value,
            ) from exc
        if "quota" in lowered:
            raise ModelServiceRequestError(
                f"Biohub quota is exhausted: {message}",
                status=status,
                blocker=ModelBlocker.PROVIDER_QUOTA_EXHAUSTED.value,
            ) from exc
        raise ModelServiceRequestError(
            f"Biohub request failed: {message}",
            status=status,
            blocker=ModelBlocker.PROVIDER_UNAVAILABLE.value,
        ) from exc


class _ProductionSdkFactory:
    def embedding_client(self, *, model: str, url: str, token: str) -> object:
        try:
            from esm.sdk import esmc_client  # type: ignore
            from esm.sdk.api import ESMProtein, LogitsConfig  # type: ignore
        except ImportError as exc:
            raise ModelServiceRequestError(
                "The optional Biohub ESM SDK is not installed.",
                blocker=ModelBlocker.SDK_MISSING.value,
            ) from exc
        raw_client = esmc_client(model=model, url=url, token=token)
        return _ProductionEmbeddingClient(raw_client, ESMProtein, LogitsConfig)

    def structure_client(self, *, model: str, url: str, token: str) -> object:
        try:
            from esm.sdk.api import FoldingConfig  # type: ignore
            from esm.sdk.forge import SequenceStructureForgeInferenceClient  # type: ignore
            from esm.utils.structure.input_builder import ProteinInput, StructurePredictionInput  # type: ignore
        except ImportError as exc:
            raise ModelServiceRequestError(
                "The optional Biohub ESM SDK is not installed.",
                blocker=ModelBlocker.SDK_MISSING.value,
            ) from exc
        raw_client = SequenceStructureForgeInferenceClient(model=model, url=url, token=token)
        return _ProductionStructureClient(raw_client, ProteinInput, StructurePredictionInput, FoldingConfig)


class _ProductionEmbeddingClient:
    def __init__(self, client: object, protein_type: object, logits_config_type: object) -> None:
        self._client = client
        self._protein_type = protein_type
        self._logits_config_type = logits_config_type

    def encode(self, sequence: str) -> object:
        return self._client.encode(self._protein_type(sequence=sequence))

    def logits(self, encoded: object, *, return_embeddings: bool) -> object:
        config = self._logits_config_type(sequence=True, return_embeddings=return_embeddings)
        return self._client.logits(encoded, config)


class _ProductionStructureClient:
    def __init__(self, client: object, protein_type: object, input_type: object, config_type: object) -> None:
        self._client = client
        self._protein_type = protein_type
        self._input_type = input_type
        self._config_type = config_type

    def fold(self, sequence: str) -> object:
        request = self._input_type(sequences=[self._protein_type(id="A", sequence=sequence)])
        result = self._client.fold_all_atom(
            request,
            config=self._config_type(num_loops=3, num_sampling_steps=32, seed=0),
        )
        structure_text = result.complex.to_mmcif()
        mean_plddt = _tensor_mean(result.plddt)
        return _StructureAdapter(structure_text, "mmcif", mean_plddt)


@dataclass(frozen=True)
class _StructureAdapter:
    structure_text: str
    structure_format: str
    mean_plddt: float | None


def _validated_embedding_rows(value: object, sequence_length: int) -> list[list[float]]:
    converted = _to_builtin(value)
    if isinstance(converted, list) and len(converted) == 1 and isinstance(converted[0], list):
        first = converted[0]
        if first and isinstance(first[0], list):
            converted = first
    if not isinstance(converted, list) or not converted or not all(isinstance(row, list) for row in converted):
        raise ModelServiceRequestError(
            "Biohub embedding output was not a rank-2 residue matrix.",
            blocker=ModelBlocker.OUTPUT_INVALID.value,
        )
    if len(converted) == sequence_length + 2:
        converted = converted[1:-1]
    if len(converted) != sequence_length or not converted:
        raise ModelServiceRequestError(
            "Biohub embedding residue count did not match the input sequence.",
            blocker=ModelBlocker.OUTPUT_INVALID.value,
        )
    rows: list[list[float]] = []
    dimensions: int | None = None
    try:
        for raw_row in converted:
            row = [float(item) for item in raw_row]
            if not row or any(not math.isfinite(item) for item in row):
                raise ValueError
            dimensions = dimensions or len(row)
            if len(row) != dimensions:
                raise ValueError
            rows.append(row)
    except (TypeError, ValueError) as exc:
        raise ModelServiceRequestError(
            "Biohub embedding matrix contained invalid numeric values or dimensions.",
            blocker=ModelBlocker.OUTPUT_INVALID.value,
        ) from exc
    return rows


def _to_builtin(value: object) -> Any:
    current = value
    for name in ("detach", "cpu"):
        method = getattr(current, name, None)
        if callable(method):
            current = method()
    tolist = getattr(current, "tolist", None)
    if callable(tolist):
        current = tolist()
    return current


def _tensor_mean(value: object) -> float | None:
    mean = getattr(value, "mean", None)
    if callable(mean):
        result = mean()
        item = getattr(result, "item", None)
        return float(item() if callable(item) else result)
    return None
