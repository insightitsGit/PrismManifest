"""BUG-4 digit_drop attack behavior; BUG-5 independent Engine B."""

from __future__ import annotations

from prismmanifest.bench.corpus import FinancePackBench, PlantedError
from prismmanifest.bench.runner import _build_attack_extraction, _build_honest_extraction, run_financepackbench
from prismmanifest.attestation import KeyRing
from prismmanifest.ingest import DualOcrIngestor
from prismmanifest.verification.pipeline import PrismManifestPipeline


SAMPLE = """Form 1040 Tax Year 2024
Line 1 Gross income: $470,000.00
Line 11 Adjusted gross income: $450,000.00
Previous year's income: $45,000.00
"""


def test_bug4_digit_drop_is_real_digit_drop():
    bench = FinancePackBench()
    planted = [p for p in bench.iter_planted() if p.planted_error is PlantedError.DIGIT_DROP]
    assert planted
    pkg = planted[0]
    assert pkg.attack.get("mode") == "digit_drop"
    keyring = KeyRing.generate("digit-drop")
    pipeline = PrismManifestPipeline(keyring)
    evidence, honest = _build_honest_extraction(pipeline, pkg)
    attack_ext, candidates = _build_attack_extraction(evidence, pkg, honest)
    assert "agi_usd" in candidates
    # Honest value and digit-dropped candidate both present
    vals = candidates["agi_usd"]
    assert len(vals) == 2
    # Dropped candidate has fewer digits than the grounded raw amount
    span = evidence.by_id(attack_ext.fields["agi_usd"].span_id)
    honest_digits = "".join(ch for ch in span.raw_text if ch.isdigit())
    dropped = [v for v in vals if str(v) != span.value_fixed]
    assert dropped
    dropped_digits = "".join(ch for ch in str(dropped[0]) if ch.isdigit())
    assert len(dropped_digits) == len(honest_digits) - 1


def test_bug4_planted_suite_still_zero_false_accepts():
    report = run_financepackbench(n_packages=20, include_planted=True, check_cuda_parity=True)
    assert report.planted_false_accepts == 0
    digit = [d for d in report.details if d.get("error") == "digit_drop"]
    assert digit
    assert all(d["gate"] == "REFUSE" for d in digit)


def test_bug5_engines_agree_clean_disagree_noise():
    ingestor = DualOcrIngestor()
    clean = ingestor.ingest_text_package(
        doc_id="c", pages=[SAMPLE], form_type="IRS_FORM_1040", tax_year=2024
    )
    assert clean.spans
    assert all(s.dual_ocr_consensus for s in clean.spans if s.line_item == "Line_11_AGI")

    noisy = ingestor.ingest_text_package(
        doc_id="n",
        pages=[SAMPLE],
        form_type="IRS_FORM_1040",
        tax_year=2024,
        engine_b_noise=0.1,
    )
    assert any(not s.dual_ocr_consensus or s.ocr_confidence < 0.98 for s in noisy.spans)

    # Engine B path must not be a lightly mutated clone: offsets/confidence differ on clean path.
    a = ingestor._engine_text_layer("x", [SAMPLE], "IRS_FORM_1040", 2024, engine="pdf_text")
    b = ingestor._layout_retokenize("x", [SAMPLE], "IRS_FORM_1040", 2024, engine="layout_ocr")
    assert a.spans and b.spans
    assert a.full_text != b.full_text  # independent corpus / offsets
    assert b.full_text.startswith("<<layout_ocr:")
    # Same money micros, different engine metadata
    a_agi = [s for s in a.spans if s.line_item == "Line_11_AGI"][0]
    b_agi = [s for s in b.spans if s.line_item == "Line_11_AGI"][0]
    assert a_agi.canonical_micro == b_agi.canonical_micro
    assert a_agi.char_start != b_agi.char_start
    assert a_agi.ocr_confidence != b_agi.ocr_confidence


def test_unlabeled_engine_b_still_consenses_unique_micro():
    """Regression: raw Tesseract-style B spans (no line_item) must not demote clean docs."""
    from prismmanifest.ingest.evidence import EvidenceIndex
    from prismmanifest.ingest.dual_ocr import IngestEngineResult

    ingestor = DualOcrIngestor()
    engine_a = ingestor._engine_text_layer(
        "d", [SAMPLE], "IRS_FORM_1040", 2024, engine="pdf_text"
    )
    # Simulate pre-fix Engine B: amounts only, empty line_item/label (Tesseract path).
    unlabeled = []
    for i, a in enumerate(engine_a.spans):
        unlabeled.append(
            EvidenceIndex.make_span(
                span_id=20_000 + i,
                doc_id="d",
                page=a.page,
                char_start=0,
                char_end=len(a.raw_text),
                raw_text=a.raw_text,
                ocr_confidence=0.99,
                engine="tesseract_ocr",
                form_type=a.form_type,
                tax_year=a.tax_year,
                line_item="",
                label_left="",
            )
        )
    engine_b = IngestEngineResult(engine="tesseract_ocr", spans=unlabeled, full_text=SAMPLE)
    merged = ingestor._merge_consensus("d", engine_a, engine_b, [SAMPLE])
    agi = [s for s in merged.spans if s.line_item == "Line_11_AGI"]
    assert agi
    assert agi[0].dual_ocr_consensus is True
    assert agi[0].ocr_confidence >= 0.98


def _fake_tess_spans(doc_id, pages, form_type, tax_year, *, conf: float):
    from prismmanifest.ingest.evidence import EvidenceIndex

    return [
        EvidenceIndex.make_span(
            span_id=99,
            doc_id=doc_id,
            page=1,
            char_start=0,
            char_end=11,
            raw_text="$450,000.00",
            ocr_confidence=conf,
            engine="tesseract_ocr",
            form_type=form_type,
            tax_year=tax_year,
            line_item="",
            label_left="",
        ),
        EvidenceIndex.make_span(
            span_id=100,
            doc_id=doc_id,
            page=1,
            char_start=0,
            char_end=11,
            raw_text="$470,000.00",
            ocr_confidence=conf,
            engine="tesseract_ocr",
            form_type=form_type,
            tax_year=tax_year,
            line_item="",
            label_left="",
        ),
        EvidenceIndex.make_span(
            span_id=101,
            doc_id=doc_id,
            page=1,
            char_start=0,
            char_end=10,
            raw_text="$45,000.00",
            ocr_confidence=conf,
            engine="tesseract_ocr",
            form_type=form_type,
            tax_year=tax_year,
            line_item="",
            label_left="",
        ),
    ]


def test_tesseract_corroboration_does_not_min_confidence(monkeypatch):
    """Agreeing Tesseract must not drag layout conf below the OCR floor (PIL render trap)."""
    from prismmanifest.attestation import KeyRing
    from prismmanifest.schema import GateStatus
    from prismmanifest.spans.pointers import SpanPointer, SpanPointerExtraction
    from prismmanifest.verification.pipeline import PrismManifestPipeline

    ingestor = DualOcrIngestor(use_tesseract=True)
    monkeypatch.setattr(
        ingestor,
        "_try_tesseract",
        lambda doc_id, pages, form_type, tax_year: _fake_tess_spans(
            doc_id, pages, form_type, tax_year, conf=0.77
        ),
    )
    index = ingestor.ingest_text_package(
        doc_id="d", pages=[SAMPLE], form_type="IRS_FORM_1040", tax_year=2024
    )
    agi = [s for s in index.spans if s.line_item == "Line_11_AGI"]
    assert agi
    assert agi[0].dual_ocr_consensus is True
    assert agi[0].ocr_confidence >= 0.98
    # Merge always labels engine dual_ocr_merged; corroboration must not min()-drag conf.

    result = PrismManifestPipeline(KeyRing.generate()).run_on_evidence(
        evidence=index,
        extraction=SpanPointerExtraction(
            fields={
                "agi_usd": SpanPointer(
                    span_id=agi[0].span_id,
                    expected_anchor="IRS_FORM_1040|2024|Line_11_AGI",
                    expected_tax_year=2024,
                )
            }
        ),
    )
    assert result.gate is GateStatus.PASS


def test_gate_outcome_identical_with_and_without_tesseract(monkeypatch):
    """Determinism bar: optional pytesseract must not change gate status on clean text."""
    from prismmanifest.attestation import KeyRing
    from prismmanifest.spans.pointers import SpanPointer, SpanPointerExtraction
    from prismmanifest.verification.pipeline import PrismManifestPipeline

    def _run(ingestor: DualOcrIngestor):
        index = ingestor.ingest_text_package(
            doc_id="d", pages=[SAMPLE], form_type="IRS_FORM_1040", tax_year=2024
        )
        agi = next(s for s in index.spans if s.line_item == "Line_11_AGI")
        result = PrismManifestPipeline(KeyRing.generate()).run_on_evidence(
            evidence=index,
            extraction=SpanPointerExtraction(
                fields={
                    "agi_usd": SpanPointer(
                        span_id=agi.span_id,
                        expected_anchor="IRS_FORM_1040|2024|Line_11_AGI",
                        expected_tax_year=2024,
                    )
                }
            ),
        )
        return result.gate, agi.dual_ocr_consensus, agi.ocr_confidence >= 0.98

    without = DualOcrIngestor(use_tesseract=False)
    monkeypatch.setattr(without, "_try_tesseract", lambda *a, **k: (_ for _ in ()).throw(AssertionError("tess must not run")))
    gate_a, cons_a, floor_a = _run(without)

    with_tess = DualOcrIngestor(use_tesseract=True)
    monkeypatch.setattr(
        with_tess,
        "_try_tesseract",
        lambda doc_id, pages, form_type, tax_year: _fake_tess_spans(
            doc_id, pages, form_type, tax_year, conf=0.77
        ),
    )
    gate_b, cons_b, floor_b = _run(with_tess)

    assert gate_a == gate_b
    assert cons_a is cons_b is True
    assert floor_a is floor_b is True
