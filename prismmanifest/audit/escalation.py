"""Human-in-the-loop escalation queue for PASS_WITH_HUMAN manifests."""

from __future__ import annotations

import json
import logging
import sys
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator
from contextlib import contextmanager

from prismmanifest.ops.metrics import get_metrics
from prismmanifest.policy import escalation_max_pending, escalation_sla_seconds
from prismmanifest.schema import GateStatus, ParameterManifest

logger = logging.getLogger(__name__)

_REASON_COUNTER_KEYS = (
    "anchors_unverified",
    "ocr_below_floor",
    "corpus_slice_soft",
    "disagreements",
    "immaterial_disagreement",
)


@dataclass
class EscalationRecord:
    escalation_id: str
    reason: str
    manifest: dict[str, Any]
    created_at_unix: int
    status: str = "pending"  # pending | approved | rejected
    reviewer_note: str = ""
    decided_at_unix: int = 0


@dataclass(slots=True)
class EscalationSlaReport:
    pending_count: int
    oldest_age_seconds: int | None
    sla_seconds: int
    breached_ids: list[str]
    within_sla: bool
    pending_by_reason_prefix: dict[str, int] = field(default_factory=dict)
    max_pending: int = 100
    high_watermark_breach: bool = False
    zero_pending_suspicious: bool = False
    gate_pass_with_human: int = 0
    escalation_enqueued: int = 0
    alerts: list[str] = field(default_factory=list)

    @property
    def healthy(self) -> bool:
        return (
            self.within_sla
            and not self.high_watermark_breach
            and not self.zero_pending_suspicious
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "pending_count": self.pending_count,
            "oldest_age_seconds": self.oldest_age_seconds,
            "sla_seconds": self.sla_seconds,
            "breached_ids": list(self.breached_ids),
            "within_sla": self.within_sla,
            "pending_by_reason_prefix": dict(self.pending_by_reason_prefix),
            "max_pending": self.max_pending,
            "high_watermark_breach": self.high_watermark_breach,
            "zero_pending_suspicious": self.zero_pending_suspicious,
            "gate_pass_with_human": self.gate_pass_with_human,
            "escalation_enqueued": self.escalation_enqueued,
            "alerts": list(self.alerts),
            "healthy": self.healthy,
        }


def _emit_enqueue_reason_counters(reason: str) -> None:
    metrics = get_metrics()
    low = reason.lower()
    if "anchors_unverified" in low:
        metrics.incr("escalation.enqueued.reason.anchors_unverified")
        metrics.incr("escalation_enqueued_anchors_unverified")
    if "ocr_below_floor" in low:
        metrics.incr("escalation.enqueued.reason.ocr_below_floor")
    if "corpus_slice_soft" in low:
        metrics.incr("escalation.enqueued.reason.corpus_slice_soft")
        metrics.incr("escalation_enqueued_corpus_slice_soft")
    if "disagreement" in low:
        metrics.incr("escalation.enqueued.reason.disagreements")
    if "immaterial_disagreement" in low:
        metrics.incr("escalation.enqueued.reason.immaterial_disagreement")
    # Tag each semicolon-separated fragment for trend dashboards.
    for part in reason.split(";"):
        frag = part.strip().split("=", 1)[0].strip().lower()
        if frag:
            safe = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in frag)[:64]
            metrics.incr(f"escalation.enqueued.reason_frag:{safe}")


class EscalationQueue:
    """
    Durable PASS_WITH_HUMAN queue (jsonl).

    All read-modify-write paths take an exclusive file lock so ThreadingHTTPServer
    reviewers cannot race on decide()/enqueue().
    """

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._path = self.root / "queue.jsonl"
        self._lock_path = self.root / "queue.lock"
        self._thread_lock = threading.RLock()

    @contextmanager
    def _exclusive(self) -> Iterator[None]:
        """Process-safe file lock + in-process RLock for ThreadingHTTPServer."""
        with self._thread_lock:
            self._lock_path.parent.mkdir(parents=True, exist_ok=True)
            fh = self._lock_path.open("a+b")
            try:
                if sys.platform == "win32":
                    import msvcrt

                    fh.seek(0)
                    if fh.read(1) == b"":
                        fh.write(b"\0")
                        fh.flush()
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
                yield
            finally:
                try:
                    if sys.platform == "win32":
                        import msvcrt

                        fh.seek(0)
                        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        import fcntl

                        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                finally:
                    fh.close()

    def enqueue(self, manifest: ParameterManifest, *, reason: str) -> EscalationRecord:
        if manifest.gate is not GateStatus.PASS_WITH_HUMAN:
            raise ValueError("only PASS_WITH_HUMAN manifests enter the escalation queue")
        esc_id = f"esc-{manifest.attestation.signature_base64[:16] or int(time.time())}"
        rec = EscalationRecord(
            escalation_id=esc_id,
            reason=reason,
            manifest=manifest.to_dict(),
            created_at_unix=int(time.time()),
        )
        with self._exclusive():
            with self._path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(asdict(rec)) + "\n")
        metrics = get_metrics()
        metrics.incr("escalation_enqueued")
        metrics.incr("escalation.enqueued")
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        metrics.incr(f"escalation.enqueued.day:{day}")
        _emit_enqueue_reason_counters(reason)
        self.refresh_metrics()
        return rec

    def list_pending(self) -> list[EscalationRecord]:
        with self._exclusive():
            return [r for r in self._all_unlocked() if r.status == "pending"]

    def decide(self, escalation_id: str, *, approve: bool, note: str = "") -> EscalationRecord:
        with self._exclusive():
            rows = self._all_unlocked()
            found = None
            for r in rows:
                if r.escalation_id == escalation_id:
                    if r.status != "pending":
                        raise ValueError(
                            f"escalation {escalation_id} is already {r.status}; "
                            "decisions are terminal"
                        )
                    r.status = "approved" if approve else "rejected"
                    r.reviewer_note = note
                    r.decided_at_unix = int(time.time())
                    found = r
            if found is None:
                raise KeyError(escalation_id)
            self._path.write_text(
                "\n".join(json.dumps(asdict(r)) for r in rows) + ("\n" if rows else ""),
                encoding="utf-8",
            )

        metrics = get_metrics()
        metrics.incr("escalation_approved" if approve else "escalation_rejected")
        metrics.incr("escalation.approved" if approve else "escalation.rejected")
        # Time-to-decision histogram (seconds → ms) — answers "are humans clearing in time?"
        age_s = max(0, int(found.decided_at_unix) - int(found.created_at_unix))
        metrics.observe_ms("escalation.time_to_decision", age_s * 1000.0)
        metrics.observe_ms(
            "escalation.time_to_decision.approved" if approve else "escalation.time_to_decision.rejected",
            age_s * 1000.0,
        )
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        metrics.incr(f"escalation.decided.day:{day}")
        low = found.reason.lower()
        if "anchors_unverified" in low:
            metrics.incr("escalation.decided.reason.anchors_unverified")
        if "ocr_below_floor" in low:
            metrics.incr("escalation.decided.reason.ocr_below_floor")
        if "corpus_slice_soft" in low:
            metrics.incr("escalation.decided.reason.corpus_slice_soft")
        if "disagreement" in low:
            metrics.incr("escalation.decided.reason.disagreements")
        for part in found.reason.split(";"):
            frag = part.strip().split("=", 1)[0].strip().lower()
            if frag:
                safe = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in frag)[:64]
                metrics.incr(f"escalation.decided.reason_frag:{safe}")
        self.refresh_metrics()
        return found

    def sla_status(
        self,
        *,
        max_age_seconds: int | None = None,
        max_pending: int | None = None,
        now_unix: int | None = None,
    ) -> EscalationSlaReport:
        sla = escalation_sla_seconds(override=max_age_seconds)
        watermark = escalation_max_pending(override=max_pending)
        now = int(time.time() if now_unix is None else now_unix)
        pending = self.list_pending()
        breached: list[str] = []
        oldest: int | None = None
        by_reason: dict[str, int] = {}
        for r in pending:
            age = max(0, now - int(r.created_at_unix))
            oldest = age if oldest is None else max(oldest, age)
            if age > sla:
                breached.append(r.escalation_id)
            key = (r.reason.split(";")[0].strip() or "PASS_WITH_HUMAN")[:64]
            by_reason[key] = by_reason.get(key, 0) + 1

        metrics = get_metrics()
        pwh = metrics.get("gate.pass_with_human")
        enqueued = metrics.get("escalation.enqueued") or metrics.get("escalation_enqueued")
        high = len(pending) > watermark
        # Only meaningful in the same process that ran the gate (CLI cold-start
        # has all counters at 0 and must not false-alert).
        gate_activity = (
            pwh
            + metrics.get("gate.pass")
            + metrics.get("gate.refuse")
            + metrics.get("pipeline.runs")
        )
        zero_suspicious = gate_activity > 0 and pwh > 0 and enqueued == 0

        alerts: list[str] = []
        if breached:
            alerts.append(
                f"sla_age: {len(breached)} pending older than {sla}s "
                f"(oldest={oldest}s)"
            )
        if high:
            alerts.append(
                f"high_watermark: pending={len(pending)} exceeds max_pending={watermark}"
            )
        if zero_suspicious:
            alerts.append(
                f"zero_pending_suspicious: gate.pass_with_human={pwh} but "
                f"escalation.enqueued={enqueued} (review queue not receiving PWH)"
            )

        report = EscalationSlaReport(
            pending_count=len(pending),
            oldest_age_seconds=oldest,
            sla_seconds=sla,
            breached_ids=breached,
            within_sla=len(breached) == 0,
            pending_by_reason_prefix=by_reason,
            max_pending=watermark,
            high_watermark_breach=high,
            zero_pending_suspicious=zero_suspicious,
            gate_pass_with_human=pwh,
            escalation_enqueued=enqueued,
            alerts=alerts,
        )
        if alerts:
            logger.warning("escalation_alerts %s", "; ".join(alerts))
            metrics.incr("escalation_sla_breach_events")
            metrics.incr("escalation.alert_events")
            for a in alerts:
                kind = a.split(":", 1)[0]
                metrics.incr(f"escalation.alert.{kind}")
        return report

    def refresh_metrics(
        self,
        *,
        max_age_seconds: int | None = None,
        max_pending: int | None = None,
    ) -> EscalationSlaReport:
        """Publish pending depth / age gauges and return current SLA/alert report."""
        report = self.sla_status(max_age_seconds=max_age_seconds, max_pending=max_pending)
        metrics = get_metrics()
        metrics.set("escalation_pending", report.pending_count)
        metrics.set("escalation.pending", report.pending_count)
        metrics.set(
            "escalation_oldest_age_seconds",
            int(report.oldest_age_seconds or 0),
        )
        metrics.set("escalation.oldest_age_seconds", int(report.oldest_age_seconds or 0))
        metrics.set("escalation_sla_breached", len(report.breached_ids))
        metrics.set("escalation.sla_breached", len(report.breached_ids))
        metrics.set("escalation_sla_seconds", report.sla_seconds)
        metrics.set("escalation.max_pending", report.max_pending)
        metrics.set("escalation.high_watermark", 1 if report.high_watermark_breach else 0)
        metrics.set(
            "escalation.zero_pending_suspicious",
            1 if report.zero_pending_suspicious else 0,
        )
        # Expose p99 time-to-decision as a gauge for scrapers that don't parse timings.
        timings = metrics.to_dict().get("timings", {})
        ttd = timings.get("escalation.time_to_decision")
        if ttd:
            metrics.set("escalation.time_to_decision_p99_ms", int(ttd["p99_ms"]))
            metrics.set("escalation.time_to_decision_p50_ms", int(ttd["p50_ms"]))
        return report

    def _all(self) -> list[EscalationRecord]:
        with self._exclusive():
            return self._all_unlocked()

    def _all_unlocked(self) -> list[EscalationRecord]:
        if not self._path.exists():
            return []
        out = []
        for line in self._path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                out.append(EscalationRecord(**json.loads(line)))
        return out
