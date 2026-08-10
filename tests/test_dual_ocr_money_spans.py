"""Regression: dual-OCR must not emit junk FORM/TAX_YEAR/LINE money spans."""

from prismmanifest.ingest import DualOcrIngestor

SAMPLE_1040 = (
    "Form 1040 Tax Year 2024\n"
    "Line 11 Adjusted gross income: $450,000.00\n"
    "Line 1 Gross income: $470,000.00\n"
    "Previous year's income: $45,000.00\n"
)

_JUNK_LINE_ITEMS = {"FORM", "TAX_YEAR", "LINE", "YEAR", "PAGE"}


def test_sample_1040_has_no_junk_money_spans():
    ev = DualOcrIngestor().ingest_text_package(
        doc_id="t",
        pages=[SAMPLE_1040],
        form_type="IRS_FORM_1040",
        tax_year=2024,
    )
    pairs = [(s.line_item, s.raw_text) for s in ev.spans]
    junk = [
        (li, raw)
        for li, raw in pairs
        if (li or "").upper() in _JUNK_LINE_ITEMS
        or (li or "").upper().startswith("LINE_")
        and (li or "").upper()
        in {"LINE_1", "LINE_11", "LINE_1040", "LINE_2024"}
    ]
    # Explicit chrome labels from the handoff repro
    assert not any(li in {"FORM", "TAX_YEAR", "LINE"} for li, _ in pairs), pairs
    assert not any(raw in {"104", "202", "1", "11"} for _, raw in pairs), pairs
    assert junk == [], pairs

    line_items = {s.line_item for s in ev.spans}
    assert "Line_11_AGI" in line_items
    assert "Line_1_GROSS_INCOME" in line_items
    assert "PRIOR_YEAR_INCOME" in line_items

    micros = {s.line_item: s.canonical_micro for s in ev.spans}
    assert micros["Line_11_AGI"] == 450_000 * 1_000_000
    assert micros["Line_1_GROSS_INCOME"] == 470_000 * 1_000_000
    assert micros["PRIOR_YEAR_INCOME"] == 45_000 * 1_000_000


def test_handoff_repro_page_only_real_money_fields():
    """Exact repro from QA_BUGS_AND_MISSING_FEATURES.md BUG-1."""
    ev = DualOcrIngestor().ingest_text_package(
        doc_id="t",
        pages=["Form 1040 Tax Year 2024\nLine 11 Adjusted gross income: $450,000.00\n"],
        form_type="IRS_FORM_1040",
        tax_year=2024,
    )
    pairs = [(s.line_item, s.raw_text) for s in ev.spans]
    assert pairs == [("Line_11_AGI", "$450,000.00")], pairs
