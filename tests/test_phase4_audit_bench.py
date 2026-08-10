from prismmanifest.attestation import KeyRing
from prismmanifest.audit.escalation import EscalationQueue
from prismmanifest.audit.replay import replay_receipt
from prismmanifest.audit.store import AuditStore
from prismmanifest.bench.runner import run_financepackbench
from prismmanifest.gate import GateDecision, enforce_group3_boundary
from prismmanifest.ingest.dual_ocr import DualOcrIngestor
from prismmanifest.schema import GateStatus
from prismmanifest.spans.pointers import SpanPointer, SpanPointerExtraction
from prismmanifest.verification.pipeline import PrismManifestPipeline


def test_audit_store_and_replay(tmp_path):
    keyring = KeyRing.generate()
    pipe = PrismManifestPipeline(keyring)
    pages = [
        "Form 1040 Tax Year 2024\nLine 11 Adjusted gross income: $450,000.00\nLine 1 Gross income: $470,000.00\n"
    ]
    index = DualOcrIngestor().ingest_text_package(
        doc_id="pack.txt", pages=pages, form_type="IRS_FORM_1040", tax_year=2024
    )
    agi = index.find_by_anchor("IRS_FORM_1040", 2024, "Line_11_AGI")[0]
    result = pipe.run_on_evidence(
        evidence=index,
        extraction=SpanPointerExtraction(
            {
                "agi_usd": SpanPointer(
                    span_id=agi.span_id,
                    expected_anchor="IRS_FORM_1040|2024|Line_11_AGI",
                    expected_tax_year=2024,
                )
            }
        ),
    )
    store = AuditStore(tmp_path / "audit")
    rec = store.persist(
        result.manifest,
        source_corpus=index.raw_corpus,
        result_receipt={"ok": True},
        package_id="demo",
    )
    report = replay_receipt(store, rec.receipt_id, keyring=keyring)
    assert report.attestation_ok
    assert report.highlights
    assert all(h.bit_identical for h in report.highlights)

    decision = enforce_group3_boundary(result.manifest, public_keys=keyring)
    assert decision.decision is GateDecision.ACCEPT


def test_escalation_queue(tmp_path):
    keyring = KeyRing.generate()
    pipe = PrismManifestPipeline(keyring)
    pages = [
        "Form 1040 Tax Year 2024\nLine 11 Adjusted gross income: $450,000.00\nPrevious year's income: $45,000.00\n"
    ]
    index = DualOcrIngestor().ingest_text_package(
        doc_id="pack.txt", pages=pages, form_type="IRS_FORM_1040", tax_year=2024
    )
    prior = [s for s in index.spans if s.line_item == "PRIOR_YEAR_INCOME"][0]
    result = pipe.run_on_evidence(
        evidence=index,
        extraction=SpanPointerExtraction(
            {
                "agi_usd": SpanPointer(
                    span_id=prior.span_id,
                    expected_anchor="IRS_FORM_1040|2024|Line_11_AGI",
                    expected_tax_year=2024,
                )
            }
        ),
    )
    assert result.gate is GateStatus.PASS_WITH_HUMAN
    q = EscalationQueue(tmp_path / "esc")
    rec = q.enqueue(result.manifest, reason="anchor mismatch")
    assert q.list_pending()
    decided = q.decide(rec.escalation_id, approve=True, note="ok")
    assert decided.status == "approved"


def test_financepackbench_planted_zero_false_accept():
    report = run_financepackbench(n_packages=30, include_planted=True, check_cuda_parity=True)
    assert report.planted_false_accepts == 0
    assert report.cuda_parity_mismatches == 0
    assert report.planted_total == 11  # includes inert + followed prompt-injection pair
