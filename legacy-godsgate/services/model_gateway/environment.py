from __future__ import annotations

import os


ALLOWED_ENVIRONMENTS = frozenset({"dev", "staging", "prod"})


def deployment_environment(value: str | None = None) -> str:
    selected = str(value or os.environ.get("GODSGATE_DEPLOY_ENV") or "dev").strip().lower()
    if selected not in ALLOWED_ENVIRONMENTS:
        raise ValueError("deployment environment must be dev, staging, or prod.")
    return selected


def environment_name(base: str, environment: str | None = None) -> str:
    return f"{base}-{deployment_environment(environment)}"
