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
