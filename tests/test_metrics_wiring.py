"""Metrics wiring: gate/enforce/escalation/review are not dead counters."""

from __future__ import annotations

import pytest

from prismmanifest.attestation import KeyRing
from prismmanifest.audit.escalation import EscalationQueue
from prismmanifest.gate import GateDecision, enforce_group3_boundary
from prismmanifest.ops.metrics import MetricsRegistry, get_metrics
from prismmanifest.quorum import QuorumInputs, decide_gate_status
from prismmanifest.schema import GateStatus
from prismmanifest.ingest.dual_ocr import DualOcrIngestor
from prismmanifest.spans.pointers import SpanPointer, SpanPointerExtraction
from prismmanifest.verification.pipeline import PrismManifestPipeline

SAMPLE = """Form 1040 Tax Year 2024
Line 1 Gross income: $470,000.00
Line 11 Adjusted gross income: $450,000.00
Previous year's income: $45,000.00
"""


@pytest.fixture(autouse=True)
def _fresh_metrics(monkeypatch):
    monkeypatch.setattr("prismmanifest.ops.metrics._GLOBAL", MetricsRegistry())
    # Re-bind importers that captured get_metrics by attribute lookup at call time
    # (they call get_metrics() each time — only _GLOBAL needs reset).
    yield


def test_decide_gate_status_emits_gate_dot_counters():
    status = decide_gate_status(
        QuorumInputs(
            candidate_values=["450000"],
            ocr_confidence=0.99,
            span_grounded=True,
            anchors_verified=False,
        ),
        dag_id="capital_gains_v3",
        form_type="IRS_FORM_1040",
    )
    assert status is GateStatus.PASS_WITH_HUMAN
    m = get_metrics().counters
    assert m.get("gate.pass_with_human", 0) == 1
    assert m.get("gate.decisions", 0) == 1
    assert m.get("gate.reason.anchors_unverified", 0) == 1
    assert m.get("gate.pass_with_human.reason.anchors_unverified", 0) == 1
    assert m.get("gate.facet.anchors_unverified", 0) == 1
    assert m.get("gate.pass_with_human.dag:capital_gains_v3", 0) == 1
    assert m.get("gate.pass_with_human.form:IRS_FORM_1040", 0) == 1


def test_enforce_emits_decision_counters(sample_manifest, keyring):
    # sample_manifest is typically PASS
    result = enforce_group3_boundary(sample_manifest, public_keys=keyring, max_skew_seconds=None)
    assert result.decision is GateDecision.ACCEPT
    assert get_metrics().get("enforce.ACCEPT") >= 1
    assert get_metrics().get("enforce.decisions") >= 1


def test_pipeline_pwh_without_queue_flagged(tmp_path):
    keyring = KeyRing.generate()
    pipe = PrismManifestPipeline(keyring)  # no escalation_queue
    evidence = DualOcrIngestor().ingest_text_package(
        doc_id="d", pages=[SAMPLE], form_type="IRS_FORM_1040", tax_year=2024
    )
    agi = evidence.find_by_anchor("IRS_FORM_1040", 2024, "Line_11_AGI")[0]
    result = pipe.run_on_evidence(
        evidence=evidence,
        extraction=SpanPointerExtraction(
            fields={
                "agi_usd": SpanPointer(
                    span_id=agi.span_id,
                    expected_anchor="IRS_FORM_1040|2024|Line_11_AGI",
                    expected_tax_year=2024,
                )
            }
        ),
        candidate_values_by_field={"agi_usd": [agi.value_fixed, "450500"]},
    )
    assert result.gate is GateStatus.PASS_WITH_HUMAN
    assert result.escalation is None
    assert get_metrics().get("gate.pass_with_human") >= 1
    assert get_metrics().get("escalation.missing_queue") >= 1

    report = EscalationQueue(tmp_path / "empty_queue").sla_status()
    assert report.zero_pending_suspicious is True
    assert any("zero_pending_suspicious" in a for a in report.alerts)


def test_high_watermark_alert(tmp_path):
    keyring = KeyRing.generate()
    queue = EscalationQueue(tmp_path / "esc")
    pipe = PrismManifestPipeline(keyring, escalation_queue=queue)
    evidence = DualOcrIngestor().ingest_text_package(
        doc_id="d", pages=[SAMPLE], form_type="IRS_FORM_1040", tax_year=2024
    )
    agi = evidence.find_by_anchor("IRS_FORM_1040", 2024, "Line_11_AGI")[0]
    extraction = SpanPointerExtraction(
        fields={
            "agi_usd": SpanPointer(
                span_id=agi.span_id,
                expected_anchor="IRS_FORM_1040|2024|Line_11_AGI",
                expected_tax_year=2024,
            )
        }
    )
    for _ in range(3):
        # Re-sign each run → unique escalation ids
        pipe.run_on_evidence(
            evidence=evidence,
            extraction=extraction,
            candidate_values_by_field={"agi_usd": [agi.value_fixed, "450500"]},
        )
    report = queue.sla_status(max_pending=2)
    assert report.high_watermark_breach is True
    assert report.pending_count >= 3
    assert report.healthy is False


def test_prometheus_sanitizes_dotted_names():
    get_metrics().incr("gate.pass_with_human.reason.anchors_unverified")
    text = get_metrics().to_prometheus()
    assert "prismmanifest_gate_pass_with_human_reason_anchors_unverified" in text
