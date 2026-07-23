from __future__ import annotations

from collections.abc import Iterator, MutableMapping


class ProviderMapping(MutableMapping[str, dict[str, object]]):
    """Minimal mapping facade over Modal Dict or another provider KV store."""

    def __init__(self, remote: object) -> None:
        self._remote = remote

    def __getitem__(self, key: str) -> dict[str, object]:
        value = self._remote[str(key)]  # type: ignore[index]
        if not isinstance(value, dict):
            raise KeyError(key)
        return value

    def __setitem__(self, key: str, value: dict[str, object]) -> None:
        self._remote[str(key)] = dict(value)  # type: ignore[index]

    def __delitem__(self, key: str) -> None:
        del self._remote[str(key)]  # type: ignore[attr-defined]

    def __iter__(self) -> Iterator[str]:
        return iter(self._remote.keys())  # type: ignore[attr-defined]

    def __len__(self) -> int:
        return len(list(self._remote.keys()))  # type: ignore[attr-defined]

    def put_if_absent(self, key: str, value: dict[str, object]) -> bool:
        return bool(
            self._remote.put(  # type: ignore[attr-defined]
                str(key),
                dict(value),
                skip_if_exists=True,
            )
        )
