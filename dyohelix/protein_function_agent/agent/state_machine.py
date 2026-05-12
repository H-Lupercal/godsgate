from __future__ import annotations

from protein_function_agent.models.run_state import SystemState


ALLOWED_TRANSITIONS = {
    SystemState.RECEIVED: {SystemState.NORMALIZED, SystemState.FAILED},
    SystemState.NORMALIZED: {SystemState.IDENTIFIED, SystemState.FAILED},
    SystemState.IDENTIFIED: {SystemState.INITIAL_EVIDENCE_READY, SystemState.ABSTAINED, SystemState.FAILED},
    SystemState.INITIAL_EVIDENCE_READY: {SystemState.HYPOTHESES_GENERATED, SystemState.ITERATING},
    SystemState.HYPOTHESES_GENERATED: {SystemState.CONFIDENT_RESULT, SystemState.ITERATING, SystemState.ABSTAINED},
    SystemState.ITERATING: {SystemState.HYPOTHESES_GENERATED, SystemState.CONFIDENT_RESULT, SystemState.ABSTAINED, SystemState.FAILED},
    SystemState.CONFIDENT_RESULT: set(),
    SystemState.ABSTAINED: set(),
    SystemState.FAILED: set(),
}


def can_transition(current: SystemState, next_state: SystemState) -> bool:
    return next_state in ALLOWED_TRANSITIONS[current]

