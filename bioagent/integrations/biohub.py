from __future__ import annotations

from dataclasses import dataclass
import json
import math
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import Request, urlopen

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
        self._factory = sdk_factory or _ProductionApiFactory()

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


class _ProductionApiFactory:
    def embedding_client(self, *, model: str, url: str, token: str) -> object:
        return _ProductionEmbeddingClient(_BiohubHttpClient(url=url, token=token), model)

    def structure_client(self, *, model: str, url: str, token: str) -> object:
        return _ProductionStructureClient(_BiohubHttpClient(url=url, token=token), model)


class _ProviderHttpError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class _BiohubHttpClient:
    """Small, model-free client for Biohub's versioned JSON endpoints."""

    def __init__(self, *, url: str, token: str, timeout_seconds: float = 300.0) -> None:
        self._url = url.rstrip("/") + "/"
        self._token = token
        self._timeout_seconds = timeout_seconds

    def post(self, endpoint: str, payload: dict[str, object]) -> dict[str, Any]:
        request = Request(
            urljoin(self._url, f"api/v1/{endpoint}"),
            data=json.dumps(payload, allow_nan=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self._token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=self._timeout_seconds) as response:
                decoded = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            detail = exc.read(4096).decode("utf-8", errors="replace")
            raise _ProviderHttpError(detail or str(exc), exc.code) from exc
        except (URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise _ProviderHttpError(str(exc)) from exc
        if not isinstance(decoded, dict):
            raise _ProviderHttpError("Biohub returned a non-object JSON response.")
        if "outputs" not in decoded and isinstance(decoded.get("data"), dict):
            decoded = decoded["data"]
        return decoded


class _ProductionEmbeddingClient:
    def __init__(self, client: _BiohubHttpClient, model: str) -> None:
        self._client = client
        self._model = model

    def encode(self, sequence: str) -> object:
        data = self._client.post(
            "encode",
            {
                "inputs": {
                    "sequence": sequence,
                    "secondary_structure": None,
                    "sasa": None,
                    "coordinates": None,
                },
                "model": self._model,
            },
        )
        outputs = data.get("outputs")
        if not isinstance(outputs, dict) or not isinstance(outputs.get("sequence"), list):
            raise _ProviderHttpError("Biohub encode response schema changed.")
        return outputs

    def logits(self, encoded: object, *, return_embeddings: bool) -> object:
        if not isinstance(encoded, dict):
            raise _ProviderHttpError("Biohub encoded input was invalid.")
        data = self._client.post(
            "logits",
            {
                "model": self._model,
                "inputs": {"sequence": encoded.get("sequence")},
                "logits_config": {
                    "sequence": True,
                    "return_embeddings": return_embeddings,
                    "return_mean_embedding": False,
                    "return_mean_hidden_states": False,
                    "return_hidden_states": False,
                    "sae_config": None,
                },
            },
        )
        return _EmbeddingAdapter(data.get("embeddings"))


@dataclass(frozen=True)
class _EmbeddingAdapter:
    embeddings: object


class _ProductionStructureClient:
    def __init__(self, client: _BiohubHttpClient, model: str) -> None:
        self._client = client
        self._model = model

    def fold(self, sequence: str) -> object:
        result = self._client.post(
            "fold",
            {
                "sequence": sequence,
                "msa": None,
                "include_distogram": False,
                "include_pae": False,
                "include_pair_chains_iptm": False,
                "num_sampling_steps": 32,
                "num_loops": 3,
                "include_embeddings": False,
                "model": self._model,
            },
        )
        coordinates = result.get("coordinates")
        plddt = result.get("plddt")
        structure_text = _coordinates_to_pdb(sequence, coordinates, plddt)
        mean_plddt = _mean_numeric(plddt)
        return _StructureAdapter(structure_text, "pdb", mean_plddt)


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


_THREE_LETTER = {
    "A": "ALA", "C": "CYS", "D": "ASP", "E": "GLU", "F": "PHE", "G": "GLY",
    "H": "HIS", "I": "ILE", "K": "LYS", "L": "LEU", "M": "MET", "N": "ASN",
    "P": "PRO", "Q": "GLN", "R": "ARG", "S": "SER", "T": "THR", "V": "VAL",
    "W": "TRP", "Y": "TYR",
}


def _coordinates_to_pdb(sequence: str, coordinates: object, plddt: object) -> str:
    coords = _strip_singleton_batches(coordinates)
    scores = _flatten_numbers(plddt)
    if not isinstance(coords, list) or len(coords) != len(sequence):
        raise _ProviderHttpError("Biohub fold coordinates did not match the input sequence.")
    lines = ["REMARK 250 GENERATED FROM BIOHUB HOSTED ESMFOLD2"]
    for index, (residue, atoms) in enumerate(zip(sequence, coords, strict=True), start=1):
        if not isinstance(atoms, list) or len(atoms) < 2:
            raise _ProviderHttpError("Biohub fold response omitted alpha-carbon coordinates.")
        xyz = atoms[1]
        if not isinstance(xyz, list) or len(xyz) != 3:
            raise _ProviderHttpError("Biohub fold alpha-carbon coordinate shape changed.")
        try:
            x, y, z = (float(item) for item in xyz)
        except (TypeError, ValueError) as exc:
            raise _ProviderHttpError("Biohub fold coordinates were non-numeric.") from exc
        confidence = scores[index - 1] if index <= len(scores) else 0.0
        lines.append(
            f"ATOM  {index:5d}  CA  {_THREE_LETTER.get(residue, 'UNK'):>3s} A{index:4d}    "
            f"{x:8.3f}{y:8.3f}{z:8.3f}  1.00{confidence:6.2f}           C"
        )
    lines.extend(["TER", "END", ""])
    return "\n".join(lines)


def _strip_singleton_batches(value: object) -> object:
    current = value
    while isinstance(current, list) and len(current) == 1 and isinstance(current[0], list):
        candidate = current[0]
        if candidate and isinstance(candidate[0], list):
            current = candidate
        else:
            break
    return current


def _flatten_numbers(value: object) -> list[float]:
    current = value
    while isinstance(current, list) and len(current) == 1 and isinstance(current[0], list):
        current = current[0]
    if not isinstance(current, list):
        return []
    result: list[float] = []
    for item in current:
        if isinstance(item, list):
            result.extend(_flatten_numbers(item))
        else:
            try:
                number = float(item)
            except (TypeError, ValueError):
                continue
            if math.isfinite(number):
                result.append(number)
    return result


def _mean_numeric(value: object) -> float | None:
    values = _flatten_numbers(value)
    return sum(values) / len(values) if values else None
