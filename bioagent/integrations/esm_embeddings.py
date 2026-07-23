from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import struct
from typing import Any

from bioagent.config import EsmSettings
from bioagent.integrations.biohub import BiohubFacade, BiohubEmbeddingResult
from bioagent.integrations.model_service import (
    CapabilityReadiness,
    ModelBlocker,
    ModelLifecycleState,
    ModelServiceDisabledError,
    ModelServiceRequestError,
    require_credential,
    resolve_credential,
)
from bioagent.models import SequenceEmbedding
from bioagent.utils import normalize_sequence, slugify


@dataclass
class EsmClient:
    settings: EsmSettings
    facade: BiohubFacade | None = None

    def available(self) -> bool:
        return bool(self.readiness().to_dict()["ready"])

    def readiness(self) -> CapabilityReadiness:
        token = self._token()
        if not self.settings.enabled:
            return CapabilityReadiness.blocked(
                ModelBlocker.DISABLED,
                detail="Biohub ESMC embeddings are disabled.",
                provider="biohub",
                backend=self.settings.model,
            )
        if not token:
            return CapabilityReadiness.blocked(
                ModelBlocker.CREDENTIAL_MISSING,
                detail="Set GODSGATE_BIOHUB_API_TOKEN.",
                provider="biohub",
                backend=self.settings.model,
            )
        return CapabilityReadiness(
            state=ModelLifecycleState.CONFIGURED,
            ready_local=False,
            configured=True,
            blocker=ModelBlocker.LIVE_PROBE_UNSUPPORTED.value,
            detail="Biohub has no zero-workload contract probe; run the opt-in hosted smoke.",
            provider="biohub",
            backend=self.settings.model,
            model=self.settings.model,
            remote_data=True,
            accelerator="provider-managed",
        )

    def embed(self, sequence: str, sequence_id: str = "query") -> SequenceEmbedding:
        normalized = _validate_protein_sequence(sequence)
        self._ensure()
        result = self._run_embedding(normalized)
        return self._persist_embedding(result, sequence=normalized, sequence_id=sequence_id)

    def _ensure(self) -> None:
        if not self.settings.enabled:
            raise ModelServiceDisabledError("ESM embeddings are disabled.")
        require_credential(
            self._token(),
            service="Biohub ESM API",
            env_var="GODSGATE_BIOHUB_API_TOKEN",
            console_url="https://biohub.ai",
        )

    def _run_embedding(self, sequence: str) -> BiohubEmbeddingResult:
        facade = self.facade or BiohubFacade(
            token=self._token(),
            base_url=self.settings.base_url,
        )
        return facade.embed(sequence, model=self.settings.model)

    def _persist_embedding(
        self,
        result: BiohubEmbeddingResult,
        *,
        sequence: str,
        sequence_id: str,
    ) -> SequenceEmbedding:
        store = Path(self.settings.embedding_store_dir)
        try:
            store.mkdir(parents=True, exist_ok=True)
            stem = f"{slugify(sequence_id)}.{slugify(result.model_version)}.residue-embeddings"
            path = store / f"{stem}.f32"
            hasher = hashlib.sha256()
            with path.open("wb") as handle:
                for row in list(result.residue_embeddings):
                    for item in list(row):
                        packed = struct.pack("<f", float(item))
                        handle.write(packed)
                        hasher.update(packed)
            metadata_path = store / f"{stem}.json"
            metadata = {
                "input_sha256": hashlib.sha256(sequence.encode("utf-8")).hexdigest(),
                "pooling": "mean_over_residues",
                "residues": len(list(result.residue_embeddings)),
                "dimensions": result.dimensions,
                "dtype": "float32-little-endian",
                "model": result.model,
                "model_version": result.model_version,
                "transport_version": "biohub-direct-http-v1",
                "artifact_sha256": hasher.hexdigest(),
                "artifact": path.name,
            }
            metadata_path.write_text(json.dumps(metadata, indent=2, sort_keys=True), encoding="utf-8")
        except Exception as exc:
            raise ModelServiceRequestError(f"Could not write ESM embedding artifact: {exc}") from exc
        return SequenceEmbedding(
            sequence_id=sequence_id,
            model=result.model,
            dimensions=result.dimensions,
            vector_path=str(path),
            pooled=result.sequence_embedding,
            model_version=result.model_version,
            source_url=self.settings.base_url,
        )

    def _token(self) -> str:
        return resolve_credential(
            self.settings.token,
            ("GODSGATE_BIOHUB_API_TOKEN",),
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


def _validate_protein_sequence(sequence: str) -> str:
    normalized = normalize_sequence(sequence)
    if not normalized:
        raise ValueError("protein sequence is required.")
    if any(char not in "ABCDEFGHIKLMNPQRSTVWXYZJUO*" for char in normalized):
        raise ValueError("protein sequence contains unsupported characters.")
    return normalized
