from __future__ import annotations

from dataclasses import dataclass
import urllib.error
import urllib.parse

from bioagent.config import EsmAtlasSettings
from bioagent.integrations.model_service import ModelServiceDisabledError, ModelServiceNotFoundError, ModelServiceRequestError
from bioagent.models import PredictedStructure
from bioagent.utils import http_get_json, http_get_text


@dataclass
class EsmAtlasClient:
    settings: EsmAtlasSettings

    def available(self) -> bool:
        return bool(self.settings.enabled)

    def fetch_structure(self, identifier: str) -> PredictedStructure:
        if not self.settings.enabled:
            raise ModelServiceDisabledError("ESM Atlas lookup is disabled.")
        normalized = str(identifier or "").strip()
        if not normalized:
            raise ValueError("ESM Atlas identifier is required.")
        base = self.settings.base_url.rstrip("/")
        encoded = urllib.parse.quote(normalized)
        try:
            payload = http_get_json(f"{base}/structure/{encoded}", timeout=self.settings.timeout_seconds)
        except Exception:
            try:
                text = http_get_text(f"{base}/fetchPredictedStructure/{encoded}", timeout=self.settings.timeout_seconds)
                if text.strip():
                    return PredictedStructure(
                        query_id=normalized,
                        structure_format="pdb" if text.lstrip().startswith(("ATOM", "HEADER")) else "mmcif",
                        structure_text=text,
                        mean_plddt=None,
                        model="ESM Atlas",
                        source_url=f"{base}/{encoded}",
                    )
            except Exception as exc:
                raise ModelServiceNotFoundError(f"ESM Atlas is unavailable or has no structure for {normalized}.") from exc
            raise ModelServiceNotFoundError(f"ESM Atlas returned no structure for {normalized}.")
        if not isinstance(payload, dict):
            raise ModelServiceRequestError("ESM Atlas returned a non-object response.")
        structure_text = str(payload.get("structure") or payload.get("structure_text") or payload.get("pdb") or payload.get("mmcif") or "")
        if not structure_text:
            raise ModelServiceNotFoundError(f"ESM Atlas returned no structure for {normalized}.")
        mean_plddt = _to_float(payload.get("mean_plddt") or payload.get("plddt") or payload.get("confidence"))
        if mean_plddt is not None and mean_plddt > 1.0:
            mean_plddt = mean_plddt / 100.0
        return PredictedStructure(
            query_id=normalized,
            structure_format=str(payload.get("format") or payload.get("structure_format") or "pdb"),
            structure_text=structure_text,
            mean_plddt=mean_plddt,
            model=str(payload.get("model") or "ESM Atlas"),
            model_version=str(payload.get("model_version") or ""),
            source_url=str(payload.get("source_url") or f"{base}/{encoded}"),
        )


def _to_float(value: object) -> float | None:
    try:
        if value in (None, ""):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None
