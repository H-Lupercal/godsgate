from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Any


def http_get_json(url: str, timeout: int = 30, headers: dict[str, str] | None = None) -> Any:
    request = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def http_get_text(url: str, timeout: int = 30, headers: dict[str, str] | None = None) -> str:
    request = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf-8")


def http_get_bytes(url: str, timeout: int = 30, headers: dict[str, str] | None = None) -> bytes:
    request = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def http_post_json(
    url: str,
    payload: dict,
    timeout: int = 60,
    headers: dict[str, str] | None = None,
) -> Any:
    resolved_headers = {"Content-Type": "application/json"}
    resolved_headers.update(headers or {})
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=resolved_headers,
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def normalize_sequence(sequence: str) -> str:
    return re.sub(r"\s+", "", sequence).upper()


def parse_fasta_text(text: str) -> tuple[str | None, str]:
    lines = [line.strip() for line in text.strip().splitlines() if line.strip()]
    if not lines:
        return None, ""
    header = lines[0][1:].strip() if lines[0].startswith(">") else None
    sequence_lines = lines[1:] if header is not None else lines
    return header, normalize_sequence("".join(sequence_lines))


def parse_multi_fasta_text(text: str) -> list[tuple[str | None, str]]:
    records: list[tuple[str | None, str]] = []
    header: str | None = None
    sequence_lines: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith(">"):
            if header is not None or sequence_lines:
                records.append((header, normalize_sequence("".join(sequence_lines))))
            header = line[1:].strip() or None
            sequence_lines = []
            continue
        sequence_lines.append(line)
    if header is not None or sequence_lines:
        records.append((header, normalize_sequence("".join(sequence_lines))))
    return [(record_header, sequence) for record_header, sequence in records if sequence]


def extract_first_json_object(text: str) -> dict[str, Any] | None:
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    try:
        return json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None


def slugify(value: str, max_length: int = 48) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", value.strip().lower()).strip("-")
    if len(slug) > max_length:
        slug = slug[:max_length].rstrip("-")
    return slug or "run"


def safe_http_call(func, *args, **kwargs):
    try:
        return func(*args, **kwargs)
    except (urllib.error.URLError, TimeoutError, ValueError, json.JSONDecodeError):
        return None
