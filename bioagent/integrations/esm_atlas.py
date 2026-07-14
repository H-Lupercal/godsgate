from __future__ import annotations

from dataclasses import dataclass
import math
import re
import urllib.error
import urllib.parse

from bioagent.config import EsmAtlasSettings
from bioagent.integrations.model_service import (
    ModelBlocker,
    ModelServiceDisabledError,
    ModelServiceNotFoundError,
    ModelServiceRequestError,
)
from bioagent.models import PredictedStructure
from bioagent.utils import http_get_text


MGYP_PATTERN = re.compile(r"^MGYP\d+$")
MODEL_TITLE_PATTERN = re.compile(r"^TITLE\s+ESMFOLD\s+V([A-Za-z0-9_.-]+)\b", re.MULTILINE | re.IGNORECASE)


@dataclass
class EsmAtlasClient:
    settings: EsmAtlasSettings

    def available(self) -> bool:
        """Report configuration readiness only; this does not probe the service."""

        return bool(self.settings.enabled)

    def fetch_structure(self, identifier: str) -> PredictedStructure:
        if not self.settings.enabled:
            raise ModelServiceDisabledError("ESM Atlas lookup is disabled.")
        normalized = str(identifier or "").strip().upper()
        if not MGYP_PATTERN.fullmatch(normalized):
            raise ValueError("ESM Atlas identifier must be an MGnify protein identifier like MGYP002537940442.")
        base = self.settings.base_url.rstrip("/")
        encoded = urllib.parse.quote(normalized, safe="")
        source_url = f"{base}/fetchPredictedStructure/{encoded}"
        try:
            text = http_get_text(source_url, timeout=self.settings.timeout_seconds)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise ModelServiceNotFoundError(f"ESM Atlas has no structure for {normalized}.") from exc
            blocker = (
                ModelBlocker.PROVIDER_RATE_LIMITED
                if exc.code == 429
                else ModelBlocker.PROVIDER_UNAVAILABLE
                if exc.code >= 500
                else ModelBlocker.RESPONSE_SCHEMA_CHANGED
            )
            raise ModelServiceRequestError(
                f"ESM Atlas request failed with HTTP {exc.code}.",
                status=exc.code,
                blocker=blocker.value,
            ) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ModelServiceRequestError(
                "ESM Atlas could not be reached.",
                blocker=ModelBlocker.PROVIDER_UNAVAILABLE.value,
            ) from exc
        except UnicodeDecodeError as exc:
            raise ModelServiceRequestError(
                "ESM Atlas returned text that is not valid UTF-8.",
                blocker=ModelBlocker.OUTPUT_INVALID.value,
            ) from exc

        model, model_version, mean_plddt = parse_esm_atlas_pdb(text)
        return PredictedStructure(
            query_id=normalized,
            structure_format="pdb",
            structure_text=text,
            mean_plddt=mean_plddt,
            model=model,
            model_version=model_version,
            source_url=source_url,
        )


def parse_esm_atlas_pdb(text: str) -> tuple[str, str, float | None]:
    """Validate the documented PDB response and extract bounded provenance."""

    if not isinstance(text, str) or not text.strip():
        raise ModelServiceRequestError(
            "ESM Atlas returned an empty structure.",
            blocker=ModelBlocker.OUTPUT_INVALID.value,
        )
    atom_lines = [line for line in text.splitlines() if line.startswith(("ATOM  ", "HETATM"))]
    if not atom_lines:
        raise ModelServiceRequestError(
            "ESM Atlas response is not recognizable PDB coordinate text.",
            blocker=ModelBlocker.OUTPUT_INVALID.value,
        )
    title_match = MODEL_TITLE_PATTERN.search(text)
    model_version = f"v{title_match.group(1)}" if title_match else ""
    confidence_values: list[float] = []
    for line in atom_lines:
        raw_value = line[60:66].strip() if len(line) >= 66 else ""
        if not raw_value:
            continue
        try:
            value = float(raw_value)
        except ValueError as exc:
            raise ModelServiceRequestError(
                "ESM Atlas PDB contains an invalid confidence field.",
                blocker=ModelBlocker.OUTPUT_INVALID.value,
            ) from exc
        if not math.isfinite(value) or not 0.0 <= value <= 100.0:
            raise ModelServiceRequestError(
                "ESM Atlas PDB confidence is outside [0, 100].",
                blocker=ModelBlocker.OUTPUT_INVALID.value,
            )
        confidence_values.append(value)
    mean_plddt = sum(confidence_values) / len(confidence_values) / 100.0 if confidence_values else None
    return "ESMFold", model_version, mean_plddt
