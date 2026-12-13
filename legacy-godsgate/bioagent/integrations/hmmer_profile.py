from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess
import tempfile

from bioagent.config import ProfileHmmSettings
from bioagent.models import ProfileHmmHit, ProfileHmmResult
from bioagent.integrations.galaxy_tool_executor import GalaxyToolExecutor


class ProfileHmmUnavailableError(RuntimeError):
    """Raised when HMMER profile tools are unavailable or disabled."""


@dataclass
class ProfileHmmController:
    settings: ProfileHmmSettings
    executor: GalaxyToolExecutor | None = None

    def available(self) -> bool:
        if self.executor is not None:
            return bool(self.settings.enabled)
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
        if self.executor is not None:
            if not self.settings.enabled:
                raise ProfileHmmUnavailableError("Profile HMM support is disabled.")
            profile = self.executor.execute(
                "hmmbuild",
                {"alignment": alignment_fasta},
                {"hmmname": profile_name},
            )["profile"]
            n_sequences = _count_fasta_records(alignment_fasta)
            if sequences_fasta is None:
                return ProfileHmmResult(
                    profile_name=profile_name,
                    n_sequences_in_alignment=n_sequences,
                    hmm_path=None,
                    searched=False,
                    hits=[],
                )
            table = self.executor.execute(
                "hmmsearch",
                {"profile": profile, "targets": sequences_fasta},
            )["table"]
            return ProfileHmmResult(
                profile_name=profile_name,
                n_sequences_in_alignment=n_sequences,
                hmm_path=None,
                searched=True,
                hits=parse_tblout_text(table),
            )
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
    if not path.is_file():
        return []
    return parse_tblout_text(path.read_text(encoding="utf-8", errors="replace"))


def parse_tblout_text(text: str) -> list[ProfileHmmHit]:
    hits: list[ProfileHmmHit] = []
    for line in str(text or "").splitlines():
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
