"""Escalation queue locking + time-to-decision / reason metrics."""

from __future__ import annotations

import threading
import time

import pytest

from prismmanifest.attestation import KeyRing, sign_manifest
from prismmanifest.audit.escalation import EscalationQueue
from prismmanifest.ops.metrics import MetricsRegistry, get_metrics
from prismmanifest.schema import (
    Attestation,
    FieldClaim,
    GateStatus,
    ParameterManifest,
    QuorumProof,
    VerifyFlags,
)


@pytest.fixture(autouse=True)
def _fresh_metrics(monkeypatch):
    monkeypatch.setattr("prismmanifest.ops.metrics._GLOBAL", MetricsRegistry())
    yield


def _pwh_manifest(keyring: KeyRing) -> ParameterManifest:
    m = ParameterManifest(
        dag_id="capital_gains_v3",
        dag_compatibility_hash="a" * 64,
        fields=[
            FieldClaim(
                name="agi_usd",
                value_fixed="450000.000000",
                value_fixed_micro=450_000_000_000,
                unit="USD",
                digit_fingerprint="aa",
                verify=VerifyFlags(
                    span_match=True,
                    anchor_match=False,
                    digit_match=True,
                    dual_ocr_consensus=True,
                    rule_ok=True,
                ),
            )
        ],
        quorum=QuorumProof(required_votes=1, obtained_votes=1),
        gate=GateStatus.PASS_WITH_HUMAN,
        attestation=Attestation(),
    )
    sign_manifest(m, keyring)
    return m


def test_enqueue_emits_reason_counters(tmp_path):
    keyring = KeyRing.generate()
    q = EscalationQueue(tmp_path / "esc")
    q.enqueue(
        _pwh_manifest(keyring),
        reason="anchors_unverified; ocr_below_floor=0.95; disagreements=agi_usd:500",
    )
    c = get_metrics().counters
    assert c.get("escalation.enqueued", 0) == 1
    assert c.get("escalation.enqueued.reason.anchors_unverified", 0) == 1
    assert c.get("escalation.enqueued.reason.ocr_below_floor", 0) == 1
    assert c.get("escalation.enqueued.reason.disagreements", 0) == 1
    assert any(k.startswith("escalation.enqueued.day:") for k in c)


def test_decide_records_time_to_decision(tmp_path):
    keyring = KeyRing.generate()
    q = EscalationQueue(tmp_path / "esc")
    rec = q.enqueue(_pwh_manifest(keyring), reason="anchors_unverified")
    # Backdate created_at so age is measurable
    rows = q._all()  # noqa: SLF001
    rows[0].created_at_unix = int(time.time()) - 120
    import json
    from dataclasses import asdict

    q._path.write_text(json.dumps(asdict(rows[0])) + "\n", encoding="utf-8")  # noqa: SLF001

    decided = q.decide(rec.escalation_id, approve=True, note="ok")
    assert decided.status == "approved"
    timings = get_metrics().to_dict()["timings"]
    assert "escalation.time_to_decision" in timings
    assert timings["escalation.time_to_decision"]["count"] >= 1
    assert timings["escalation.time_to_decision"]["p50_ms"] >= 100_000  # ~120s
    assert get_metrics().get("escalation.time_to_decision_p99_ms") >= 100_000


def test_concurrent_decide_no_lost_updates(tmp_path):
    keyring = KeyRing.generate()
    q = EscalationQueue(tmp_path / "esc")
    ids = []
    for _ in range(8):
        # Unique signatures → unique esc ids
        ids.append(q.enqueue(_pwh_manifest(KeyRing.generate()), reason="anchors_unverified").escalation_id)

    errors: list[BaseException] = []

    def _decide(eid: str, approve: bool) -> None:
        try:
            q.decide(eid, approve=approve, note="race")
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [
        threading.Thread(target=_decide, args=(eid, i % 2 == 0)) for i, eid in enumerate(ids)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)

    assert not errors
    final = q._all()  # noqa: SLF001
    assert len(final) == 8
    assert all(r.status in ("approved", "rejected") for r in final)
    assert sum(1 for r in final if r.status == "pending") == 0
