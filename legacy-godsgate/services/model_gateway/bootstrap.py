from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path

from .manifests import load_worker_lock
from .environment import deployment_environment, environment_name
from .worker_images import lock_image_recipe_digest


class BootstrapBlockedError(PermissionError):
    """Cloud asset acquisition is blocked on a required acknowledgement."""


@dataclass(frozen=True)
class BootstrapRequest:
    family: str
    environment: str
    base_image: str
    license_gate: str
    license_url: str
    license_digest: str
    source_urls: tuple[str, ...]
    source_commits: tuple[str, ...]
    asset_urls: tuple[str, ...]
    asset_sha256: tuple[str, ...]
    operation_versions: tuple[tuple[str, str], ...]
    accepted_gate: str
    image_recipe_digest: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def build_bootstrap_requests(
    *,
    locks_dir: str | Path,
    environment: str,
    accepted_gates: set[str],
    families: set[str] | None = None,
) -> list[BootstrapRequest]:
    selected_environment = deployment_environment(environment)
    requests: list[BootstrapRequest] = []
    for path in sorted(Path(locks_dir).glob("*.toml")):
        lock = load_worker_lock(path)
        if families and lock.family not in families:
            continue
        if lock.license_gate and lock.license_gate not in accepted_gates:
            raise BootstrapBlockedError(
                f"Worker family '{lock.family}' requires license gate "
                f"'{lock.license_gate}'."
            )
        requests.append(
            BootstrapRequest(
                family=lock.family,
                environment=selected_environment,
                base_image=lock.base_image,
                license_gate=lock.license_gate,
                license_url=lock.license_url,
                license_digest=lock.license_digest,
                source_urls=tuple(item.url for item in lock.sources),
                source_commits=tuple(item.commit for item in lock.sources),
                asset_urls=tuple(item.url for item in lock.assets),
                asset_sha256=tuple(item.sha256 for item in lock.assets),
                operation_versions=lock.operation_versions,
                accepted_gate=lock.license_gate,
                image_recipe_digest=lock_image_recipe_digest(path),
            )
        )
    return requests


def submit_bootstrap_requests(requests: list[BootstrapRequest]) -> list[object]:
    try:
        import modal
    except ImportError as exc:
        raise RuntimeError("Install the gateway extra before bootstrapping workers.") from exc
    app_name = environment_name("godsgate-model-control", requests[0].environment if requests else None)
    accept = modal.Function.from_name(app_name, "accept_worker_gate")
    bootstrap = modal.Function.from_name(app_name, "bootstrap_worker_assets")
    results: list[object] = []
    for request in requests:
        accept.remote(request.to_dict())
        results.append(bootstrap.remote(request.to_dict()))
        if request.family == "lookup":
            worker_bootstrap = modal.Function.from_name(
                environment_name("godsgate-model-workers", request.environment),
                "bootstrap_lookup",
            )
            results.append(worker_bootstrap.remote(request.to_dict()))
    return results


def smoke_bootstrap_requests(requests: list[BootstrapRequest]) -> list[object]:
    try:
        import modal
    except ImportError as exc:
        raise RuntimeError("Install the gateway extra before smoking workers.") from exc
    app_name = environment_name("godsgate-model-workers", requests[0].environment if requests else None)
    return [
        modal.Function.from_name(app_name, f"smoke_{request.family}").remote(request.to_dict())
        for request in requests
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Manage cloud-only model worker assets.")
    parser.add_argument("action", choices=("plan", "bootstrap", "smoke"))
    parser.add_argument("--env", default="dev", choices=("dev", "staging", "prod"))
    parser.add_argument("--accept-gate", action="append", default=[])
    parser.add_argument("--family", action="append", default=[])
    args = parser.parse_args(argv)
    requests = build_bootstrap_requests(
        locks_dir=LOCKS_DIR,
        environment=args.env,
        accepted_gates=set(args.accept_gate),
        families=set(args.family) or None,
    )
    if args.action == "bootstrap":
        submit_bootstrap_requests(requests)
    elif args.action == "smoke":
        smoke_bootstrap_requests(requests)
    else:
        print(json.dumps([item.to_dict() for item in requests], indent=2, sort_keys=True))
    return 0


LOCKS_DIR = Path(__file__).with_name("locks")


if __name__ == "__main__":
    raise SystemExit(main())
