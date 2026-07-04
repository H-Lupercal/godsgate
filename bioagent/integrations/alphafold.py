from __future__ import annotations

from dataclasses import dataclass
import urllib.parse

from bioagent.config import AlphafoldSettings
from bioagent.models import AlphaFoldStructure
from bioagent.utils import http_get_json, http_get_text, safe_http_call


class AlphafoldUnavailableError(RuntimeError):
    """Raised when AlphaFold DB lookup is disabled."""


class AlphafoldNotFoundError(RuntimeError):
    """Raised when no AlphaFold model or structure exists for an accession."""


@dataclass
class AlphafoldClient:
    settings: AlphafoldSettings

    def available(self) -> bool:
        return bool(self.settings.enabled)

    def fetch_structure(self, accession: str) -> AlphaFoldStructure:
        if not self.settings.enabled:
            raise AlphafoldUnavailableError("AlphaFold DB lookup is disabled.")
        normalized = str(accession or "").strip().upper()
        if not normalized:
            raise AlphafoldNotFoundError("Empty UniProt accession.")

        meta_url = (
            f"{self.settings.base_url.rstrip('/')}"
            f"{self.settings.prediction_path}{urllib.parse.quote(normalized)}"
        )
        payload = safe_http_call(http_get_json, meta_url, timeout=self.settings.timeout_seconds)
        if not payload or not isinstance(payload, list):
            raise AlphafoldNotFoundError(f"No AlphaFold model for accession '{normalized}'.")
        record = dict(payload[0] or {})
        if not record:
            raise AlphafoldNotFoundError(f"No AlphaFold model for accession '{normalized}'.")

        fmt = str(self.settings.structure_format or "cif").strip().lower()
        if fmt not in {"cif", "pdb"}:
            fmt = "cif"
        url_key = "cifUrl" if fmt == "cif" else "pdbUrl"
        structure_url = str(record.get(url_key) or "")
        if not structure_url:
            alternate_key = "pdbUrl" if fmt == "cif" else "cifUrl"
            structure_url = str(record.get(alternate_key) or "")
            if structure_url:
                fmt = "pdb" if alternate_key == "pdbUrl" else "cif"
        if not structure_url:
            raise AlphafoldNotFoundError(f"AlphaFold record for '{normalized}' has no structure URL.")

        structure_text = safe_http_call(http_get_text, structure_url, timeout=self.settings.timeout_seconds)
        if not structure_text:
            raise AlphafoldNotFoundError(f"Could not download AlphaFold structure for '{normalized}'.")

        return AlphaFoldStructure(
            uniprot_accession=str(record.get("uniprotAccession") or normalized),
            entry_id=str(record.get("entryId") or ""),
            model_version=str(record.get("latestVersion") or record.get("modelCreatedDate") or ""),
            structure_format=fmt,
            structure_text=structure_text,
            mean_plddt=_to_float(record.get("globalMetricValue")),
            source_url=structure_url,
        )


def _to_float(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
