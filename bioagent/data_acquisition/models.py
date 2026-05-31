from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class DatasetCandidate:
    candidate_id: str
    source: str
    title: str
    data_class: str
    confidence: float
    analysis_subtypes: list[str] = field(default_factory=list)
    accession: str | None = None
    organism: str | None = None
    source_url: str | None = None
    file_hints: list[dict[str, Any]] = field(default_factory=list)
    license_or_access: str = "public"
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "source": self.source,
            "title": self.title,
            "data_class": self.data_class,
            "confidence": self.confidence,
            "analysis_subtypes": list(self.analysis_subtypes),
            "accession": self.accession,
            "organism": self.organism,
            "source_url": self.source_url,
            "file_hints": list(self.file_hints),
            "license_or_access": self.license_or_access,
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "DatasetCandidate":
        return cls(
            candidate_id=str(raw.get("candidate_id", "")),
            source=str(raw.get("source", "")),
            title=str(raw.get("title", "")),
            data_class=str(raw.get("data_class", "")),
            confidence=float(raw.get("confidence", 0.0)),
            analysis_subtypes=[str(item) for item in list(raw.get("analysis_subtypes", []) or [])],
            accession=None if raw.get("accession") is None else str(raw.get("accession")),
            organism=None if raw.get("organism") is None else str(raw.get("organism")),
            source_url=None if raw.get("source_url") is None else str(raw.get("source_url")),
            file_hints=[dict(item) for item in list(raw.get("file_hints", []) or []) if isinstance(item, dict)],
            license_or_access=str(raw.get("license_or_access", "public")),
            metadata=dict(raw.get("metadata", {}) or {}),
        )


@dataclass
class StagedDatasetContract:
    analysis_subtype: str
    input_files: dict[str, str]
    source_candidate: DatasetCandidate
    provenance: dict[str, Any] = field(default_factory=dict)
    downloads: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "analysis_subtype": self.analysis_subtype,
            "input_files": dict(self.input_files),
            "source_candidate": self.source_candidate.to_dict(),
            "provenance": dict(self.provenance),
            "downloads": list(self.downloads),
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "StagedDatasetContract":
        return cls(
            analysis_subtype=str(raw.get("analysis_subtype", "")),
            input_files={str(key): str(value) for key, value in dict(raw.get("input_files", {}) or {}).items()},
            source_candidate=DatasetCandidate.from_dict(dict(raw.get("source_candidate", {}) or {})),
            provenance=dict(raw.get("provenance", {}) or {}),
            downloads=[dict(item) for item in list(raw.get("downloads", []) or []) if isinstance(item, dict)],
        )
