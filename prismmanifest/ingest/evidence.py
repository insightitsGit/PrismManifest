"""Evidence index (Structure-of-Arrays friendly) for span grounding."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from prismmanifest.canonicalize import (
    blake3_digit_fingerprint,
    canonicalize_number,
    format_fixed,
    to_micro_units,
)


@dataclass(slots=True)
class EvidenceSpan:
    span_id: int
    doc_id: str
    page: int
    char_start: int
    char_end: int
    raw_text: str
    canonical_micro: int
    digit_fingerprint: str
    ocr_confidence: float
    engine: str
    form_type: str = ""
    tax_year: int = 0
    line_item: str = ""
    label_left: str = ""
    label_above: str = ""
    line_number_prefix: str = ""
    bbox: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    dual_ocr_consensus: bool = False
    source_bytes: bytes = b""
    # Temporal / amended document tree (1040 vs 1040-X for same tax year).
    is_amended_return: bool = False
    amendment_sequence: int = 0
    root_form_type: str = ""
    superseded_doc_ids: tuple[str, ...] = ()

    @property
    def value_fixed(self) -> str:
        return format_fixed(Decimal(self.canonical_micro) / Decimal(1_000_000))

    @property
    def anchor_id(self) -> str:
        return f"{self.form_type}|{self.tax_year}|{self.line_item}"


@dataclass
class EvidenceIndex:
    """In-memory evidence table for a document package session."""

    doc_id: str
    spans: list[EvidenceSpan] = field(default_factory=list)
    raw_corpus: str = ""

    def add(self, span: EvidenceSpan) -> EvidenceSpan:
        self.spans.append(span)
        return span

    def by_id(self, span_id: int) -> EvidenceSpan | None:
        for s in self.spans:
            if s.span_id == span_id:
                return s
        return None

    def valid_span_ids(self) -> list[int]:
        return [s.span_id for s in self.spans]

    def find_by_anchor(self, form_type: str, tax_year: int, line_item: str) -> list[EvidenceSpan]:
        from prismmanifest.anchors.temporal import (
            apply_version_tree_to_span,
            effective_form_type,
            select_superseding_span,
        )

        hits = []
        for s in self.spans:
            apply_version_tree_to_span(s)
            if int(s.tax_year) != int(tax_year) or s.line_item != line_item:
                continue
            if s.form_type == form_type or effective_form_type(s) == form_type:
                hits.append(s)
        if len(hits) <= 1:
            return hits
        winner = select_superseding_span(hits)
        return [winner] if winner is not None else hits

    def apply_temporal_supersession(self) -> None:
        from prismmanifest.anchors.temporal import apply_temporal_supersession

        self.spans = apply_temporal_supersession(self.spans)

    def fingerprint_lookup(self, fingerprint: str) -> list[EvidenceSpan]:
        return [s for s in self.spans if s.digit_fingerprint == fingerprint]

    def to_soa(self) -> dict[str, list]:
        """Structure-of-arrays for host/CUDA upload."""
        return {
            "span_id": [s.span_id for s in self.spans],
            "page": [s.page for s in self.spans],
            "char_start": [s.char_start for s in self.spans],
            "char_end": [s.char_end for s in self.spans],
            "canonical_micro": [s.canonical_micro for s in self.spans],
            "ocr_confidence": [s.ocr_confidence for s in self.spans],
            "dual_ocr_consensus": [1 if s.dual_ocr_consensus else 0 for s in self.spans],
            "digit_fingerprint": [s.digit_fingerprint for s in self.spans],
            "form_type": [s.form_type for s in self.spans],
            "tax_year": [s.tax_year for s in self.spans],
            "line_item": [s.line_item for s in self.spans],
        }

    @staticmethod
    def make_span(
        *,
        span_id: int,
        doc_id: str,
        page: int,
        char_start: int,
        char_end: int,
        raw_text: str,
        ocr_confidence: float,
        engine: str,
        form_type: str = "",
        tax_year: int = 0,
        line_item: str = "",
        label_left: str = "",
        label_above: str = "",
        line_number_prefix: str = "",
        bbox: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0),
        source_bytes: bytes = b"",
    ) -> EvidenceSpan:
        micro = to_micro_units(canonicalize_number(raw_text))
        return EvidenceSpan(
            span_id=span_id,
            doc_id=doc_id,
            page=page,
            char_start=char_start,
            char_end=char_end,
            raw_text=raw_text,
            canonical_micro=micro,
            digit_fingerprint=blake3_digit_fingerprint(raw_text),
            ocr_confidence=ocr_confidence,
            engine=engine,
            form_type=form_type,
            tax_year=tax_year,
            line_item=line_item,
            label_left=label_left,
            label_above=label_above,
            line_number_prefix=line_number_prefix,
            bbox=bbox,
            source_bytes=source_bytes or raw_text.encode("utf-8"),
        )
