from __future__ import annotations

from protein_function_agent.models.schemas import NormalizedInput, new_uuid
from protein_function_agent.utils.input_parser import detect_sequence_type, parse_biological_input


def guess_sequence_type(sequence: str) -> str:
    return detect_sequence_type(sequence)


def looks_like_identifier(raw: str, normalized_sequence: str) -> bool:
    try:
        parsed = parse_biological_input(raw)
    except ValueError:
        return False
    return parsed.input_type == "identifier"


def normalize_user_input(
    raw_input: str,
    organism_hint: str | None = None,
    user_metadata: dict | None = None,
) -> NormalizedInput:
    parsed = parse_biological_input(raw_input)
    input_mode = "identifier" if parsed.input_type == "identifier" else "sequence"
    candidate_type = parsed.input_type if input_mode == "sequence" else "unknown"
    return NormalizedInput(
        input_id=new_uuid(),
        raw_input=raw_input,
        normalized_value=parsed.normalized_value,
        input_mode=input_mode,  # type: ignore[arg-type]
        candidate_sequence_type=candidate_type,  # type: ignore[arg-type]
        organism_hint=organism_hint,
        user_metadata=user_metadata or {},
        validation_warnings=parsed.validation_warnings,
        validation_errors=parsed.validation_errors,
    )
