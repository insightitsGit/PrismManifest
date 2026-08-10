"""Enterprise policy: strict anchors, soft span-slice, escalation SLA."""

from __future__ import annotations

import logging
import time
from dataclasses import replace

import numpy as np
import pytest

from prismmanifest.attestation import KeyRing
from prismmanifest.audit.escalation import EscalationQueue
from prismmanifest.cuda.verify_core import GateCode, GateVerifyInput, verify_gate_host
from prismmanifest.ingest.dual_ocr import DualOcrIngestor
from prismmanifest.ops.metrics import MetricsRegistry, get_metrics
from prismmanifest.quorum import QuorumInputs, decide_gate_status
from prismmanifest.schema import GateStatus
from prismmanifest.spans.pointers import SpanPointer, SpanPointerExtraction
from prismmanifest.spans.resolver import SpanGroundedResolver, SpanResolveError
from prismmanifest.verification.pipeline import PrismManifestPipeline

SAMPLE = """Form 1040 Tax Year 2024
Line 1 Gross income: $470,000.00
Line 11 Adjusted gross income: $450,000.00
Previous year's income: $45,000.00
"""


@pytest.fixture(autouse=True)
def _clear_policy_env(monkeypatch):
    monkeypatch.delenv("PRISMMANIFEST_STRICT_ANCHORS", raising=False)
    monkeypatch.delenv("PRISMMANIFEST_STRICT_SPAN_SLICE", raising=False)
    monkeypatch.delenv("PRISMMANIFEST_ESCALATION_SLA_SECONDS", raising=False)


def test_strict_anchors_refuses():
    status = decide_gate_status(
        QuorumInputs(
            candidate_values=["450000"],
            ocr_confidence=0.99,
            span_grounded=True,
            anchors_verified=False,
        ),
        strict_anchors=True,
    )
    assert status is GateStatus.REFUSE


def test_default_anchors_still_pass_with_human():
    status = decide_gate_status(
        QuorumInputs(
            candidate_values=["450000"],
            ocr_confidence=0.99,
            span_grounded=True,
            anchors_verified=False,
        ),
        strict_anchors=False,
    )
    assert status is GateStatus.PASS_WITH_HUMAN


def test_soft_slice_demotes_to_human():
    status = decide_gate_status(
        QuorumInputs(
            candidate_values=["450000"],
            ocr_confidence=0.99,
            span_grounded=True,
            anchors_verified=True,
            corpus_slice_soft=True,
        )
    )
    assert status is GateStatus.PASS_WITH_HUMAN


def test_pipeline_strict_anchors_and_metrics(tmp_path, monkeypatch):
    keyring = KeyRing.generate()
    queue = EscalationQueue(tmp_path / "esc")
    # Reset global metrics for assertion
    monkeypatch.setattr("prismmanifest.ops.metrics._GLOBAL", MetricsRegistry())
    monkeypatch.setattr("prismmanifest.verification.pipeline.get_metrics", get_metrics)
    monkeypatch.setattr("prismmanifest.audit.escalation.get_metrics", get_metrics)

    pipe = PrismManifestPipeline(keyring, escalation_queue=queue, strict_anchors=True)
    evidence = DualOcrIngestor().ingest_text_package(
        doc_id="d", pages=[SAMPLE], form_type="IRS_FORM_1040", tax_year=2024
    )
    agi = evidence.find_by_anchor("IRS_FORM_1040", 2024, "Line_11_AGI")[0]
    # Wrong expected line → anchors_verified=False
    result = pipe.run_on_evidence(
        evidence=evidence,
        extraction=SpanPointerExtraction(
            fields={
                "agi_usd": SpanPointer(
                    span_id=agi.span_id,
                    expected_anchor="IRS_FORM_1040|2024|Line_1_Wages",
                    expected_tax_year=2024,
                )
            }
        ),
    )
    assert result.gate is GateStatus.REFUSE
    assert result.details["strict_anchors"] is True
    assert result.details["anchors_unverified_fields"]
    assert get_metrics().counters.get("anchors_unverified", 0) >= 1
    assert get_metrics().counters.get("anchors_unverified_field:agi_usd", 0) >= 1


def test_resolver_logs_soft_slice(caplog, monkeypatch):
    monkeypatch.setattr("prismmanifest.ops.metrics._GLOBAL", MetricsRegistry())
    monkeypatch.setattr("prismmanifest.spans.resolver.get_metrics", get_metrics)

    evidence = DualOcrIngestor().ingest_text_package(
        doc_id="d", pages=[SAMPLE], form_type="IRS_FORM_1040", tax_year=2024
    )
    agi = evidence.find_by_anchor("IRS_FORM_1040", 2024, "Line_11_AGI")[0]
    # Corrupt raw_text so exact slice match fails but digits remain in slice.
    soft_span = replace(
        agi,
        raw_text="$450,000.00 USD",
        source_bytes=b"$450,000.00 USD",
    )
    evidence.spans = [soft_span if s.span_id == agi.span_id else s for s in evidence.spans]
    # Rebuild by_id index if needed
    if hasattr(evidence, "_by_id"):
        evidence._by_id = {s.span_id: s for s in evidence.spans}  # noqa: SLF001

    with caplog.at_level(logging.WARNING, logger="prismmanifest.spans.resolver"):
        resolved = SpanGroundedResolver(evidence, strict_span_slice=False).resolve(
            "agi_usd",
            SpanPointer(
                span_id=agi.span_id,
                expected_anchor="IRS_FORM_1040|2024|Line_11_AGI",
                expected_tax_year=2024,
            ),
        )
    assert resolved.corpus_slice_soft is True
    assert "span_slice_soft" in caplog.text
    assert get_metrics().counters.get("span_slice_soft", 0) >= 1

    with pytest.raises(SpanResolveError, match="soft corpus-slice"):
        SpanGroundedResolver(evidence, strict_span_slice=True).resolve(
            "agi_usd",
            SpanPointer(
                span_id=agi.span_id,
                expected_anchor="IRS_FORM_1040|2024|Line_11_AGI",
                expected_tax_year=2024,
            ),
        )


def test_escalation_sla_breach(tmp_path, monkeypatch):
    monkeypatch.setattr("prismmanifest.ops.metrics._GLOBAL", MetricsRegistry())
    monkeypatch.setattr("prismmanifest.audit.escalation.get_metrics", get_metrics)

    keyring = KeyRing.generate()
    queue = EscalationQueue(tmp_path / "esc")
    pipe = PrismManifestPipeline(keyring, escalation_queue=queue)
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
    assert result.escalation is not None

    # Backdate created_at to force SLA breach
    rows = queue._all()  # noqa: SLF001
    rows[0].created_at_unix = int(time.time()) - 10_000
    path = queue._path  # noqa: SLF001
    import json
    from dataclasses import asdict

    path.write_text(json.dumps(asdict(rows[0])) + "\n", encoding="utf-8")

    report = queue.sla_status(max_age_seconds=60)
    assert report.within_sla is False
    assert report.pending_count == 1
    assert report.breached_ids
    assert get_metrics().counters.get("escalation_pending", 0) >= 0
    refreshed = queue.refresh_metrics(max_age_seconds=60)
    assert refreshed.within_sla is False
    assert get_metrics().counters.get("escalation_sla_breached", 0) == 1


def test_cuda_host_strict_anchors_parity():
    micro = 450_000 * 1_000_000
    fp = 12345
    base = dict(
        disagreement_micro=np.array([0], dtype=np.int64),
        ocr_confidence=np.array([0.99], dtype=np.float64),
        span_grounded=np.array([1], dtype=np.uint8),
        anchors_verified=np.array([0], dtype=np.uint8),
        plausibility_ok=np.array([1], dtype=np.uint8),
        evidence_micro=np.array([micro], dtype=np.int64),
        evidence_fp_prefix=np.array([fp], dtype=np.uint64),
        query_micro=np.array([micro], dtype=np.int64),
        query_fp_prefix=np.array([fp], dtype=np.uint64),
    )
    soft = verify_gate_host(GateVerifyInput(**base, strict_anchors=False))
    hard = verify_gate_host(GateVerifyInput(**base, strict_anchors=True))
    assert soft.gate is GateCode.PASS_WITH_HUMAN
    assert hard.gate is GateCode.REFUSE
