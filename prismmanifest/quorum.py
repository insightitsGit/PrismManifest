"""Quorum disagreement thresholds & status gate mapping (System Design §2)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from prismmanifest.canonicalize import MICRO_UNITS, canonicalize_number, to_micro_units
from prismmanifest.schema import GateStatus

# $1,000 immaterial disagreement threshold in micro-units
IMMATERIAL_DISAGREEMENT_MICRO = 1_000 * MICRO_UNITS
OCR_CONFIDENCE_FLOOR = 0.98


@dataclass(slots=True)
class QuorumInputs:
    """Inputs required to decide PASS / PASS_WITH_HUMAN / REFUSE."""

    candidate_values: list[Decimal | str | int | float]
    ocr_confidence: float
    span_grounded: bool
    anchors_verified: bool
    plausibility_ok: bool = True


def max_disagreement_micro(values: list[Decimal | str | int | float]) -> int:
    micros = [to_micro_units(canonicalize_number(v)) for v in values]
    if not micros:
        return 0
    return max(micros) - min(micros)


def decide_gate_status(inputs: QuorumInputs) -> GateStatus:
    """
    Aligned status gate decision rules.

    PASS: disagreement == $0, OCR >= 0.98, anchors verified, span grounded, plausibility ok
    PASS_WITH_HUMAN: immaterial disagreement, OR OCR < 0.98, OR missing anchors (span ok)
    REFUSE: material disagreement, OR no span grounding, OR plausibility failure
    """
    if not inputs.span_grounded:
        return GateStatus.REFUSE
    if not inputs.plausibility_ok:
        return GateStatus.REFUSE

    disagreement = max_disagreement_micro(inputs.candidate_values)
    if disagreement > IMMATERIAL_DISAGREEMENT_MICRO:
        return GateStatus.REFUSE

    if disagreement > 0:
        return GateStatus.PASS_WITH_HUMAN
    if inputs.ocr_confidence < OCR_CONFIDENCE_FLOOR:
        return GateStatus.PASS_WITH_HUMAN
    if not inputs.anchors_verified:
        return GateStatus.PASS_WITH_HUMAN

    return GateStatus.PASS
