"""FEAT-2 auto-escalation, FEAT-3 intent router, FEAT-4 freshness/replay."""

from __future__ import annotations

import time

import pytest

from prismmanifest.attestation import sign_manifest
from prismmanifest.audit.escalation import EscalationQueue
from prismmanifest.gate import (
    GateDecision,
    GateError,
    ReplayGuard,
    enforce_group3_boundary,
)
from prismmanifest.router import DocumentPackage, IntentRouter
from prismmanifest.schema import GateStatus
from prismmanifest.spans.pointers import SpanPointer, SpanPointerExtraction
from prismmanifest.verification.pipeline import PrismManifestPipeline

SAMPLE = """Form 1040 Tax Year 2024
Line 1 Gross income: $470,000.00
Line 11 Adjusted gross income: $450,000.00
Previous year's income: $45,000.00
"""


def test_feat2_auto_enqueue_pass_with_human(tmp_path, keyring):
    queue = EscalationQueue(tmp_path / "esc")
    pipeline = PrismManifestPipeline(keyring, escalation_queue=queue)
    # Force immaterial disagreement → PASS_WITH_HUMAN
    index_pages = [SAMPLE]
    # Build via run_on_pages with candidate disagreement <$1k
    from prismmanifest.ingest import DualOcrIngestor

    evidence = DualOcrIngestor().ingest_text_package(
        doc_id="t", pages=index_pages, form_type="IRS_FORM_1040", tax_year=2024
    )
    agi = [s for s in evidence.spans if s.line_item == "Line_11_AGI"][0]
    extraction = SpanPointerExtraction(
        fields={
            "agi_usd": SpanPointer(
                span_id=agi.span_id,
                expected_anchor="IRS_FORM_1040|2024|Line_11_AGI",
                expected_tax_year=2024,
            )
        }
    )
    result = pipeline.run_on_evidence(
        evidence=evidence,
        extraction=extraction,
        candidate_values_by_field={"agi_usd": [agi.value_fixed, "450500"]},  # $500 immaterial
    )
    assert result.gate is GateStatus.PASS_WITH_HUMAN
    assert result.escalation is not None
    assert result.escalation.status == "pending"
    pending = queue.list_pending()
    assert len(pending) == 1
    assert pending[0].escalation_id == result.escalation.escalation_id


def test_feat3_intent_router_callable_api():
    router = IntentRouter()
    package = DocumentPackage(doc_id="d", pages=[SAMPLE], form_type="IRS_FORM_1040", tax_year=2024)
    planned = router.plan(package)
    assert planned.ingest.package.doc_id == "d"
    assert planned.extractor.kind.value == "extractor"
    result = router.run(package)
    assert result.evidence.spans
    assert "agi_usd" in result.extraction.fields


def test_feat4_stale_manifest_rejected(sample_manifest, keyring):
    with pytest.raises(GateError, match="freshness"):
        enforce_group3_boundary(
            sample_manifest,
            public_keys=keyring,
            now_unix=int(time.time()) + 10_000,
            max_skew_seconds=300,
        )


def test_feat4_replay_rejected(sample_manifest, keyring):
    guard = ReplayGuard()
    first = enforce_group3_boundary(
        sample_manifest, public_keys=keyring, replay_guard=guard, max_skew_seconds=3600
    )
    assert first.decision is GateDecision.ACCEPT
    with pytest.raises(GateError, match="replay"):
        enforce_group3_boundary(
            sample_manifest, public_keys=keyring, replay_guard=guard, max_skew_seconds=3600
        )


def test_feat4_fresh_accept(sample_manifest, keyring):
    result = enforce_group3_boundary(
        sample_manifest,
        public_keys=keyring,
        now_unix=sample_manifest.attestation.signed_at_unix,
        max_skew_seconds=300,
    )
    assert result.decision is GateDecision.ACCEPT
