"""Enterprise policy knobs (env + explicit constructor overrides).

Defaults preserve 0.3.0 behavior. Flip env vars for enterprise-hard modes:

* ``PRISMMANIFEST_STRICT_ANCHORS=1`` — ``anchors_verified=False`` → ``REFUSE``
  (default: demote to ``PASS_WITH_HUMAN``).
* ``PRISMMANIFEST_STRICT_SPAN_SLICE=1`` — reject soft corpus-slice digit
  fallback (default: accept soft match, log + demote to human review).
* ``PRISMMANIFEST_ESCALATION_SLA_SECONDS`` — max pending age before SLA breach
  (default: 3600).
* ``PRISMMANIFEST_ESCALATION_MAX_PENDING`` — high-watermark alert on queue depth
  (default: 100).
"""

from __future__ import annotations

import os


def _truthy(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def strict_anchors_enabled(*, override: bool | None = None) -> bool:
    if override is not None:
        return bool(override)
    return _truthy("PRISMMANIFEST_STRICT_ANCHORS", default=False)


def strict_span_slice_enabled(*, override: bool | None = None) -> bool:
    if override is not None:
        return bool(override)
    return _truthy("PRISMMANIFEST_STRICT_SPAN_SLICE", default=False)


def escalation_sla_seconds(*, override: int | None = None) -> int:
    if override is not None:
        return max(1, int(override))
    raw = os.environ.get("PRISMMANIFEST_ESCALATION_SLA_SECONDS", "3600")
    try:
        return max(1, int(raw))
    except ValueError:
        return 3600


def escalation_max_pending(*, override: int | None = None) -> int:
    if override is not None:
        return max(1, int(override))
    raw = os.environ.get("PRISMMANIFEST_ESCALATION_MAX_PENDING", "100")
    try:
        return max(1, int(raw))
    except ValueError:
        return 100
