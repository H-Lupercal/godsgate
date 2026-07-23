from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import json
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from bioagent.config import FoldseekSettings
from bioagent.models import StructureHit, StructureSearchResult


_LOCAL_FORMAT_COLUMNS = ["query", "target", "fident", "evalue", "bits", "qcov", "tcov", "prob", "alntmscore", "theader"]
_REMOTE_POLL_INTERVAL_SECONDS = 5
_REMOTE_STATUS_TIMEOUT_SECONDS = 30


class FoldseekUnavailableError(RuntimeError):
    """Raised when Foldseek cannot run at all."""


class FoldseekPrerequisiteError(RuntimeError):
    """Raised when local search is selected but prerequisites are missing."""


class FoldseekRemoteError(RuntimeError):
    """Raised when a remote Foldseek search fails to submit, complete, or parse."""


@dataclass
class FoldseekController:
    settings: FoldseekSettings
    remote_only: bool = False

    def _local_db_present(self) -> bool:
        target = str(self.settings.target_database or "").strip()
        return bool(target) and Path(target).exists()

    def _local_binary_present(self) -> bool:
        return shutil.which(self.settings.foldseek_bin) is not None

    def _remote_mode(self) -> str:
        mode = str(self.settings.remote_mode or "fallback").strip().lower()
        return mode if mode in {"never", "fallback", "always"} else "fallback"

    def _remote_allowed(self) -> bool:
        return self.remote_only or self._remote_mode() != "never"

    def available(self) -> bool:
        if not self.settings.enabled:
            return False
        local_ok = self._local_binary_present() and self._local_db_present()
        return bool(local_ok or self._remote_allowed())

    def _should_use_remote(self) -> bool:
        if self.remote_only:
            return True
        mode = self._remote_mode()
        if mode == "never":
            return False
        if mode == "always":
            return True
        return not (self._local_binary_present() and self._local_db_present())

    def search(self, structure_text: str, structure_format: str = "cif", query_id: str = "query") -> StructureSearchResult:
        if not self.settings.enabled:
            raise FoldseekUnavailableError("Foldseek is disabled.")
        if not str(structure_text or "").strip():
            raise FoldseekPrerequisiteError("No query structure provided.")

        remote = self._should_use_remote()
        if not remote:
            if not self._local_binary_present():
                raise FoldseekUnavailableError("Foldseek binary not found in PATH.")
            if not self._local_db_present():
                raise FoldseekPrerequisiteError(f"No local Foldseek database at '{self.settings.target_database}'.")
            return self._local_search(structure_text, structure_format, query_id)

        if not self._remote_allowed():
            raise FoldseekUnavailableError("Foldseek remote search is disabled and no local database is available.")
        return self._remote_search(structure_text, structure_format, query_id)

    def _local_search(self, structure_text: str, structure_format: str, query_id: str) -> StructureSearchResult:
        ext = "pdb" if str(structure_format).lower() == "pdb" else "cif"
        with tempfile.TemporaryDirectory(prefix="bioagent-foldseek-") as tempdir:
            root = Path(tempdir)
            query_path = root / f"query.{ext}"
            out_path = root / "result.m8"
            tmp_path = root / "tmp"
            query_path.write_text(structure_text, encoding="utf-8")
            command = [
                self.settings.foldseek_bin,
                "easy-search",
                str(query_path),
                self.settings.target_database,
                str(out_path),
                str(tmp_path),
                "--format-output",
                ",".join(_LOCAL_FORMAT_COLUMNS),
                "-e",
                str(self.settings.evalue_threshold),
                "--max-seqs",
                str(self.settings.max_target_seqs),
            ]
            subprocess.run(command, check=True, capture_output=True, text=True, timeout=self.settings.timeout_seconds)
            hits = self._parse_local_results(out_path.read_text(encoding="utf-8")) if out_path.exists() else []
            return StructureSearchResult(
                query_id=query_id,
                source_program="foldseek",
                backend="local",
                database=Path(self.settings.target_database).name,
                hits=hits,
            )

    def _parse_local_results(self, text: str) -> list[StructureHit]:
        idx = {name: index for index, name in enumerate(_LOCAL_FORMAT_COLUMNS)}
        hits: list[StructureHit] = []

        def row_value(cols: list[str], name: str) -> str | None:
            index = idx.get(name)
            if index is None or index >= len(cols):
                return None
            return cols[index]

        for line in str(text or "").splitlines():
            if not line.strip():
                continue
            cols = line.split("\t")
            target = row_value(cols, "target") or ""
            if not target:
                continue
            hits.append(
                StructureHit(
                    target=target,
                    target_description=row_value(cols, "theader") or "",
                    tm_score=_to_float(row_value(cols, "alntmscore")),
                    evalue=_to_float(row_value(cols, "evalue")),
                    probability=_to_float(row_value(cols, "prob")),
                    seq_identity=_to_float(row_value(cols, "fident")),
                    query_coverage=_to_float(row_value(cols, "qcov")),
                    target_coverage=_to_float(row_value(cols, "tcov")),
                    source="foldseek_local",
                )
            )
        return hits

    def _remote_search(self, structure_text: str, structure_format: str, query_id: str) -> StructureSearchResult:
        base = self.settings.remote_url.rstrip("/")
        ext = "pdb" if str(structure_format).lower() == "pdb" else "cif"
        content_type = "chemical/x-pdb" if ext == "pdb" else "chemical/x-cif"
        boundary = uuid.uuid4().hex
        parts = [
            f"--{boundary}",
            f'Content-Disposition: form-data; name="q"; filename="{query_id}.{ext}"',
            f"Content-Type: {content_type}",
            "",
            structure_text,
            f"--{boundary}",
            'Content-Disposition: form-data; name="mode"',
            "",
            "3diaa",
        ]
        for database in list(self.settings.remote_databases or []):
            parts.extend(
                [
                    f"--{boundary}",
                    'Content-Disposition: form-data; name="database[]"',
                    "",
                    str(database),
                ]
            )
        parts.append(f"--{boundary}--")
        parts.append("")
        body = "\r\n".join(parts).encode("utf-8")

        try:
            request = urllib.request.Request(
                f"{base}/api/ticket",
                data=body,
                headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=self.settings.remote_timeout_seconds) as response:
                ticket = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, ValueError, json.JSONDecodeError) as exc:
            raise FoldseekRemoteError(f"Foldseek remote submission failed: {exc}") from exc

        ticket_id = str(dict(ticket or {}).get("id") or "")
        if not ticket_id:
            raise FoldseekRemoteError("Foldseek remote submission returned no ticket id.")

        status = str(dict(ticket or {}).get("status") or "")
        deadline = time.monotonic() + self.settings.remote_timeout_seconds
        while status not in {"COMPLETE", "ERROR"} and time.monotonic() < deadline:
            time.sleep(_REMOTE_POLL_INTERVAL_SECONDS)
            try:
                with urllib.request.urlopen(
                    f"{base}/api/ticket/{urllib.parse.quote(ticket_id)}",
                    timeout=_REMOTE_STATUS_TIMEOUT_SECONDS,
                ) as response:
                    status_payload = json.loads(response.read().decode("utf-8"))
                    status = str(dict(status_payload or {}).get("status") or "")
            except (urllib.error.URLError, TimeoutError, ValueError, json.JSONDecodeError):
                continue

        if status != "COMPLETE":
            raise FoldseekRemoteError(f"Foldseek remote search did not complete (status={status}).")

        try:
            with urllib.request.urlopen(
                f"{base}/api/result/{urllib.parse.quote(ticket_id)}/0",
                timeout=self.settings.remote_timeout_seconds,
            ) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, ValueError, json.JSONDecodeError) as exc:
            raise FoldseekRemoteError(f"Foldseek remote result fetch failed: {exc}") from exc

        return StructureSearchResult(
            query_id=query_id,
            source_program="foldseek",
            backend="remote",
            database=",".join(self.settings.remote_databases),
            hits=self._parse_remote_results(payload),
        )

    def _parse_remote_results(self, payload: object) -> list[StructureHit]:
        results = payload.get("results", []) if isinstance(payload, dict) else []
        hits: list[StructureHit] = []
        for block in results:
            if not isinstance(block, dict):
                continue
            for raw_alignment in list(block.get("alignments", []) or []):
                alignments = raw_alignment if isinstance(raw_alignment, list) else [raw_alignment]
                for alignment in alignments:
                    if not isinstance(alignment, dict):
                        continue
                    target = (
                        alignment.get("target")
                        or alignment.get("targetId")
                        or alignment.get("targetname")
                        or ""
                    )
                    if not target:
                        continue
                    hits.append(
                        StructureHit(
                            target=str(target),
                            target_description=str(
                                alignment.get("targetHeader")
                                or alignment.get("theader")
                                or alignment.get("description")
                                or ""
                            ),
                            tm_score=_first_float(alignment.get("alntmscore"), alignment.get("tmscore")),
                            evalue=_first_float(alignment.get("eval"), alignment.get("evalue")),
                            probability=_to_float(alignment.get("prob")),
                            seq_identity=_first_float(alignment.get("fident"), alignment.get("seqId")),
                            query_coverage=_to_float(alignment.get("qcov")),
                            target_coverage=_to_float(alignment.get("tcov")),
                            source="foldseek_remote",
                        )
                    )
                    if len(hits) >= int(self.settings.max_target_seqs):
                        return hits
        return hits


def _first_float(*values: object) -> float | None:
    for value in values:
        converted = _to_float(value)
        if converted is not None:
            return converted
    return None


def _to_float(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
