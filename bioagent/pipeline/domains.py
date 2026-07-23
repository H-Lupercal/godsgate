from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess
import tempfile

from bioagent.config import DomainSettings
from bioagent.models import BlastHit, DomainAnnotation, SequenceRecord
from bioagent.integrations.galaxy_tool_executor import GalaxyToolExecutor


KEYWORD_DOMAINS = {
    "kinase": "Protein kinase domain",
    "helicase": "Helicase core domain",
    "transporter": "Membrane transporter domain",
    "atpase": "ATPase domain",
    "zinc": "Zinc-binding domain",
    "homeobox": "Homeobox DNA-binding domain",
    "wd40": "WD40 repeat domain",
    "ankyrin": "Ankyrin repeat domain",
}


class DomainPrerequisiteError(RuntimeError):
    """Raised when real domain annotation is required but prerequisites are missing."""


@dataclass
class DomainAnnotator:
    settings: DomainSettings
    executor: GalaxyToolExecutor | None = None

    def annotate(self, record: SequenceRecord, hits: list[BlastHit]) -> list[DomainAnnotation]:
        if not self.settings.enabled:
            return []
        if self.executor is not None:
            fasta = f">{record.identifier or 'query'}\n{record.sequence}\n"
            output = self.executor.execute(
                "interproscan",
                {"sequence": fasta},
            )["domains"]
            domains = self._parse_interpro_tsv(output)
            if domains:
                return domains
            if not self.settings.heuristic_fallback:
                raise DomainPrerequisiteError(
                    "Hosted InterProScan completed but returned no Pfam domains."
                )
            return self._heuristic_domains(hits)
        if shutil.which(self.settings.hmmscan_bin) and Path(self.settings.pfam_database).exists():
            hmmer_hits = self._run_hmmscan(record.sequence)
            if hmmer_hits:
                return hmmer_hits
        if not self.settings.heuristic_fallback:
            raise DomainPrerequisiteError(
                f"Pfam domain annotation requires hmmscan and {self.settings.pfam_database}, but the local assets are not ready."
            )
        return self._heuristic_domains(hits)

    def _run_hmmscan(self, sequence: str) -> list[DomainAnnotation]:
        with tempfile.TemporaryDirectory(prefix="bioagent-hmmer-") as tempdir:
            fasta_path = Path(tempdir) / "query.fasta"
            domtbl_path = Path(tempdir) / "domains.domtbl"
            fasta_path.write_text(">query\n" + sequence + "\n", encoding="utf-8")
            command = [
                self.settings.hmmscan_bin,
                "--domtblout",
                str(domtbl_path),
                self.settings.pfam_database,
                str(fasta_path),
            ]
            subprocess.run(command, check=True, capture_output=True, text=True)
            if not domtbl_path.exists():
                return []
            return self._parse_domtbl(domtbl_path.read_text(encoding="utf-8"))

    def _parse_domtbl(self, raw_output: str) -> list[DomainAnnotation]:
        domains: list[DomainAnnotation] = []
        for line in raw_output.splitlines():
            if not line.strip() or line.startswith("#"):
                continue
            columns = line.split()
            if len(columns) < 22:
                continue
            domains.append(
                DomainAnnotation(
                    name=columns[0],
                    accession=None if columns[1] == "-" else columns[1],
                    description=" ".join(columns[22:]),
                    start=int(columns[17]),
                    end=int(columns[18]),
                    evidence="hmmscan",
                )
            )
        return domains

    def _parse_interpro_tsv(self, raw_output: str) -> list[DomainAnnotation]:
        domains: list[DomainAnnotation] = []
        for line in str(raw_output or "").splitlines():
            if not line.strip() or line.startswith("#"):
                continue
            columns = line.split("\t")
            if len(columns) < 8 or columns[3].strip().lower() != "pfam":
                continue
            try:
                start = int(columns[6])
                end = int(columns[7])
            except ValueError:
                continue
            domains.append(
                DomainAnnotation(
                    name=columns[5].strip() or columns[4].strip(),
                    accession=columns[4].strip() or None,
                    description=columns[12].strip() if len(columns) > 12 else columns[5].strip(),
                    start=start,
                    end=end,
                    evidence="Galaxy InterProScan/Pfam",
                )
            )
        return domains

    def _heuristic_domains(self, hits: list[BlastHit]) -> list[DomainAnnotation]:
        annotations: list[DomainAnnotation] = []
        seen: set[str] = set()
        for hit in hits[:10]:
            lowered = hit.description.lower()
            for keyword, description in KEYWORD_DOMAINS.items():
                if keyword in lowered and keyword not in seen:
                    seen.add(keyword)
                    annotations.append(
                        DomainAnnotation(
                            name=keyword,
                            accession=None,
                            description=description,
                            evidence="keyword-heuristic",
                        )
                    )
        return annotations
