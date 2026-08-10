"""Verbatim span_id → Decimal resolver with line-anchor enforcement.

Pure Python evidence binding — not a C++ kernel. C++ lives at Group 3 FlatBuffer
enforce (`cpp/gate/`), after the signed ParameterManifest is issued.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from prismmanifest.anchors.parser import FormLayoutAnchorParser
from prismmanifest.canonicalize import format_fixed
from prismmanifest.ingest.evidence import EvidenceIndex, EvidenceSpan
from prismmanifest.ops.metrics import get_metrics
from prismmanifest.policy import strict_span_slice_enabled
from prismmanifest.spans.pointers import SpanPointer

logger = logging.getLogger(__name__)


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
    corpus_slice_soft: bool = False


class SpanGroundedResolver:
    def __init__(
        self,
        index: EvidenceIndex,
        *,
        anchor_parser: FormLayoutAnchorParser | None = None,
        strict_span_slice: bool | None = None,
    ) -> None:
        self.index = index
        self.anchor_parser = anchor_parser or FormLayoutAnchorParser()
        self.strict_span_slice = strict_span_slice_enabled(override=strict_span_slice)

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

        corpus_slice_soft = False
        # Corpus slice check when offsets are within corpus
        corpus = self.index.raw_corpus
        if corpus and 0 <= span.char_start < span.char_end <= len(corpus):
            slice_text = corpus[span.char_start : span.char_end]
            # Exact = full-string equality after light normalize. Never use bare
            # ``in`` (allows $45,000 ⊂ $450,000.00 after comma strip).
            norm = lambda t: t.replace(",", "").replace(" ", "").strip()
            exact_ok = (
                slice_text.strip() == span.raw_text.strip()
                or norm(slice_text) == norm(span.raw_text)
            )
            if not exact_ok:
                digits = "".join(ch for ch in span.raw_text if ch.isdigit())
                slice_digits = "".join(ch for ch in slice_text if ch.isdigit())
                # Soft path = formatting drift only (commas/$/spaces). Require the
                # same digit string — never a substring (45000 ⊂ 450000).
                if not digits or digits != slice_digits:
                    raise SpanResolveError(f"span {pointer.span_id} raw_text not found at corpus offsets")
                # Soft path: digits present in slice but exact text did not match.
                if self.strict_span_slice:
                    raise SpanResolveError(
                        f"span {pointer.span_id} soft corpus-slice match refused "
                        f"(PRISMMANIFEST_STRICT_SPAN_SLICE / strict_span_slice)"
                    )
                corpus_slice_soft = True
                logger.warning(
                    "span_slice_soft field=%s span_id=%s doc_id=%s "
                    "char_start=%s char_end=%s raw_text=%r slice=%r",
                    name,
                    pointer.span_id,
                    span.doc_id,
                    span.char_start,
                    span.char_end,
                    span.raw_text,
                    slice_text,
                )
                metrics = get_metrics()
                metrics.incr("span_slice_soft")
                metrics.incr(f"span_slice_soft_field:{name}")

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
            corpus_slice_soft=corpus_slice_soft,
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
