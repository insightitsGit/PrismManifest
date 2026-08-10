"""Regression tests for 0.3.4 production-hardening gap fixes."""

from __future__ import annotations

import pytest

from prismmanifest.attestation import KeyRing, sign_manifest
from prismmanifest.audit.escalation import EscalationQueue
from prismmanifest.canonicalize import blake3_digit_fingerprint, format_fixed, to_micro_units
from prismmanifest.gate import (
    FileReplayGuard,
    GateError,
    enforce_group3_boundary,
    reset_default_replay_guard_for_tests,
)
from prismmanifest.ingest.dual_ocr import DualOcrIngestor, IngestEngineResult
from prismmanifest.ingest.evidence import EvidenceIndex
from prismmanifest.ops.metrics import MetricsRegistry, get_metrics
from prismmanifest.review_ui.app import ReviewApp, ReviewAuthError
from prismmanifest.schema import (
    FieldClaim,
    GateStatus,
    ParameterManifest,
    ProvenanceSpan,
    QuorumProof,
    VerifyFlags,
)
from prismmanifest.spans.pointers import SpanPointer
from prismmanifest.spans.resolver import SpanGroundedResolver, SpanResolveError


def _signed(keyring: KeyRing, *, gate: GateStatus = GateStatus.PASS) -> ParameterManifest:
    value = "450000.00"
    micro = to_micro_units(value)
    manifest = ParameterManifest(
        dag_id="capital_gains_v3",
        dag_compatibility_hash="a" * 64,
        fields=[
            FieldClaim(
                name="agi_usd",
                value_fixed=format_fixed(value),
                value_fixed_micro=micro,
                unit="USD",
                digit_fingerprint=blake3_digit_fingerprint(value),
                provenance=[
                    ProvenanceSpan(
                        doc_id="t.pdf",
                        page=1,
                        form_anchor="Form 1040, Line 11",
                        tax_year=2024,
                        char_start=0,
                        char_end=7,
                        raw_text="450,000",
                        ocr_confidence=0.99,
                    )
                ],
                method_votes=["llm_a", "regex"],
                verify=VerifyFlags(
                    span_match=True,
                    anchor_match=True,
                    digit_match=True,
                    dual_ocr_consensus=True,
                    rule_ok=True,
                ),
            )
        ],
        quorum=QuorumProof(required_votes=2, obtained_votes=2, disagreements=[]),
        gate=gate,
    )
    return sign_manifest(manifest, keyring)


def test_decide_is_terminal(tmp_path, keyring):
    q = EscalationQueue(tmp_path / "esc")
    m = _signed(keyring, gate=GateStatus.PASS_WITH_HUMAN)
    rec = q.enqueue(m, reason="test")
    q.decide(rec.escalation_id, approve=True, note="once")
    with pytest.raises(ValueError, match="already approved"):
        q.decide(rec.escalation_id, approve=False, note="flip")


def test_soft_slice_rejects_digit_substring(tmp_path):
    pages = ["Form 1040 Tax Year 2024\nLine 11 Adjusted gross income: $450,000.00\n"]
    evidence = DualOcrIngestor().ingest_text_package(
        doc_id="d", pages=pages, form_type="IRS_FORM_1040", tax_year=2024
    )
    agi = evidence.find_by_anchor("IRS_FORM_1040", 2024, "Line_11_AGI")[0]
    # Plant a shorter digit claim that is a substring of the corpus amount.
    bad = EvidenceIndex.make_span(
        span_id=agi.span_id,
        doc_id=agi.doc_id,
        page=agi.page,
        char_start=agi.char_start,
        char_end=agi.char_end,
        raw_text="$45,000",
        ocr_confidence=0.99,
        engine=agi.engine,
        form_type=agi.form_type,
        tax_year=agi.tax_year,
        line_item=agi.line_item,
        label_left=agi.label_left,
    )
    evidence.spans = [bad if s.span_id == agi.span_id else s for s in evidence.spans]
    if hasattr(evidence, "_by_id"):
        evidence._by_id = {s.span_id: s for s in evidence.spans}  # noqa: SLF001
    with pytest.raises(SpanResolveError, match="raw_text not found"):
        SpanGroundedResolver(evidence, strict_span_slice=False).resolve(
            "agi_usd",
            SpanPointer(
                span_id=agi.span_id,
                expected_anchor="IRS_FORM_1040|2024|Line_11_AGI",
                expected_tax_year=2024,
            ),
        )


def test_default_replay_guard_rejects_second_accept(monkeypatch, keyring):
    monkeypatch.delenv("PRISMMANIFEST_REPLAY_GUARD", raising=False)
    monkeypatch.setenv("PRISMMANIFEST_REPLAY_GUARD", "1")
    reset_default_replay_guard_for_tests()
    m = _signed(keyring)
    first = enforce_group3_boundary(m, public_keys=keyring, max_skew_seconds=None)
    assert first.decision.value == "ACCEPT"
    with pytest.raises(GateError, match="replay rejected"):
        enforce_group3_boundary(m, public_keys=keyring, max_skew_seconds=None)
    # Explicit disable still works.
    again = enforce_group3_boundary(
        m, public_keys=keyring, max_skew_seconds=None, replay_guard=False
    )
    assert again.decision.value == "ACCEPT"
    reset_default_replay_guard_for_tests()


def test_file_replay_guard_persists(tmp_path, keyring):
    path = tmp_path / "replay.jsonl"
    g1 = FileReplayGuard(path)
    m = _signed(keyring)
    enforce_group3_boundary(m, public_keys=keyring, max_skew_seconds=None, replay_guard=g1)
    g2 = FileReplayGuard(path)
    with pytest.raises(GateError, match="replay rejected"):
        enforce_group3_boundary(m, public_keys=keyring, max_skew_seconds=None, replay_guard=g2)


def test_review_requires_auth_token(tmp_path, keyring):
    keyring.save(tmp_path / "keys")
    q = EscalationQueue(tmp_path / "esc")
    m = _signed(keyring, gate=GateStatus.PASS_WITH_HUMAN)
    rec = q.enqueue(m, reason="auth")
    app = ReviewApp(q.root, tmp_path / "keys", auth_token="secret-token")
    with pytest.raises(ReviewAuthError):
        app.approve(rec.escalation_id, note="x", enforce=False, auth_token="wrong")
    out = app.approve(rec.escalation_id, note="ok", enforce=False, auth_token="secret-token")
    assert out["status"] == "approved"


def test_zero_pending_suspicious_requires_gate_activity(tmp_path, monkeypatch):
    monkeypatch.setattr("prismmanifest.ops.metrics._GLOBAL", MetricsRegistry())
    monkeypatch.setattr("prismmanifest.audit.escalation.get_metrics", get_metrics)
    q = EscalationQueue(tmp_path / "esc")
    # Fresh CLI-like process: counters zero → not suspicious.
    report = q.sla_status()
    assert report.zero_pending_suspicious is False
    get_metrics().incr("gate.pass_with_human")
    report2 = q.sla_status()
    assert report2.zero_pending_suspicious is True


def test_labeled_engine_b_does_not_false_consensus_on_shared_micro():
    """Labeled B with wrong identity must not consensus via micro-only fallback."""
    pages = [
        "Form 1040\nLine 1 Gross income: $100,000.00\nLine 11 Adjusted gross income: $200,000.00\n"
    ]
    ing = DualOcrIngestor()
    engine_a = ing._engine_text_layer("d", pages, "IRS_FORM_1040", 2024, engine="pdf_text")
    # B only exposes Line_11 but with Line_1's amount (labeled, wrong).
    a_line1 = next(s for s in engine_a.spans if s.line_item == "Line_1_GROSS_INCOME")
    b_wrong = EvidenceIndex.make_span(
        span_id=999,
        doc_id="d",
        page=1,
        char_start=0,
        char_end=len(a_line1.raw_text),
        raw_text=a_line1.raw_text,
        ocr_confidence=0.99,
        engine="layout_ocr",
        form_type="IRS_FORM_1040",
        tax_year=2024,
        line_item="Line_11_AGI",
        label_left="Line_11_AGI",
    )
    engine_b = IngestEngineResult(engine="layout_ocr", spans=[b_wrong], full_text="\n".join(pages))
    merged = ing._merge_consensus("d", engine_a, engine_b, pages)
    line1 = next(s for s in merged.spans if s.line_item == "Line_1_GROSS_INCOME")
    line11 = next(s for s in merged.spans if s.line_item == "Line_11_AGI")
    assert line1.dual_ocr_consensus is False
    assert line11.dual_ocr_consensus is False
