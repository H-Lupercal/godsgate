from __future__ import annotations

import hashlib


def terms_digest(text: str) -> str:
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()


def require_gate(gate: str, accepted_gates: set[str]) -> None:
    if gate and gate not in accepted_gates:
        raise PermissionError(f"Hosted worker license gate '{gate}' has not been accepted.")
