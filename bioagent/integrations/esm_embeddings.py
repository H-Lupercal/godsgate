from __future__ import annotations

from dataclasses import dataclass
import importlib.util
import json
from pathlib import Path
import sys
from typing import Any

from bioagent.config import EsmSettings
from bioagent.integrations.local_models import LocalModelUnavailableError
from bioagent.integrations.model_service import (
    ModelServiceDisabledError,
    ModelServiceRequestError,
    remote_readiness,
    require_credential,
)
from bioagent.models import SequenceEmbedding
from bioagent.utils import normalize_sequence, slugify


@dataclass
class EsmClient:
    settings: EsmSettings

    def available(self) -> bool:
        ready, _ = self.readiness()
        return ready

    def readiness(self) -> tuple[bool, str | None]:
        ready, blocker = remote_readiness(enabled=self.settings.enabled, has_credential=bool(str(self.settings.token or "").strip()))
        if not ready:
            return ready, blocker
        if not _module_available("esm"):
            return False, "esm_not_installed"
        return True, None

    def embed(self, sequence: str, sequence_id: str = "query") -> SequenceEmbedding:
        normalized = _validate_protein_sequence(sequence)
        self._ensure()
        vector = self._run_embedding(normalized)
        if not vector:
            raise ModelServiceRequestError("ESM embedding response contained no vector.")
        return self._persist_embedding(vector, sequence_id=sequence_id)

    def _ensure(self) -> None:
        if not self.settings.enabled:
            raise ModelServiceDisabledError("ESM embeddings are disabled.")
        require_credential(
            self.settings.token,
            service="Biohub ESM API",
            env_var="GODSGATE_BIOHUB_API_TOKEN",
            console_url="https://biohub.ai",
        )
        if not _module_available("esm"):
            raise LocalModelUnavailableError("ESM SDK is not installed. Install the optional esm package.", blocker="esm_not_installed")

    def _run_embedding(self, sequence: str) -> list[float]:
        try:
            import esm  # type: ignore  # noqa: F401
        except Exception as exc:
            raise LocalModelUnavailableError("ESM SDK is not installed. Install the optional esm package.", blocker="esm_not_installed") from exc
        raise ModelServiceRequestError(
            "ESM embedding inference requires the verified Biohub SDK request shape. "
            "Configure a backend-specific runner before enabling this path."
        )

    def _persist_embedding(self, vector: list[float], *, sequence_id: str) -> SequenceEmbedding:
        store = Path(self.settings.embedding_store_dir)
        try:
            store.mkdir(parents=True, exist_ok=True)
            path = store / f"{slugify(sequence_id)}.{slugify(self.settings.model)}.embedding.json"
            path.write_text(json.dumps([float(item) for item in vector]), encoding="utf-8")
        except Exception as exc:
            raise ModelServiceRequestError(f"Could not write ESM embedding artifact: {exc}") from exc
        pooled = _mean_pool(vector)
        return SequenceEmbedding(
            sequence_id=sequence_id,
            model=self.settings.model,
            dimensions=len(vector),
            vector_path=str(path),
            pooled=pooled,
            model_version=self.settings.model,
            source_url=self.settings.base_url,
        )


def parse_embedding_payload(payload: Any) -> list[float]:
    if isinstance(payload, dict):
        for key in ("embedding", "embeddings", "vector", "pooled"):
            value = payload.get(key)
            if isinstance(value, list):
                if value and isinstance(value[0], list):
                    value = value[0]
                return [float(item) for item in value]
    if isinstance(payload, list):
        if payload and isinstance(payload[0], list):
            payload = payload[0]
        return [float(item) for item in payload]
    return []


def _mean_pool(vector: list[float], max_dims: int = 16) -> list[float]:
    if len(vector) <= max_dims:
        return [float(item) for item in vector]
    bucket_size = len(vector) / max_dims
    pooled: list[float] = []
    for index in range(max_dims):
        start = int(index * bucket_size)
        end = int((index + 1) * bucket_size)
        chunk = vector[start:end] or [vector[min(start, len(vector) - 1)]]
        pooled.append(sum(float(item) for item in chunk) / len(chunk))
    return pooled


def _module_available(name: str) -> bool:
    if name in sys.modules:
        return True
    return importlib.util.find_spec(name) is not None


def _validate_protein_sequence(sequence: str) -> str:
    normalized = normalize_sequence(sequence)
    if not normalized:
        raise ValueError("protein sequence is required.")
    if any(char not in "ABCDEFGHIKLMNPQRSTVWXYZJUO*" for char in normalized):
        raise ValueError("protein sequence contains unsupported characters.")
    return normalized
