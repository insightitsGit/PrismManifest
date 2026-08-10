"""Quorum disagreement thresholds & status gate mapping (System Design §2)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from prismmanifest.canonicalize import MICRO_UNITS, canonicalize_number, to_micro_units
from prismmanifest.ops.telemetry import record_gate_status
from prismmanifest.policy import strict_anchors_enabled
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
    # Soft corpus-slice digit match (not exact verbatim) — never silent PASS.
    corpus_slice_soft: bool = False


def max_disagreement_micro(values: list[Decimal | str | int | float]) -> int:
    micros = [to_micro_units(canonicalize_number(v)) for v in values]
    if not micros:
        return 0
    return max(micros) - min(micros)


def classify_gate_reasons(
    inputs: QuorumInputs,
    *,
    disagreement_micro: int,
    strict_anchors: bool,
) -> list[str]:
    """Multi-label reasons for human review / refuse (for metrics + escalation)."""
    reasons: list[str] = []
    if not inputs.span_grounded:
        reasons.append("span_ungrounded")
    if not inputs.plausibility_ok:
        reasons.append("plausibility")
    if disagreement_micro > IMMATERIAL_DISAGREEMENT_MICRO:
        reasons.append("disagreement_material")
    elif disagreement_micro > 0:
        reasons.append("disagreement_immaterial")
    if inputs.ocr_confidence < OCR_CONFIDENCE_FLOOR:
        reasons.append("ocr_below_floor")
    if not inputs.anchors_verified:
        reasons.append("anchors_unverified")
        if strict_anchors:
            reasons.append("strict_anchors")
    if inputs.corpus_slice_soft:
        reasons.append("corpus_slice_soft")
    return reasons


def decide_gate_status(
    inputs: QuorumInputs,
    *,
    strict_anchors: bool | None = None,
    disagreement_micro: int | None = None,
    dag_id: str | None = None,
    form_type: str | None = None,
    record_metrics: bool = True,
) -> GateStatus:
    """
    Aligned status gate decision rules.

    PASS: disagreement == $0, OCR >= 0.98, anchors verified, span grounded,
          plausibility ok, no soft corpus-slice match
    PASS_WITH_HUMAN: immaterial disagreement, OR OCR < 0.98, OR missing anchors
          (default), OR soft corpus-slice match
    REFUSE: material disagreement, OR no span grounding, OR plausibility failure,
          OR missing anchors when strict_anchors / PRISMMANIFEST_STRICT_ANCHORS

    Emits ``gate.pass`` / ``gate.pass_with_human`` / ``gate.refuse`` (+ reason
    facets) unless ``record_metrics=False``.
    """
    use_strict = strict_anchors_enabled(override=strict_anchors)

    disagreement = (
        int(disagreement_micro)
        if disagreement_micro is not None
        else max_disagreement_micro(inputs.candidate_values)
    )

    if not inputs.span_grounded:
        status = GateStatus.REFUSE
    elif not inputs.plausibility_ok:
        status = GateStatus.REFUSE
    elif disagreement > IMMATERIAL_DISAGREEMENT_MICRO:
        status = GateStatus.REFUSE
    elif not inputs.anchors_verified and use_strict:
        status = GateStatus.REFUSE
    elif disagreement > 0:
        status = GateStatus.PASS_WITH_HUMAN
    elif inputs.ocr_confidence < OCR_CONFIDENCE_FLOOR:
        status = GateStatus.PASS_WITH_HUMAN
    elif not inputs.anchors_verified:
        status = GateStatus.PASS_WITH_HUMAN
    elif inputs.corpus_slice_soft:
        status = GateStatus.PASS_WITH_HUMAN
    else:
        status = GateStatus.PASS

    if record_metrics:
        record_gate_status(
            status,
            reasons=classify_gate_reasons(
                inputs,
                disagreement_micro=disagreement,
                strict_anchors=use_strict,
            ),
            dag_id=dag_id,
            form_type=form_type,
            anchors_verified=inputs.anchors_verified,
            plausibility_ok=inputs.plausibility_ok,
            disagreement_micro=disagreement,
            immaterial_threshold_micro=IMMATERIAL_DISAGREEMENT_MICRO,
        )
    return status
