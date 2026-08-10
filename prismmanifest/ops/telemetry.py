"""Operational telemetry helpers — wire MetricsRegistry into gate paths."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Iterable

from prismmanifest.ops.metrics import get_metrics
from prismmanifest.schema import GateStatus


def _safe_label(value: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in value)[:96] or "unknown"


def record_gate_status(
    status: GateStatus,
    *,
    reasons: Iterable[str] = (),
    dag_id: str | None = None,
    form_type: str | None = None,
    anchors_verified: bool | None = None,
    plausibility_ok: bool | None = None,
    disagreement_micro: int | None = None,
    immaterial_threshold_micro: int | None = None,
) -> None:
    """
    Emit gate.pass / gate.pass_with_human / gate.refuse (+ reason & DAG / day breakdown).
    """
    metrics = get_metrics()
    key = f"gate.{status.value.lower()}"
    metrics.incr(key)
    metrics.incr("gate.decisions")
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    metrics.incr(f"{key}.day:{day}")

    if dag_id:
        metrics.incr(f"{key}.dag:{_safe_label(dag_id)}")
    if form_type:
        metrics.incr(f"{key}.form:{_safe_label(form_type)}")

    if anchors_verified is not None:
        metrics.incr(
            "gate.facet.anchors_verified"
            if anchors_verified
            else "gate.facet.anchors_unverified"
        )
    if plausibility_ok is not None:
        metrics.incr(
            "gate.facet.plausibility_ok" if plausibility_ok else "gate.facet.plausibility_fail"
        )
    if disagreement_micro is not None and immaterial_threshold_micro is not None:
        if disagreement_micro > immaterial_threshold_micro:
            metrics.incr("gate.facet.disagreement_material")
        elif disagreement_micro > 0:
            metrics.incr("gate.facet.disagreement_immaterial")
        else:
            metrics.incr("gate.facet.disagreement_none")

    for reason in reasons:
        r = _safe_label(reason)
        metrics.incr(f"gate.reason.{r}")
        if status is GateStatus.PASS_WITH_HUMAN:
            metrics.incr(f"gate.pass_with_human.reason.{r}")
            metrics.incr(f"gate.pass_with_human.reason.{r}.day:{day}")
        if status is GateStatus.REFUSE:
            metrics.incr(f"gate.refuse.reason.{r}")


def record_enforce_decision(
    decision: str,
    *,
    gate_status: str | None = None,
    dag_id: str | None = None,
) -> None:
    """Emit enforce.ACCEPT / enforce.ACCEPT_PENDING_HUMAN / enforce.REJECT."""
    metrics = get_metrics()
    metrics.incr("enforce.decisions")
    metrics.incr(f"enforce.{decision}")
    if gate_status:
        metrics.incr(f"enforce.{decision}.gate:{_safe_label(gate_status)}")
    if dag_id:
        metrics.incr(f"enforce.{decision}.dag:{_safe_label(dag_id)}")


def record_review_action(action: str) -> None:
    metrics = get_metrics()
    metrics.incr("review.actions")
    metrics.incr(f"review.{action}")
