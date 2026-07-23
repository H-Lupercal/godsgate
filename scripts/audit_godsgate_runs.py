from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bioagent.audit import audit_roots as audit_roots
from bioagent.audit import main
from bioagent.audit import write_markdown_report as write_markdown_report


if __name__ == "__main__":
    raise SystemExit(main())
