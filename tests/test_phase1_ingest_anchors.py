from prismmanifest.anchors.ontology import AnchorCatalog
from prismmanifest.anchors.parser import FormLayoutAnchorParser
from prismmanifest.ingest.dual_ocr import DualOcrIngestor


SAMPLE_1040 = """Form 1040 U.S. Individual Income Tax Return Tax Year 2024
Line 1 Gross income: $470,000.00
Line 11 Adjusted gross income: $450,000.00
Previous year's income: $45,000.00
"""


def test_dual_ocr_consensus_and_floor():
    ingestor = DualOcrIngestor()
    index = ingestor.ingest_text_package(
        doc_id="t.pdf",
        pages=[SAMPLE_1040],
        form_type="IRS_FORM_1040",
        tax_year=2024,
    )
    assert index.spans
    agi = [s for s in index.spans if s.line_item == "Line_11_AGI"]
    assert agi
    assert agi[0].dual_ocr_consensus is True
    assert agi[0].ocr_confidence >= 0.98
    assert agi[0].canonical_micro == 450000 * 1_000_000


def test_ocr_noise_breaks_consensus():
    ingestor = DualOcrIngestor()
    index = ingestor.ingest_text_package(
        doc_id="t.pdf",
        pages=[SAMPLE_1040],
        form_type="IRS_FORM_1040",
        tax_year=2024,
        engine_b_noise=0.1,
    )
    assert any(not s.dual_ocr_consensus or s.ocr_confidence < 0.98 for s in index.spans)


def test_anchor_parser_assigns_agi():
    ingestor = DualOcrIngestor()
    index = ingestor.ingest_text_package(
        doc_id="t.pdf",
        pages=[SAMPLE_1040],
        form_type="IRS_FORM_1040",
        tax_year=2024,
    )
    parser = FormLayoutAnchorParser(AnchorCatalog.irs_1040_default(2024))
    matches = parser.assign_anchors(index)
    assert any(m.anchor.line_item == "Line_11_AGI" for m in matches)
