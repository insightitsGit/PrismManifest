import pytest

from prismmanifest.attestation import KeyRing
from prismmanifest.ingest.dual_ocr import DualOcrIngestor
from prismmanifest.spans.grammar import SpanIdGrammarMask
from prismmanifest.spans.pointers import SpanPointer, SpanPointerExtraction
from prismmanifest.spans.resolver import SpanGroundedResolver, SpanResolveError
from prismmanifest.verification.pipeline import PrismManifestPipeline
from prismmanifest.schema import GateStatus

SAMPLE = """Form 1040 Tax Year 2024
Line 1 Gross income: $470,000.00
Line 11 Adjusted gross income: $450,000.00
Previous year's income: $45,000.00
"""


def test_span_pointer_forbids_generative_numbers():
    with pytest.raises(ValueError):
        SpanPointer.from_dict({"value": 450000, "expected_anchor": "x"})


def test_resolver_grounds_agi():
    index = DualOcrIngestor().ingest_text_package(
        doc_id="d", pages=[SAMPLE], form_type="IRS_FORM_1040", tax_year=2024
    )
    agi = index.find_by_anchor("IRS_FORM_1040", 2024, "Line_11_AGI")[0]
    resolved = SpanGroundedResolver(index).resolve(
        "agi_usd",
        SpanPointer(
            span_id=agi.span_id,
            expected_anchor="IRS_FORM_1040|2024|Line_11_AGI",
            expected_tax_year=2024,
        ),
    )
    assert resolved.value_fixed_micro == 450000 * 1_000_000
    assert resolved.anchor_match is True


def test_hallucinated_span_refused():
    index = DualOcrIngestor().ingest_text_package(
        doc_id="d", pages=[SAMPLE], form_type="IRS_FORM_1040", tax_year=2024
    )
    with pytest.raises(SpanResolveError):
        SpanGroundedResolver(index).resolve(
            "agi_usd",
            SpanPointer(span_id=999999, expected_anchor="IRS_FORM_1040|2024|Line_11_AGI"),
        )


def test_grammar_mask_only_valid_ids():
    index = DualOcrIngestor().ingest_text_package(
        doc_id="d", pages=[SAMPLE], form_type="IRS_FORM_1040", tax_year=2024
    )
    mask = SpanIdGrammarMask(index)
    assert mask.allows(index.spans[0].span_id)
    assert not mask.allows(999999)
    schema = mask.json_schema_fragment()
    assert index.spans[0].span_id in schema["additionalProperties"]["properties"]["span_id"]["enum"]


def test_pipeline_pass_on_honest_extract():
    keyring = KeyRing.generate()
    pipe = PrismManifestPipeline(keyring)
    index = DualOcrIngestor().ingest_text_package(
        doc_id="d", pages=[SAMPLE], form_type="IRS_FORM_1040", tax_year=2024
    )
    agi = index.find_by_anchor("IRS_FORM_1040", 2024, "Line_11_AGI")[0]
    result = pipe.run_on_evidence(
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
    assert result.gate is GateStatus.PASS
    assert result.manifest.attestation.signature_base64
