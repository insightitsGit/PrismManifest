"""Human review UI (stdlib HTTP) product path."""

from __future__ import annotations

import urllib.parse
import urllib.request

from prismmanifest.audit.escalation import EscalationQueue
from prismmanifest.gate import GateDecision, make_human_approval_token
from prismmanifest.ingest.dual_ocr import DualOcrIngestor
from prismmanifest.review_ui.app import ReviewApp, start_background_server
from prismmanifest.schema import GateStatus
from prismmanifest.spans.pointers import SpanPointer, SpanPointerExtraction
from prismmanifest.verification.pipeline import PrismManifestPipeline


SAMPLE = """Form 1040 Tax Year 2024
Line 1 Gross income: $470,000.00
Line 11 Adjusted gross income: $450,000.00
"""


def _enqueue_pwh(tmp_path, keyring):
    queue = EscalationQueue(tmp_path / "esc")
    pipeline = PrismManifestPipeline(keyring, escalation_queue=queue)
    evidence = DualOcrIngestor().ingest_text_package(
        doc_id="t", pages=[SAMPLE], form_type="IRS_FORM_1040", tax_year=2024
    )
    agi = next(s for s in evidence.spans if s.line_item == "Line_11_AGI")
    result = pipeline.run_on_evidence(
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
    return queue, result


def test_review_app_approve_mints_token_and_enforces(tmp_path, keyring):
    keyring.save(tmp_path / "keys")
    queue, result = _enqueue_pwh(tmp_path, keyring)
    app = ReviewApp(queue.root, tmp_path / "keys", allow_unauthenticated=True)
    pending = app.get_pending()
    assert len(pending) == 1
    esc_id = pending[0].escalation_id

    out = app.approve(esc_id, note="looks ok", enforce=True)
    assert out["status"] == "approved"
    assert out["human_approval_token"]
    assert out["enforce"]["accepted"] is True
    assert out["enforce"]["decision"] == GateDecision.ACCEPT.value

    expected = make_human_approval_token(result.manifest, keyring)
    assert out["human_approval_token"] == expected
    assert not app.get_pending()


def test_review_app_reject(tmp_path, keyring):
    keyring.save(tmp_path / "keys")
    queue, _result = _enqueue_pwh(tmp_path, keyring)
    app = ReviewApp(queue.root, tmp_path / "keys", allow_unauthenticated=True)
    esc_id = app.get_pending()[0].escalation_id
    out = app.reject(esc_id, note="bad extract")
    assert out["status"] == "rejected"
    assert not app.get_pending()


def test_review_ui_http_list_approve(tmp_path, keyring):
    keyring.save(tmp_path / "keys")
    queue, _result = _enqueue_pwh(tmp_path, keyring)
    server, base, _app = start_background_server(queue.root, tmp_path / "keys", port=0)
    try:
        with urllib.request.urlopen(base + "/", timeout=5) as resp:
            html = resp.read().decode("utf-8")
        assert "Pending escalations" in html
        assert "esc-" in html

        esc_id = queue.list_pending()[0].escalation_id
        with urllib.request.urlopen(base + f"/item?id={urllib.parse.quote(esc_id)}", timeout=5) as resp:
            detail = resp.read().decode("utf-8")
        assert "PASS_WITH_HUMAN" in detail
        assert "agi_usd" in detail or "Adjusted" in detail or "Fields" in detail

        body = urllib.parse.urlencode(
            {
                "id": esc_id,
                "note": "http approve",
                "action": "approve",
                "enforce": "1",
            }
        ).encode()
        req = urllib.request.Request(
            base + "/decide",
            data=body,
            method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            result_html = resp.read().decode("utf-8")
        assert "approved" in result_html.lower() or "Decision recorded" in result_html
        assert "Human approval token" in result_html
        assert "ACCEPT" in result_html
        assert not queue.list_pending()
    finally:
        server.shutdown()
        server.server_close()


def test_review_ui_http_reject(tmp_path, keyring):
    keyring.save(tmp_path / "keys")
    queue, _result = _enqueue_pwh(tmp_path, keyring)
    server, base, _app = start_background_server(queue.root, tmp_path / "keys", port=0)
    try:
        esc_id = queue.list_pending()[0].escalation_id
        body = urllib.parse.urlencode(
            {"id": esc_id, "note": "nope", "action": "reject"}
        ).encode()
        req = urllib.request.Request(
            base + "/decide",
            data=body,
            method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            html = resp.read().decode("utf-8")
        assert "rejected" in html.lower() or "Decision recorded" in html
        assert not queue.list_pending()
    finally:
        server.shutdown()
        server.server_close()
