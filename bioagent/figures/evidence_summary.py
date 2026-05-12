from __future__ import annotations

from pathlib import Path
import json

from bioagent.models import SourceRecord, ClaimRecord, to_jsonable


def generate_evidence_summary_figure(output_dir: str | Path, sources: list[SourceRecord], claims: list[ClaimRecord]) -> str:
    figures_dir = Path(output_dir) / "analysis" / "figures"
    figures_dir.mkdir(parents=True, exist_ok=True)
    path = figures_dir / "figure_2_evidence_summary.json"
    payload = {
        "source_count": len(sources),
        "claim_count": len(claims),
        "sources": to_jsonable(sources),
        "claims": to_jsonable(claims),
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return str(path)
