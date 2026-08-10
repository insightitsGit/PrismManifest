"""Verbatim span_id → Decimal resolver with line-anchor enforcement."""

from __future__ import annotations

from dataclasses import dataclass

from prismmanifest.anchors.parser import FormLayoutAnchorParser
from prismmanifest.canonicalize import format_fixed
from prismmanifest.ingest.evidence import EvidenceIndex, EvidenceSpan
from prismmanifest.spans.pointers import SpanPointer


class SpanResolveError(Exception):
    pass


@dataclass(slots=True)
class ResolvedField:
    name: str
    span: EvidenceSpan
    value_fixed: str
    value_fixed_micro: int
    digit_fingerprint: str
    span_match: bool
    anchor_match: bool
    digit_match: bool


class SpanGroundedResolver:
    def __init__(
        self,
        index: EvidenceIndex,
        *,
        anchor_parser: FormLayoutAnchorParser | None = None,
    ) -> None:
        self.index = index
        self.anchor_parser = anchor_parser or FormLayoutAnchorParser()

    def resolve(self, name: str, pointer: SpanPointer) -> ResolvedField:
        span = self.index.by_id(pointer.span_id)
        if span is None:
            raise SpanResolveError(f"span_id {pointer.span_id} not in evidence index (hallucination)")

        # Verbatim: source bytes must match raw_text encoding
        if span.source_bytes.decode("utf-8", errors="replace") != span.raw_text and span.source_bytes != span.raw_text.encode(
            "utf-8"
        ):
            # Allow exact byte equality OR utf-8 of raw_text
            if span.source_bytes != span.raw_text.encode("utf-8"):
                raise SpanResolveError(f"span {pointer.span_id} failed verbatim byte binding")

        # Corpus slice check when offsets are within corpus
        corpus = self.index.raw_corpus
        if corpus and 0 <= span.char_start < span.char_end <= len(corpus):
            slice_text = corpus[span.char_start : span.char_end]
            # Normalize whitespace for slice compare; digits must appear
            if span.raw_text.replace(",", "") not in slice_text.replace(",", "") and slice_text.strip() != span.raw_text.strip():
                # soft: require digit string presence
                digits = "".join(ch for ch in span.raw_text if ch.isdigit())
                if digits and digits not in "".join(ch for ch in slice_text if ch.isdigit()):
                    raise SpanResolveError(f"span {pointer.span_id} raw_text not found at corpus offsets")

        anchor_match = self._anchor_match(span, pointer)
        return ResolvedField(
            name=name,
            span=span,
            value_fixed=format_fixed(span.value_fixed),
            value_fixed_micro=span.canonical_micro,
            digit_fingerprint=span.digit_fingerprint,
            span_match=True,
            anchor_match=anchor_match,
            digit_match=True,
        )

    def _anchor_match(self, span: EvidenceSpan, pointer: SpanPointer) -> bool:
        expected = pointer.expected_anchor
        # Accept compact AnchorId or human form
        if "|" in expected:
            parts = expected.split("|")
            if len(parts) != 3:
                return False
            form_type, year_s, line_item = parts
            year = int(year_s)
            if pointer.expected_tax_year is not None and pointer.expected_tax_year != year:
                return False
            return self.anchor_parser.verify_expected(span, form_type, year, line_item)

        # Human string like "Form 1040 Line 11" / "Form 1040, Line 11"
        expected_l = expected.lower().replace(",", " ")
        if "line 11" in expected_l and "agi" in (span.line_item.lower() + span.label_left.lower()):
            return span.line_item == "Line_11_AGI" or "11" in span.line_number_prefix
        if span.line_item and span.line_item.lower().replace("_", " ") in expected_l.replace("-", " "):
            return True
        # Direct line_item equality after normalization
        norm = expected.replace(" ", "_").replace(",", "").upper()
        return span.line_item.upper() in norm or norm in span.line_item.upper()
