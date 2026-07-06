from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess
import tempfile

from bioagent.config import ProfileHmmSettings
from bioagent.models import ProfileHmmHit, ProfileHmmResult


class ProfileHmmUnavailableError(RuntimeError):
    """Raised when HMMER profile tools are unavailable or disabled."""


@dataclass
class ProfileHmmController:
    settings: ProfileHmmSettings

    def available(self) -> bool:
        return bool(
            self.settings.enabled
            and shutil.which(self.settings.hmmbuild_bin)
            and shutil.which(self.settings.hmmsearch_bin)
        )

    def build_and_search(
        self,
        alignment_fasta: str,
        sequences_fasta: str | None = None,
        profile_name: str = "custom",
    ) -> ProfileHmmResult:
        if not self.available():
            raise ProfileHmmUnavailableError("hmmbuild/hmmsearch not found in PATH.")

        with tempfile.TemporaryDirectory(prefix="bioagent-hmmprofile-") as tempdir:
            root = Path(tempdir)
            alignment_path = root / "aln.fasta"
            hmm_path = root / "profile.hmm"
            alignment_path.write_text(alignment_fasta, encoding="utf-8")
            n_sequences = _count_fasta_records(alignment_fasta)

            subprocess.run(
                [self.settings.hmmbuild_bin, "-n", profile_name, str(hmm_path), str(alignment_path)],
                check=True,
                capture_output=True,
                text=True,
                timeout=self.settings.timeout_seconds,
            )

            if sequences_fasta is None:
                return ProfileHmmResult(
                    profile_name=profile_name,
                    n_sequences_in_alignment=n_sequences,
                    hmm_path=None,
                    searched=False,
                    hits=[],
                )

            targets_path = root / "targets.fasta"
            tblout_path = root / "hits.tblout"
            targets_path.write_text(sequences_fasta, encoding="utf-8")
            subprocess.run(
                [
                    self.settings.hmmsearch_bin,
                    "--tblout",
                    str(tblout_path),
                    "-E",
                    str(self.settings.evalue_threshold),
                    str(hmm_path),
                    str(targets_path),
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=self.settings.timeout_seconds,
            )
            return ProfileHmmResult(
                profile_name=profile_name,
                n_sequences_in_alignment=n_sequences,
                hmm_path=None,
                searched=True,
                hits=parse_tblout(tblout_path),
            )


def parse_tblout(path: Path) -> list[ProfileHmmHit]:
    hits: list[ProfileHmmHit] = []
    if not path.is_file():
        return hits
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        columns = stripped.split()
        if len(columns) < 18:
            continue
        hits.append(
            ProfileHmmHit(
                target_name=columns[0],
                accession=None if columns[1] == "-" else columns[1],
                evalue=float(columns[4]),
                score=float(columns[5]),
                description=" ".join(columns[18:]),
            )
        )
    return hits


def _count_fasta_records(text: str) -> int:
    return sum(1 for line in str(text or "").splitlines() if line.startswith(">"))
