from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Any
import urllib.error
import urllib.parse

from bioagent.config import AlphafoldSettings
from bioagent.integrations.model_service import ModelBlocker, ModelServiceRequestError
from bioagent.models import AlphaFoldStructure
from bioagent.utils import http_get_json, http_get_text


class AlphafoldUnavailableError(RuntimeError):
    """Raised when AlphaFold DB lookup is disabled."""


class AlphafoldNotFoundError(RuntimeError):
    """Raised when no AlphaFold model or structure exists for an accession."""


@dataclass(frozen=True)
class ParsedAlphafoldMetadata:
    record: dict[str, Any]
    structure_format: str
    structure_url: str
    mean_plddt: float | None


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
        try:
            payload = http_get_json(meta_url, timeout=self.settings.timeout_seconds)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise AlphafoldNotFoundError(
                    f"No AlphaFold model for accession '{normalized}'."
                ) from exc
            blocker = (
                ModelBlocker.RESPONSE_SCHEMA_CHANGED
                if 400 <= exc.code < 500
                else ModelBlocker.PROVIDER_UNAVAILABLE
            )
            raise ModelServiceRequestError(
                f"AlphaFold DB metadata request failed with HTTP {exc.code}.",
                status=exc.code,
                blocker=blocker.value,
            ) from exc
        except Exception as exc:
            raise ModelServiceRequestError(
                f"AlphaFold DB metadata request failed: {exc}",
                blocker=ModelBlocker.PROVIDER_UNAVAILABLE.value,
            ) from exc

        parsed = parse_alphafold_metadata(
            payload,
            normalized,
            self.settings.structure_format,
        )
        try:
            structure_text = http_get_text(
                parsed.structure_url,
                timeout=self.settings.timeout_seconds,
            )
        except Exception as exc:
            raise ModelServiceRequestError(
                f"AlphaFold DB coordinate download failed: {exc}",
                blocker=ModelBlocker.PROVIDER_UNAVAILABLE.value,
            ) from exc
        validate_structure_text(structure_text, parsed.structure_format)
        record = parsed.record

        return AlphaFoldStructure(
            uniprot_accession=str(record.get("uniprotAccession") or normalized),
            entry_id=str(record.get("entryId") or ""),
            model_version=str(record.get("latestVersion") or record.get("modelCreatedDate") or ""),
            structure_format=parsed.structure_format,
            structure_text=structure_text,
            mean_plddt=parsed.mean_plddt,
            source_url=parsed.structure_url,
            model_created_date=str(record.get("modelCreatedDate") or ""),
        )


def parse_alphafold_metadata(
    payload: object,
    accession: str,
    preferred_format: str,
) -> ParsedAlphafoldMetadata:
    if isinstance(payload, list) and not payload:
        raise AlphafoldNotFoundError(f"No AlphaFold model for accession '{accession}'.")
    if not isinstance(payload, list) or not isinstance(payload[0], dict):
        raise ModelServiceRequestError(
            "AlphaFold DB metadata response was not a non-empty object list.",
            blocker=ModelBlocker.RESPONSE_SCHEMA_CHANGED.value,
        )
    record = dict(payload[0])
    if not str(record.get("entryId") or "").strip():
        raise ModelServiceRequestError(
            "AlphaFold DB metadata did not include entryId.",
            blocker=ModelBlocker.RESPONSE_SCHEMA_CHANGED.value,
        )
    if not str(record.get("latestVersion") or "").strip():
        raise ModelServiceRequestError(
            "AlphaFold DB metadata did not include latestVersion.",
            blocker=ModelBlocker.RESPONSE_SCHEMA_CHANGED.value,
        )

    confidence = _validated_confidence(record.get("globalMetricValue"))
    requested = str(preferred_format or "cif").strip().lower()
    if requested not in {"cif", "pdb"}:
        requested = "cif"
    candidates = (
        (("cif", "cifUrl"), ("pdb", "pdbUrl"))
        if requested == "cif"
        else (("pdb", "pdbUrl"), ("cif", "cifUrl"))
    )
    for structure_format, key in candidates:
        url = str(record.get(key) or "").strip()
        parsed_url = urllib.parse.urlparse(url)
        if url and parsed_url.scheme in {"http", "https"} and parsed_url.netloc:
            return ParsedAlphafoldMetadata(
                record=record,
                structure_format=structure_format,
                structure_url=url,
                mean_plddt=confidence,
            )
    raise ModelServiceRequestError(
        f"AlphaFold DB metadata for '{accession}' had no supported structure URL.",
        blocker=ModelBlocker.RESPONSE_SCHEMA_CHANGED.value,
    )


def validate_structure_text(text: str, structure_format: str) -> None:
    value = str(text or "")
    normalized_format = str(structure_format or "").strip().lower()
    lines = value.splitlines()
    if normalized_format in {"cif", "mmcif"}:
        valid = any(line.lstrip().startswith("data_") for line in lines) and any(
            line.lstrip().startswith("_atom_site.") for line in lines
        )
    elif normalized_format == "pdb":
        valid = any(re.match(r"^(ATOM  |HETATM)", line) for line in lines)
    else:
        valid = False
    if not valid:
        raise ModelServiceRequestError(
            f"AlphaFold DB returned invalid {normalized_format or 'structure'} coordinate text.",
            blocker=ModelBlocker.OUTPUT_INVALID.value,
        )


def _validated_confidence(value: object) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ModelServiceRequestError(
            "AlphaFold DB globalMetricValue was not numeric.",
            blocker=ModelBlocker.RESPONSE_SCHEMA_CHANGED.value,
        )
    try:
        confidence = float(value)
    except (TypeError, ValueError) as exc:
        raise ModelServiceRequestError(
            "AlphaFold DB globalMetricValue was not numeric.",
            blocker=ModelBlocker.RESPONSE_SCHEMA_CHANGED.value,
        ) from exc
    if not math.isfinite(confidence) or not 0 <= confidence <= 100:
        raise ModelServiceRequestError(
            "AlphaFold DB globalMetricValue was outside the finite [0, 100] range.",
            blocker=ModelBlocker.RESPONSE_SCHEMA_CHANGED.value,
        )
    return confidence
