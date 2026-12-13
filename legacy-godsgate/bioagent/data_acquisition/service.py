from __future__ import annotations

from pathlib import Path
from typing import Any
import csv
import gzip
import hashlib
import ipaddress
import json
import re
import shutil
import socket
import urllib.parse
import urllib.request

from bioagent.config import Settings
from bioagent.data_acquisition.models import DatasetCandidate, StagedDatasetContract
from bioagent.models import SourceRecord
from bioagent.research.source_quality import source_evidence_quality
from bioagent.utils import http_get_json, safe_http_call, slugify


URL_PATTERN = re.compile(r"\b(?:https?|file)://[^\s)>\"]+")
ACCESSION_PATTERN = re.compile(r"\b(?:GSE\d+|SRR\d+|ERR\d+|DRR\d+|PRJNA\d+|ERP\d+|E-MTAB-\d+|E-GEOD-\d+)\b", re.IGNORECASE)
SUPPORTED_EXTENSIONS = {
    ".csv",
    ".tsv",
    ".txt",
    ".tabular",
    ".mtx",
    ".h5",
    ".h5ad",
    ".fa",
    ".fasta",
    ".fna",
    ".fastq",
    ".fq",
    ".bam",
    ".vcf",
    ".kraken",
    ".bracken",
    ".png",
    ".jpg",
    ".jpeg",
    ".tif",
    ".tiff",
}
SUPPORTED_GZIP_INNER_EXTENSIONS = {
    ".csv",
    ".tsv",
    ".txt",
    ".tabular",
    ".mtx",
}


class DataAcquisitionError(RuntimeError):
    pass


def _validate_public_http_url(url: str, resolver: Any = socket.getaddrinfo) -> None:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise DataAcquisitionError("public data URL must use http or https")
    host = parsed.hostname
    if not host:
        raise DataAcquisitionError("public data URL must include a hostname")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        literal_addresses = [ipaddress.ip_address(host)]
    except ValueError:
        try:
            resolved = resolver(host, port, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise DataAcquisitionError(f"public data URL hostname could not be resolved: {host}") from exc
        literal_addresses = []
        for result in resolved:
            sockaddr = result[4]
            if not sockaddr:
                continue
            try:
                literal_addresses.append(ipaddress.ip_address(sockaddr[0]))
            except ValueError as exc:
                raise DataAcquisitionError(f"public data URL resolved to an invalid address: {host}") from exc
        if not literal_addresses:
            raise DataAcquisitionError(f"public data URL hostname did not resolve: {host}")
    for address in literal_addresses:
        if not address.is_global:
            raise DataAcquisitionError(f"public data URL resolves to a non-public address: {address}")


class _PublicOnlyRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> urllib.request.Request | None:
        _validate_public_http_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def candidate_from_source_record(source: SourceRecord) -> DatasetCandidate | None:
    if source_evidence_quality(source) != "resolved":
        return None
    metadata = dict(source.metadata or {})
    accession = metadata.get("accession") or (source.accessions[0] if source.accessions else None)
    source_name = str(source.database_name or source.provider or "database").lower().replace(" ", "_")
    return DatasetCandidate(
        candidate_id=_candidate_id(source_name, source.title, source.url),
        source=source_name,
        title=source.title,
        data_class=_data_class_for_source(source),
        confidence=float(metadata.get("trust_score", source.trust_score or 0.75) or 0.75),
        analysis_subtypes=_analysis_subtypes_for_data_class(_data_class_for_source(source)),
        accession=None if accession is None else str(accession),
        source_url=source.url,
        file_hints=[dict(item) for item in list(metadata.get("file_hints", []) or []) if isinstance(item, dict)],
        license_or_access=str(metadata.get("license_or_access", "public")),
        metadata={"source_id": source.source_id, "provider": source.provider, **metadata},
    )


class PublicDatasetAcquisitionService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._candidate_cache: dict[str, DatasetCandidate] = {}

    def discover(
        self,
        topic: str,
        analysis_subtype: str | None = None,
        runtime_options: dict[str, object] | None = None,
    ) -> list[DatasetCandidate]:
        options = dict(runtime_options or {})
        input_origin = str(options.get("_input_origin") or "trusted_local")
        candidates: list[DatasetCandidate] = []
        for url in _dedupe([*_urls_from_options(options), *URL_PATTERN.findall(topic)]):
            candidates.append(self._candidate_from_url(url, analysis_subtype, input_origin=input_origin))
        for accession in _dedupe([*_accessions_from_options(options), *ACCESSION_PATTERN.findall(topic)]):
            candidates.append(self._candidate_from_accession(accession, analysis_subtype))
        if not candidates:
            candidates.extend(self._search_archive_candidates(topic, analysis_subtype))

        filtered = [
            candidate
            for candidate in candidates
            if candidate.confidence >= float(self.settings.dataset_acquisition.minimum_candidate_confidence)
            and (analysis_subtype is None or analysis_subtype in candidate.analysis_subtypes or candidate.data_class in {"raw_reads", "generic_file"})
        ]
        filtered.sort(key=lambda item: (-item.confidence, item.source, item.title))
        limited = filtered[: int(self.settings.dataset_acquisition.max_candidates)]
        for candidate in limited:
            self._candidate_cache[candidate.candidate_id] = candidate
            cache_dir = Path(self.settings.dataset_acquisition.cache_dir)
            _write_json(cache_dir / f"{candidate.candidate_id}.json", candidate.to_dict())
        return limited

    def stage(self, candidate_id: str, analysis_subtype: str, output_dir: str | Path) -> StagedDatasetContract:
        candidate = self._candidate_cache.get(candidate_id)
        if candidate is None:
            candidate = self._load_candidate_from_cache(candidate_id)
        if candidate is None:
            raise DataAcquisitionError(f"Unknown public dataset candidate '{candidate_id}'.")
        return self._stage_candidate(candidate, analysis_subtype, Path(output_dir))

    def resolve_pipeline_inputs(
        self,
        topic: str,
        analysis_subtype: str,
        runtime_options: dict[str, object] | None,
        output_dir: str | Path,
    ) -> dict[str, Any]:
        root = Path(output_dir)
        acquisition_dir = root / "data_acquisition"
        acquisition_dir.mkdir(parents=True, exist_ok=True)
        options = dict(runtime_options or {})
        candidates = self.discover(topic, analysis_subtype=analysis_subtype, runtime_options=options)
        _write_json(acquisition_dir / "candidates.json", [candidate.to_dict() for candidate in candidates])
        failures: list[str] = []
        for candidate in candidates:
            try:
                staged = self._stage_candidate(candidate, analysis_subtype, acquisition_dir)
            except DataAcquisitionError as exc:
                failures.append(f"{candidate.candidate_id}: {exc}")
                continue
            _write_json(acquisition_dir / "selected_candidate.json", candidate.to_dict())
            _write_json(acquisition_dir / "staged_contract.json", staged.to_dict())
            _write_json(acquisition_dir / "downloads.json", staged.downloads)
            updated = self._runtime_options_from_stage(options, staged)
            updated["data_acquisition"] = {
                "selected_candidate": candidate.to_dict(),
                "staged_contract": staged.to_dict(),
                "artifact_dir": str(acquisition_dir),
            }
            return {
                "ok": True,
                "runtime_options": updated,
                "candidate_count": len(candidates),
                "staged_contract": staged.to_dict(),
                "artifact_dir": str(acquisition_dir),
            }
        _write_json(acquisition_dir / "selected_candidate.json", {})
        _write_json(acquisition_dir / "staged_contract.json", {})
        _write_json(acquisition_dir / "downloads.json", [])
        return {
            "ok": False,
            "candidate_count": len(candidates),
            "artifact_dir": str(acquisition_dir),
            "blocking_issues": ["blocked_missing_public_data"],
            "required_prerequisites": [
                "No discovered public dataset could be staged into the required Galaxy input contract.",
                *failures,
            ],
        }

    def _stage_candidate(self, candidate: DatasetCandidate, analysis_subtype: str, output_dir: Path) -> StagedDatasetContract:
        if not candidate.file_hints:
            raise DataAcquisitionError("candidate has no downloadable file hints")
        files_dir = output_dir / "files"
        files_dir.mkdir(parents=True, exist_ok=True)
        input_files: dict[str, str] = {}
        downloads: list[dict[str, Any]] = []
        for hint in candidate.file_hints:
            url = str(hint.get("url") or "").strip()
            if not url:
                continue
            role = str(hint.get("role") or _role_from_filename(url, analysis_subtype)).strip()
            if not role:
                continue
            staged_path, download = self._download_hint(
                url,
                files_dir,
                role,
                input_origin=str(candidate.metadata.get("input_origin") or "trusted_local"),
            )
            input_files[role] = str(staged_path)
            downloads.append(download)

        if analysis_subtype in {"bulk_rnaseq_count_matrix", "singlecell_count_matrix"}:
            if "count_matrix" not in input_files:
                raise DataAcquisitionError("staged files did not include a count matrix")
            if analysis_subtype == "bulk_rnaseq_count_matrix":
                _validate_raw_integer_count_matrix(Path(input_files["count_matrix"]))
            if "sample_sheet" not in input_files:
                sample_sheet = files_dir / "sample_sheet.tsv"
                _infer_sample_sheet(Path(input_files["count_matrix"]), sample_sheet)
                input_files["sample_sheet"] = str(sample_sheet)
                downloads.append(
                    {
                        "role": "sample_sheet",
                        "url": "inferred_from_count_matrix",
                        "path": str(sample_sheet),
                        "size_bytes": sample_sheet.stat().st_size,
                        "sha256": _sha256(sample_sheet),
                        "generated": True,
                    }
                )
        required_roles = _required_roles(analysis_subtype)
        missing = [role for role in required_roles if role not in input_files]
        if missing:
            raise DataAcquisitionError(f"staged files missing required roles: {', '.join(missing)}")
        return StagedDatasetContract(
            analysis_subtype=analysis_subtype,
            input_files=input_files,
            source_candidate=candidate,
            provenance={
                "source": candidate.source,
                "accession": candidate.accession,
                "source_url": candidate.source_url,
                "license_or_access": candidate.license_or_access,
            },
            downloads=downloads,
        )

    def _download_hint(
        self,
        url: str,
        files_dir: Path,
        role: str,
        input_origin: str = "trusted_local",
    ) -> tuple[Path, dict[str, Any]]:
        parsed = urllib.parse.urlparse(url)
        source_name = Path(urllib.parse.unquote(parsed.path)).name or f"{role}.dat"
        suffix = _source_extension(source_name)
        compressed = suffix.endswith(".gz")
        if compressed:
            inner_suffix = Path(source_name.removesuffix(".gz")).suffix.lower()
            if inner_suffix not in SUPPORTED_GZIP_INNER_EXTENSIONS:
                raise DataAcquisitionError(f"unsupported compressed public data file extension '{suffix}'")
        elif suffix and suffix not in SUPPORTED_EXTENSIONS:
            raise DataAcquisitionError(f"unsupported public data file extension '{suffix}'")
        destination = _unique_path(files_dir / source_name)
        max_bytes = int(self.settings.dataset_acquisition.max_download_bytes)
        if parsed.scheme == "file":
            if input_origin == "web_api":
                raise DataAcquisitionError("file URLs are not allowed for web API input")
            source_path = Path(urllib.request.url2pathname(parsed.path))
            if not source_path.is_file():
                raise DataAcquisitionError(f"local file URL does not exist: {url}")
            if source_path.stat().st_size > max_bytes:
                raise DataAcquisitionError(f"file exceeds max_download_bytes: {url}")
            shutil.copyfile(source_path, destination)
        elif parsed.scheme in {"http", "https"} and self.settings.dataset_acquisition.allow_direct_url_downloads:
            self._download_http(url, destination, max_bytes)
        else:
            raise DataAcquisitionError(f"unsupported or disabled public data URL: {url}")
        compressed_destination = destination
        if compressed:
            destination = _unique_path(compressed_destination.with_suffix(""))
            _decompress_gzip(compressed_destination, destination, max_bytes)
        return destination, {
            "role": role,
            "url": url,
            "path": str(destination),
            "size_bytes": destination.stat().st_size,
            "sha256": _sha256(destination),
            "generated": False,
            "decompressed": compressed,
            **(
                {
                    "compressed_path": str(compressed_destination),
                    "compressed_size_bytes": compressed_destination.stat().st_size,
                    "compressed_sha256": _sha256(compressed_destination),
                }
                if compressed
                else {}
            ),
        }

    def _download_http(self, url: str, destination: Path, max_bytes: int) -> None:
        _validate_public_http_url(url)
        request = urllib.request.Request(url, headers={"User-Agent": "godsgate-public-data-acquisition/1.0"})
        opener = urllib.request.build_opener(_PublicOnlyRedirectHandler())
        with opener.open(request, timeout=int(self.settings.retrieval.timeout_seconds)) as response:
            total = 0
            with destination.open("wb") as handle:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_bytes:
                        raise DataAcquisitionError(f"download exceeds max_download_bytes: {url}")
                    handle.write(chunk)

    def _candidate_from_url(
        self,
        url: str,
        analysis_subtype: str | None,
        input_origin: str = "trusted_local",
    ) -> DatasetCandidate:
        role = _role_from_filename(url, analysis_subtype or "")
        data_class = _data_class_from_role(role)
        subtypes = _analysis_subtypes_for_data_class(data_class)
        if analysis_subtype and analysis_subtype not in subtypes:
            subtypes.append(analysis_subtype)
        title = Path(urllib.parse.urlparse(url).path).name or url
        return DatasetCandidate(
            candidate_id=_candidate_id("direct_url", title, url),
            source="direct_url",
            title=title,
            data_class=data_class,
            confidence=0.95,
            analysis_subtypes=subtypes,
            source_url=url,
            file_hints=[{"url": url, "role": role or "input"}],
            metadata={"discovery_method": "runtime_or_topic_url", "input_origin": input_origin},
        )

    def _candidate_from_accession(self, accession: str, analysis_subtype: str | None) -> DatasetCandidate:
        normalized = accession.upper()
        if normalized.startswith("GSE"):
            return DatasetCandidate(
                candidate_id=_candidate_id("geo", normalized, normalized),
                source="geo",
                title=f"GEO dataset {normalized}",
                data_class="processed_matrix",
                confidence=0.78,
                analysis_subtypes=["bulk_rnaseq_count_matrix", "singlecell_count_matrix"],
                accession=normalized,
                source_url=f"https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc={normalized}",
                file_hints=self._geo_file_hints(normalized),
                metadata={"discovery_method": "accession_hint"},
            )
        if normalized.startswith(("SRR", "ERR", "DRR", "PRJNA", "ERP")):
            return DatasetCandidate(
                candidate_id=_candidate_id("ena_sra", normalized, normalized),
                source="ena_sra",
                title=f"ENA/SRA dataset {normalized}",
                data_class="raw_reads",
                confidence=0.78,
                analysis_subtypes=["generic_galaxy_workflow"],
                accession=normalized,
                source_url=f"https://www.ebi.ac.uk/ena/browser/view/{normalized}",
                file_hints=[],
                metadata={"discovery_method": "accession_hint"},
            )
        return DatasetCandidate(
            candidate_id=_candidate_id("biostudies", normalized, normalized),
            source="arrayexpress_biostudies",
            title=f"BioStudies dataset {normalized}",
            data_class="generic_file",
            confidence=0.76,
            analysis_subtypes=[analysis_subtype or "generic_galaxy_workflow"],
            accession=normalized,
            source_url=f"https://www.ebi.ac.uk/biostudies/arrayexpress/studies/{normalized}",
            file_hints=[],
            metadata={"discovery_method": "accession_hint"},
        )

    def _geo_file_hints(self, accession: str) -> list[dict[str, Any]]:
        prefix = accession[:-3] + "nnn" if len(accession) > 3 else accession
        listing_url = f"https://ftp.ncbi.nlm.nih.gov/geo/series/{prefix}/{accession}/suppl/"
        text = safe_http_call(lambda: urllib.request.urlopen(listing_url, timeout=int(self.settings.retrieval.timeout_seconds)).read().decode("utf-8", "replace"))
        if not text:
            return []
        hints: list[dict[str, Any]] = []
        for filename in re.findall(r'href="([^"]+)"', text):
            if filename.startswith("?") or filename.startswith("/"):
                continue
            url = urllib.parse.urljoin(listing_url, filename)
            role = _role_from_filename(filename, "bulk_rnaseq_count_matrix")
            if role in {"count_matrix", "sample_sheet"}:
                hints.append({"url": url, "role": role})
        return hints

    def _search_archive_candidates(self, topic: str, analysis_subtype: str | None) -> list[DatasetCandidate]:
        query = urllib.parse.urlencode({"db": "gds", "term": topic, "retmode": "json", "retmax": 3})
        payload = safe_http_call(http_get_json, f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?{query}", timeout=int(self.settings.retrieval.timeout_seconds))
        ids = list(((payload or {}).get("esearchresult") or {}).get("idlist", []) or []) if isinstance(payload, dict) else []
        candidates: list[DatasetCandidate] = []
        for item in ids:
            accession = f"GDS{item}"
            candidates.append(
                DatasetCandidate(
                    candidate_id=_candidate_id("geo_search", accession, item),
                    source="geo",
                    title=f"GEO search result {item}",
                    data_class="processed_matrix",
                    confidence=0.76,
                    analysis_subtypes=[analysis_subtype or "bulk_rnaseq_count_matrix"],
                    accession=accession,
                    source_url=f"https://www.ncbi.nlm.nih.gov/gds/?term={item}",
                    file_hints=[],
                    metadata={"discovery_method": "ncbi_gds_search"},
                )
            )
        return candidates

    def _runtime_options_from_stage(self, options: dict[str, object], staged: StagedDatasetContract) -> dict[str, object]:
        updated = dict(options)
        subtype = staged.analysis_subtype
        files = dict(staged.input_files)
        if subtype in {"bulk_rnaseq_count_matrix", "singlecell_count_matrix"}:
            updated["count_matrix_path"] = files["count_matrix"]
            updated["sample_sheet_path"] = files["sample_sheet"]
        elif subtype == "microbiology_taxonomy_table":
            updated["taxonomy_table_path"] = files["taxonomy_table"]
        elif subtype == "biodiversity_assembly_annotation":
            updated["assembly_fasta_path"] = files["assembly_fasta"]
        elif subtype == "imaging_segmentation":
            updated["image_input_path"] = files["image_input"]
        else:
            updated["galaxy_inputs"] = [f"{role}={path}" for role, path in files.items()]
        return updated

    def _load_candidate_from_cache(self, candidate_id: str) -> DatasetCandidate | None:
        cache_dir = Path(self.settings.dataset_acquisition.cache_dir)
        path = cache_dir / f"{candidate_id}.json"
        if not path.is_file():
            return None
        try:
            return DatasetCandidate.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, OSError, ValueError):
            return None


def _urls_from_options(options: dict[str, object]) -> list[str]:
    values = options.get("data_url") or options.get("data_urls") or []
    if isinstance(values, str):
        return [values]
    return [str(item) for item in list(values or []) if str(item).strip()]


def _accessions_from_options(options: dict[str, object]) -> list[str]:
    values = options.get("data_accession") or options.get("data_accessions") or []
    if isinstance(values, str):
        return [values]
    return [str(item) for item in list(values or []) if str(item).strip()]


def _candidate_id(*parts: object) -> str:
    digest = hashlib.sha1("|".join(str(part) for part in parts).encode("utf-8")).hexdigest()[:12]
    return f"dataset-{digest}"


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        normalized = str(value).strip()
        if not normalized or normalized in seen:
            continue
        result.append(normalized)
        seen.add(normalized)
    return result


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _source_extension(source_name: str) -> str:
    suffixes = [suffix.lower() for suffix in Path(source_name).suffixes]
    if not suffixes:
        return ""
    if suffixes[-1] == ".gz" and len(suffixes) >= 2:
        return "".join(suffixes[-2:])
    return suffixes[-1]


def _decompress_gzip(source: Path, destination: Path, max_bytes: int) -> None:
    total = 0
    with gzip.open(source, "rb") as input_handle, destination.open("wb") as output_handle:
        while True:
            chunk = input_handle.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise DataAcquisitionError(f"decompressed file exceeds max_download_bytes: {source}")
            output_handle.write(chunk)


def _unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    stem = path.stem
    suffix = path.suffix
    for index in range(1, 1000):
        candidate = path.with_name(f"{stem}-{index}{suffix}")
        if not candidate.exists():
            return candidate
    return path.with_name(f"{stem}-{slugify(hashlib.sha1(str(path).encode('utf-8')).hexdigest()[:8])}{suffix}")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_header(path: Path) -> list[str]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        sample = handle.readline()
    delimiter = "\t" if sample.count("\t") >= sample.count(",") else ","
    return next(csv.reader([sample], delimiter=delimiter))


def _validate_raw_integer_count_matrix(path: Path, *, max_rows: int = 200) -> None:
    with path.open("r", encoding="utf-8", newline="") as handle:
        first_line = handle.readline()
        if not first_line:
            raise DataAcquisitionError("bulk RNA-seq input is not a raw integer count matrix: file is empty")
        delimiter = "\t" if first_line.count("\t") >= first_line.count(",") else ","
        header = next(csv.reader([first_line], delimiter=delimiter))
        sample_columns = [item.strip() for item in header[1:] if item.strip()]
        if len(sample_columns) < 2:
            raise DataAcquisitionError("bulk RNA-seq input is not a raw integer count matrix: fewer than two sample columns")
        checked_rows = 0
        reader = csv.reader(handle, delimiter=delimiter)
        for row in reader:
            if not row or not any(cell.strip() for cell in row):
                continue
            checked_rows += 1
            values = row[1 : len(sample_columns) + 1]
            if len(values) < len(sample_columns):
                raise DataAcquisitionError("bulk RNA-seq input is not a raw integer count matrix: row has missing sample values")
            for value in values:
                normalized = value.strip()
                if not re.fullmatch(r"\d+", normalized):
                    raise DataAcquisitionError("bulk RNA-seq input is not a raw integer count matrix: values must be non-negative integers")
            if checked_rows >= max_rows:
                break
        if checked_rows == 0:
            raise DataAcquisitionError("bulk RNA-seq input is not a raw integer count matrix: no data rows found")


def _infer_sample_sheet(count_matrix: Path, destination: Path) -> None:
    header = _read_header(count_matrix)
    sample_ids = [item.strip() for item in header[1:] if item.strip()]
    if len(sample_ids) < 2:
        raise DataAcquisitionError("cannot infer sample sheet from fewer than two sample columns")
    rows = [("sample_id", "condition")]
    for sample_id in sample_ids:
        rows.append((sample_id, _infer_condition(sample_id)))
    conditions = {condition for _, condition in rows[1:]}
    if len(conditions) < 2 and len(rows) > 2:
        half = len(sample_ids) // 2
        rows = [("sample_id", "condition")]
        for index, sample_id in enumerate(sample_ids):
            rows.append((sample_id, "condition_a" if index < half else "condition_b"))
    destination.write_text("\n".join("\t".join(row) for row in rows) + "\n", encoding="utf-8")


def _infer_condition(sample_id: str) -> str:
    normalized = re.sub(r"[_\-.]?(rep|replicate)?\d+$", "", sample_id.strip(), flags=re.IGNORECASE)
    normalized = re.sub(r"[_\-.]+$", "", normalized)
    return normalized or sample_id


def _role_from_filename(value: str, analysis_subtype: str) -> str:
    name = Path(urllib.parse.urlparse(value).path).name.lower()
    suffix = Path(name).suffix.lower()
    if analysis_subtype in {"bulk_rnaseq_count_matrix", "singlecell_count_matrix"}:
        if any(token in name for token in ("sample", "metadata", "phenotype", "pheno", "design")):
            return "sample_sheet"
        return "count_matrix"
    if analysis_subtype == "microbiology_taxonomy_table" or any(token in name for token in ("taxonomy", "kraken", "bracken", "abundance")):
        return "taxonomy_table"
    if analysis_subtype == "biodiversity_assembly_annotation" or suffix in {".fa", ".fasta", ".fna"}:
        return "assembly_fasta"
    if analysis_subtype == "imaging_segmentation" or suffix in {".png", ".jpg", ".jpeg", ".tif", ".tiff"}:
        return "image_input"
    if suffix in {".fastq", ".fq"}:
        return "reads_1"
    if suffix == ".bam":
        return "alignment_bam"
    if suffix == ".vcf":
        return "variants_vcf"
    if suffix in {".csv", ".tsv", ".txt", ".tabular", ".mtx", ".h5", ".h5ad"}:
        return "count_matrix"
    return "input"


def _data_class_from_role(role: str) -> str:
    if role in {"count_matrix", "sample_sheet"}:
        return "processed_matrix"
    if role in {"reads_1", "reads_2"}:
        return "raw_reads"
    if role == "assembly_fasta":
        return "assembly"
    if role == "taxonomy_table":
        return "taxonomy_table"
    if role == "image_input":
        return "image"
    return "generic_file"


def _data_class_for_source(source: SourceRecord) -> str:
    database = str(source.database_name or "").lower()
    title = str(source.title or "").lower()
    if "geo" in database or "arrayexpress" in database or "expression" in title:
        return "processed_matrix"
    if "ena" in database or "sra" in title:
        return "raw_reads"
    return "generic_file"


def _analysis_subtypes_for_data_class(data_class: str) -> list[str]:
    return {
        "processed_matrix": ["bulk_rnaseq_count_matrix", "singlecell_count_matrix"],
        "raw_reads": ["generic_galaxy_workflow"],
        "assembly": ["biodiversity_assembly_annotation"],
        "taxonomy_table": ["microbiology_taxonomy_table"],
        "image": ["imaging_segmentation"],
    }.get(data_class, ["generic_galaxy_workflow"])


def _required_roles(analysis_subtype: str) -> list[str]:
    return {
        "bulk_rnaseq_count_matrix": ["count_matrix", "sample_sheet"],
        "singlecell_count_matrix": ["count_matrix", "sample_sheet"],
        "microbiology_taxonomy_table": ["taxonomy_table"],
        "biodiversity_assembly_annotation": ["assembly_fasta"],
        "imaging_segmentation": ["image_input"],
    }.get(analysis_subtype, [])
