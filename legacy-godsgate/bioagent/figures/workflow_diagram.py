from __future__ import annotations

from pathlib import Path


def generate_workflow_figure(output_dir: str | Path) -> str:
    figures_dir = Path(output_dir) / "analysis" / "figures"
    figures_dir.mkdir(parents=True, exist_ok=True)
    path = figures_dir / "figure_1_workflow.txt"
    path.write_text(
        "Godsgate research-paper workflow\n"
        "topic -> plan -> sources -> claims -> pipeline decision -> draft -> validation -> package\n",
        encoding="utf-8",
    )
    return str(path)
