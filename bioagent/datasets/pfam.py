from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import gzip
import shutil
import subprocess
import urllib.request


class PfamDatasetError(RuntimeError):
    pass


@dataclass
class PfamDatasetResult:
    ok: bool
    pfam_hmm_path: str
    detail: str
    files: list[str]


def _pfam_press_files(pfam_hmm_path: Path) -> list[Path]:
    # hmmpress generates .h3f/.h3i/.h3m/.h3p
    suffixes = [".h3f", ".h3i", ".h3m", ".h3p"]
    return [pfam_hmm_path.with_suffix(pfam_hmm_path.suffix + suffix) for suffix in suffixes]


def pfam_status(pfam_hmm_path: str) -> PfamDatasetResult:
    target = Path(pfam_hmm_path)
    files: list[Path] = []
    if target.exists():
        files.append(target)
        files.extend([p for p in _pfam_press_files(target) if p.exists()])
        return PfamDatasetResult(
            ok=True,
            pfam_hmm_path=str(target),
            detail=f"Pfam-A HMM found at {target}.",
            files=[str(p) for p in files],
        )
    return PfamDatasetResult(
        ok=False,
        pfam_hmm_path=str(target),
        detail=f"Pfam-A HMM missing at {target}.",
        files=[],
    )


def _download(url: str, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(url) as response:
        destination.write_bytes(response.read())


def _gunzip(gz_path: Path, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(gz_path, "rb") as handle:
        output_path.write_bytes(handle.read())


def _maybe_hmmpress(pfam_hmm_path: Path, hmmpress_bin: str = "hmmpress") -> list[str]:
    if shutil.which(hmmpress_bin) is None:
        return [f"hmmpress not found ({hmmpress_bin}); skipped indexing."]
    command = [hmmpress_bin, str(pfam_hmm_path)]
    subprocess.run(command, check=True, capture_output=True, text=True)
    return [f"Ran hmmpress on {pfam_hmm_path}."]


def bootstrap_pfam(
    pfam_hmm_path: str,
    url: str = "https://ftp.ebi.ac.uk/pub/databases/Pfam/current_release/Pfam-A.hmm.gz",
    hmmpress: bool = True,
    hmmpress_bin: str = "hmmpress",
) -> PfamDatasetResult:
    target = Path(pfam_hmm_path)
    if target.exists():
        if hmmpress:
            press_files = _pfam_press_files(target)
            if not all(p.exists() for p in press_files):
                _maybe_hmmpress(target, hmmpress_bin=hmmpress_bin)
        return pfam_status(pfam_hmm_path)

    gz_path = target.with_suffix(target.suffix + ".gz")
    _download(url, gz_path)
    _gunzip(gz_path, target)
    try:
        gz_path.unlink(missing_ok=True)
    except TypeError:
        if gz_path.exists():
            gz_path.unlink()

    notes: list[str] = [f"Downloaded and extracted Pfam-A to {target}."]
    if hmmpress:
        notes.extend(_maybe_hmmpress(target, hmmpress_bin=hmmpress_bin))

    result = pfam_status(pfam_hmm_path)
    result.detail = " ".join(notes) + " " + result.detail
    return result

