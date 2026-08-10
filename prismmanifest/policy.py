"""Enterprise policy knobs (env + explicit constructor overrides).

Defaults preserve pilot DX unless noted. Flip env vars for enterprise-hard modes:

* ``PRISMMANIFEST_STRICT_ANCHORS=1`` — ``anchors_verified=False`` → ``REFUSE``
  (default: demote to ``PASS_WITH_HUMAN``).
* ``PRISMMANIFEST_STRICT_SPAN_SLICE=1`` — reject soft corpus-slice digit
  fallback (default: accept soft match when digit strings are **equal**, log + demote).
* ``PRISMMANIFEST_ESCALATION_SLA_SECONDS`` — max pending age before SLA breach
  (default: 3600).
* ``PRISMMANIFEST_ESCALATION_MAX_PENDING`` — high-watermark alert on queue depth
  (default: 100).
* ``PRISMMANIFEST_TESSERACT_ON_TEXT=1`` — optional Tesseract value corroboration
  on digital text (default: off; never ``min()`` layout confidence).
* ``PRISMMANIFEST_REPLAY_GUARD=0`` — disable default Group 3 replay protection
  (default: **on**, in-process; set ``PRISMMANIFEST_REPLAY_STORE`` for durable file store).
* ``PRISMMANIFEST_REVIEW_TOKEN`` — shared secret for review UI mutating requests.
* ``PRISMMANIFEST_REVIEW_MAX_SKEW_SECONDS`` — freshness window when review UI
  re-enforces after approval (default: escalation SLA seconds).
"""
from __future__ import annotations

import os


def _truthy(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _falsy(name: str) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return False
    return raw.strip().lower() in {"0", "false", "no", "off"}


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


def tesseract_on_text_enabled(*, override: bool | None = None) -> bool:
    """Whether digital text packages may invoke optional Tesseract corroboration."""
    if override is not None:
        return bool(override)
    return _truthy("PRISMMANIFEST_TESSERACT_ON_TEXT", default=False)


def replay_guard_enabled(*, override: bool | None = None) -> bool:
    """Default Group 3 replay protection (on unless explicitly disabled)."""
    if override is not None:
        return bool(override)
    if _falsy("PRISMMANIFEST_REPLAY_GUARD"):
        return False
    return True


def replay_store_path() -> str | None:
    raw = (os.environ.get("PRISMMANIFEST_REPLAY_STORE") or "").strip()
    return raw or None


def review_auth_token() -> str | None:
    raw = (os.environ.get("PRISMMANIFEST_REVIEW_TOKEN") or "").strip()
    return raw or None


def review_max_skew_seconds(*, override: int | None = None) -> int:
    if override is not None:
        return max(1, int(override))
    raw = os.environ.get("PRISMMANIFEST_REVIEW_MAX_SKEW_SECONDS")
    if raw is None or not raw.strip():
        return escalation_sla_seconds()
    try:
        return max(1, int(raw))
    except ValueError:
        return escalation_sla_seconds()
