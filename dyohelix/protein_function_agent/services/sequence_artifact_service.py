from __future__ import annotations

import os
import tempfile
from collections.abc import Mapping
from typing import Any

from protein_function_agent.models.schemas import NormalizedInput


NORMALIZED_SEQUENCE_FILE_ARTIFACT = "__normalized_sequence_file__"


class TemporarySequenceArtifactService:
    def __init__(self, normalized: NormalizedInput) -> None:
        self.normalized = normalized
        self._sequence_file_path: str | None = None
        self._created_paths: list[str] = []

    def resolve_action_arguments(self, arguments: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        if self.normalized.input_mode != "sequence":
            return dict(arguments), False
        created = False

        def resolve(value: Any) -> Any:
            nonlocal created
            if value == NORMALIZED_SEQUENCE_FILE_ARTIFACT:
                path, was_created = self._ensure_sequence_file()
                created = created or was_created
                return path
            if isinstance(value, Mapping):
                if value.get("artifact") == "normalized_sequence_file":
                    path, was_created = self._ensure_sequence_file()
                    created = created or was_created
                    return path
                return {str(key): resolve(item) for key, item in value.items()}
            if isinstance(value, list):
                return [resolve(item) for item in value]
            return value

        return {key: resolve(value) for key, value in arguments.items()}, created

    def cleanup(self) -> list[str]:
        removed: list[str] = []
        for path in reversed(self._created_paths):
            try:
                os.unlink(path)
                removed.append(path)
            except FileNotFoundError:
                continue
        self._created_paths.clear()
        self._sequence_file_path = None
        return removed

    def _ensure_sequence_file(self) -> tuple[str, bool]:
        if self._sequence_file_path:
            return self._sequence_file_path, False
        suffix = ".fasta"
        handle = tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            suffix=suffix,
            prefix="pfa-sequence-",
            delete=False,
        )
        try:
            handle.write(self._fasta_text())
        finally:
            handle.close()
        self._sequence_file_path = handle.name
        self._created_paths.append(handle.name)
        return handle.name, True

    def _fasta_text(self) -> str:
        sequence_type = self.normalized.candidate_sequence_type or "sequence"
        header = f">pfa_{sequence_type}_{self.normalized.input_id}"
        return f"{header}\n{_wrap_fasta(self.normalized.normalized_value)}\n"


def _wrap_fasta(sequence: str, width: int = 70) -> str:
    return "\n".join(sequence[index : index + width] for index in range(0, len(sequence), width))
