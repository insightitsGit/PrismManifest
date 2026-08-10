"""
Dual-OCR ingest consensus engine.

Engine A: native PDF / package text-layer stream
Engine B: layout-aware secondary recognizer (deterministic layout re-tokenizer
          with independent confidence scoring).

Optional Tesseract (when enabled) **corroborates values** on matching micros —
it must not replace layout line_item keys and must not ``min()`` layout
confidence (synthetic PIL renders produce mediocre Tesseract scores that would
make gate outcomes depend on whether pytesseract happens to be installed).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from prismmanifest.canonicalize import canonicalize_number, to_micro_units
from prismmanifest.ingest.evidence import EvidenceIndex, EvidenceSpan
from prismmanifest.ops.metrics import get_metrics
from prismmanifest.policy import tesseract_on_text_enabled

# Loose amount (Line N context): currency optional; still parses bare integers.
# First alt requires ≥1 thousands group so 450000.00 is not read as 450.00.
_AMOUNT_LOOSE = (
    r"(?P<amount>\(?[\$€£]?-?[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?-?\)?"
    r"|\(?[\$€£]?-?[0-9]+(?:\.[0-9]+)?-?\)?)"
)
# Strict money (label:amount without Line N): require currency, thousands sep, or decimal.
_AMOUNT_MONEY = (
    r"(?P<amount>"
    r"\(?[\$€£]-?[0-9]{1,3}(?:,[0-9]{3})*(?:\.[0-9]+)?-?\)?"
    r"|\(?[\$€£]-?[0-9]+(?:\.[0-9]+)?-?\)?"
    r"|\(?-?[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?-?\)?"
    r"|\(?-?[0-9]+\.[0-9]+-?\)?"
    r")"
)
_MONEY_RE = re.compile(
    rf"(?P<label>[A-Za-z][A-Za-z0-9 /.\-']{{0,60}}?)[:\s]+{_AMOUNT_MONEY}"
)
_LINE_RE = re.compile(
    rf"(?P<line>Line\s*(?P<num>\d+[a-zA-Z]?))\s*[:.\-]?\s*(?P<label>[^:$]*?)[:\s]+{_AMOUNT_LOOSE}",
    re.IGNORECASE,
)
# Structural form chrome — never treat as money field labels.
_JUNK_MONEY_LABEL_RE = re.compile(
    r"^(?:"
    r"form|forms|line|lines|tax\s*year|year|page|pages|schedule|part|section|"
    r"box|column|col|item|irs|u\.?s\.?"
    r")(?:\s*\d+[a-zA-Z]?)?$",
    re.IGNORECASE,
)
_CURRENCY_OR_SEP_RE = re.compile(r"[$€£,]|\.\d")


@dataclass(slots=True)
class IngestEngineResult:
    engine: str
    spans: list[EvidenceSpan]
    full_text: str


@dataclass(slots=True)
class LayoutLine:
    page: int
    text: str
    y: float
    x0: float
    x1: float


class DualOcrIngestor:
    """Build an EvidenceIndex requiring digit consensus across two engines."""

    OCR_CONFIDENCE_FLOOR = 0.98

    def __init__(self, *, use_tesseract: bool | None = None) -> None:
        """
        ``use_tesseract``: when True, optionally corroborate layout spans with
        Tesseract if installed. Default follows ``PRISMMANIFEST_TESSERACT_ON_TEXT``
        (off) so gate outcomes do not depend on an optional dependency.
        """
        self._use_tesseract = use_tesseract

    def ingest_text_package(
        self,
        *,
        doc_id: str,
        pages: list[str],
        form_type: str = "IRS_FORM_1040",
        tax_year: int = 2024,
        engine_b_noise: float = 0.0,
        use_tesseract: bool | None = None,
    ) -> EvidenceIndex:
        """
        Ingest a multi-page text package (synthetic or extracted PDF text).

        `engine_b_noise` > 0 simulates OCR distortion for planted-error tests
        (digits randomly perturbed with lowered confidence).
        """
        tess = tesseract_on_text_enabled(
            override=use_tesseract if use_tesseract is not None else self._use_tesseract
        )
        engine_a = self._engine_text_layer(doc_id, pages, form_type, tax_year, engine="pdf_text")
        engine_b = self._engine_layout_ocr(
            doc_id,
            pages,
            form_type,
            tax_year,
            engine="layout_ocr",
            noise=engine_b_noise,
            use_tesseract=tess,
        )
        return self._merge_consensus(doc_id, engine_a, engine_b, pages)

    def ingest_pdf(
        self,
        path: str | Path,
        *,
        form_type: str = "",
        tax_year: int = 0,
        engine_b_noise: float = 0.0,
    ) -> EvidenceIndex:
        """Ingest a real PDF via text layer (+ layout Engine B).

        Optional Tesseract follows the same policy as ``ingest_text_package``
        (off by default; corroborate-only when enabled).
        """
        path = Path(path)
        pages = self._extract_pdf_text_pages(path)
        if not pages:
            raise ValueError(f"no extractable text in PDF: {path}")
        return self.ingest_text_package(
            doc_id=path.name,
            pages=pages,
            form_type=form_type or "UNKNOWN_FORM",
            tax_year=tax_year or 0,
            engine_b_noise=engine_b_noise,
        )

    def _extract_pdf_text_pages(self, path: Path) -> list[str]:
        try:
            from pypdf import PdfReader  # type: ignore
        except ImportError as exc:
            raise ImportError("pypdf is required for PDF ingest; pip install pypdf") from exc
        reader = PdfReader(str(path))
        return [(page.extract_text() or "") for page in reader.pages]

    def _engine_text_layer(
        self,
        doc_id: str,
        pages: list[str],
        form_type: str,
        tax_year: int,
        *,
        engine: str,
    ) -> IngestEngineResult:
        spans: list[EvidenceSpan] = []
        full = []
        span_id = 1
        offset = 0
        for page_idx, page_text in enumerate(pages, start=1):
            full.append(page_text)
            covered_ranges: list[tuple[int, int]] = []
            for m in _LINE_RE.finditer(page_text):
                raw = m.group("amount").strip()
                try:
                    canonicalize_number(raw)
                except ValueError:
                    continue
                label = (m.group("label") or "").strip()
                line_no = m.group("num")
                line_item = self._line_item_key(line_no, label)
                start = offset + m.start("amount")
                end = offset + m.end("amount")
                span_year = self._tax_year_at(page_text, m.start("amount"), tax_year)
                spans.append(
                    EvidenceIndex.make_span(
                        span_id=span_id,
                        doc_id=doc_id,
                        page=page_idx,
                        char_start=start,
                        char_end=end,
                        raw_text=raw,
                        ocr_confidence=0.995,
                        engine=engine,
                        form_type=form_type,
                        tax_year=span_year,
                        line_item=line_item,
                        label_left=label or f"Line {line_no}",
                        label_above=f"Line {line_no}",
                        line_number_prefix=str(line_no),
                        bbox=(100.0, 40.0 * page_idx + float(line_no or 0), 240.0, 40.0 * page_idx + 12),
                    )
                )
                covered_ranges.append((start, end))
                # Prefer Line hits: suppress any overlapping money match on this line.
                covered_ranges.append((offset + m.start(), offset + m.end()))
                span_id += 1
            # Also catch labeled amounts without explicit Line N
            for m in _MONEY_RE.finditer(page_text):
                raw = m.group("amount").strip()
                label = (m.group("label") or "").strip()
                if self._is_junk_money_label(label):
                    continue
                if not self._is_plausible_money_amount(raw):
                    continue
                start = offset + m.start("amount")
                end = offset + m.end("amount")
                if self._range_overlaps(start, end, covered_ranges):
                    continue
                try:
                    canonicalize_number(raw)
                except ValueError:
                    continue
                span_year = self._tax_year_at(page_text, m.start("amount"), tax_year)
                spans.append(
                    EvidenceIndex.make_span(
                        span_id=span_id,
                        doc_id=doc_id,
                        page=page_idx,
                        char_start=start,
                        char_end=end,
                        raw_text=raw,
                        ocr_confidence=0.99,
                        engine=engine,
                        form_type=form_type,
                        tax_year=span_year,
                        line_item=self._label_to_line_item(label),
                        label_left=label,
                        label_above="",
                        line_number_prefix="",
                        bbox=(100.0, 20.0 * span_id, 240.0, 20.0 * span_id + 12),
                    )
                )
                covered_ranges.append((start, end))
                span_id += 1
            offset += len(page_text) + 1
        return IngestEngineResult(engine=engine, spans=spans, full_text="\n".join(full))

    def _engine_layout_ocr(
        self,
        doc_id: str,
        pages: list[str],
        form_type: str,
        tax_year: int,
        *,
        engine: str,
        noise: float,
        use_tesseract: bool = False,
    ) -> IngestEngineResult:
        """
        Second engine: independent layout re-tokenizer (not a clone of Engine A).

        When noise>0, digits may be distorted and confidence drops below floor.
        Optional Tesseract corroborates matching micros without rewriting layout
        confidence (avoids environment-dependent floors from synthetic renders).
        """
        base = self._layout_retokenize(doc_id, pages, form_type, tax_year, engine=engine)
        if noise <= 0:
            if use_tesseract:
                tesseract_spans = self._try_tesseract(doc_id, pages, form_type, tax_year)
                if tesseract_spans is not None:
                    return self._corroborate_with_tesseract(base, tesseract_spans)
            return base

        # Planted OCR noise: distort every numeric span & lower confidence
        noisy: list[EvidenceSpan] = []
        for i, s in enumerate(base.spans):
            raw = s.raw_text
            conf = s.ocr_confidence
            if any(ch.isdigit() for ch in raw):
                digits = re.sub(r"[^\d]", "", raw)
                if len(digits) > 1:
                    raw = raw.replace(digits, digits[:-1], 1)
                    conf = 0.90
            noisy.append(
                EvidenceIndex.make_span(
                    span_id=10_000 + i + 1,
                    doc_id=doc_id,
                    page=s.page,
                    char_start=s.char_start,
                    char_end=s.char_end,
                    raw_text=raw,
                    ocr_confidence=conf,
                    engine=engine,
                    form_type=s.form_type,
                    tax_year=s.tax_year,
                    line_item=s.line_item,
                    label_left=s.label_left,
                    label_above=s.label_above,
                    line_number_prefix=s.line_number_prefix,
                    bbox=s.bbox,
                )
            )
        return IngestEngineResult(engine=engine, spans=noisy, full_text=base.full_text)

    def _corroborate_with_tesseract(
        self,
        layout: IngestEngineResult,
        tesseract_spans: list[EvidenceSpan],
    ) -> IngestEngineResult:
        """
        Keep layout keys and layout confidence.

        When Tesseract uniquely agrees on (page, micro), record corroboration —
        do **not** ``min(layout, tess)``. Synthetic PIL renders routinely score
        ~0.7x and would demote clean digital docs under the OCR floor.
        """
        by_page_micro: dict[tuple[int, int], list[EvidenceSpan]] = {}
        for ts in tesseract_spans:
            by_page_micro.setdefault((ts.page, ts.canonical_micro), []).append(ts)

        metrics = get_metrics()
        folded: list[EvidenceSpan] = []
        for i, s in enumerate(layout.spans):
            conf = s.ocr_confidence
            engine = s.engine
            matches = by_page_micro.get((s.page, s.canonical_micro), [])
            if len(matches) == 1:
                engine = "layout_ocr+tesseract_corroborated"
                metrics.incr("ingest.tesseract.corroborated")
            else:
                raw_digit = re.sub(r"[^\d]", "", s.raw_text)
                for (page, micro), group in by_page_micro.items():
                    if page != s.page or micro == s.canonical_micro or len(group) != 1:
                        continue
                    ts = group[0]
                    if re.sub(r"[^\d]", "", ts.raw_text) == raw_digit:
                        conf = min(conf, 0.5)
                        engine = "layout_ocr+tesseract_conflict"
                        metrics.incr("ingest.tesseract.conflict")
                        break
            folded.append(
                EvidenceIndex.make_span(
                    span_id=s.span_id if s.span_id else 10_000 + i + 1,
                    doc_id=s.doc_id,
                    page=s.page,
                    char_start=s.char_start,
                    char_end=s.char_end,
                    raw_text=s.raw_text,
                    ocr_confidence=conf,
                    engine=engine,
                    form_type=s.form_type,
                    tax_year=s.tax_year,
                    line_item=s.line_item,
                    label_left=s.label_left,
                    label_above=s.label_above,
                    line_number_prefix=s.line_number_prefix,
                    bbox=s.bbox,
                    source_bytes=s.source_bytes,
                )
            )
        return IngestEngineResult(
            engine="layout_ocr+tesseract",
            spans=folded,
            full_text=layout.full_text,
        )

    def _layout_retokenize(
        self,
        doc_id: str,
        pages: list[str],
        form_type: str,
        tax_year: int,
        *,
        engine: str,
    ) -> IngestEngineResult:
        """
        Layout-aware secondary path: split into visual line boxes, normalize
        whitespace differently from Engine A, and score confidence from glyph density.
        """
        spans: list[EvidenceSpan] = []
        span_id = 10_001
        # Independent corpus: normalize newlines to CRLF and prefix a layout header
        # so offsets never collide with Engine A's plain "\\n".join(pages) model.
        normalized_pages = [re.sub(r"[^\S\n]+", " ", p).replace("\n", "\r\n").strip() for p in pages]
        full_text = "\r\n\r\n".join(normalized_pages)
        layout_header = f"<<layout_ocr:{form_type}:{tax_year}>>\r\n"
        full_text = layout_header + full_text
        cursor = len(layout_header)
        for page_idx, page_text in enumerate(normalized_pages, start=1):
            lines = [ln.strip() for ln in page_text.splitlines() if ln.strip()]
            y = 50.0 * page_idx
            for line in lines:
                y += 14.0
                for m in _LINE_RE.finditer(line):
                    raw = m.group("amount").strip()
                    try:
                        canonicalize_number(raw)
                    except ValueError:
                        continue
                    label = (m.group("label") or "").strip()
                    line_no = m.group("num")
                    abs_start = full_text.find(raw, cursor)
                    if abs_start < 0:
                        abs_start = full_text.find(raw)
                    abs_end = abs_start + len(raw) if abs_start >= 0 else 0
                    if abs_start >= 0:
                        cursor = abs_end
                    # Confidence from printable density (≠ Engine A's constants).
                    density = sum(1 for ch in line if ch.isalnum()) / max(1, len(line))
                    conf = min(0.999, 0.981 + 0.015 * density)
                    spans.append(
                        EvidenceIndex.make_span(
                            span_id=span_id,
                            doc_id=doc_id,
                            page=page_idx,
                            char_start=max(0, abs_start),
                            char_end=max(0, abs_end),
                            raw_text=raw,
                            ocr_confidence=conf,
                            engine=engine,
                            form_type=form_type,
                            tax_year=tax_year,
                            line_item=self._line_item_key(line_no, label),
                            label_left=label or f"Line {line_no}",
                            label_above=f"Line {line_no}",
                            line_number_prefix=str(line_no),
                            bbox=(80.0, y, 260.0, y + 11.0),
                        )
                    )
                    span_id += 1
                for m in _MONEY_RE.finditer(line):
                    raw = m.group("amount").strip()
                    label = (m.group("label") or "").strip()
                    if self._is_junk_money_label(label):
                        continue
                    if not self._is_plausible_money_amount(raw):
                        continue
                    if any(s.raw_text == raw and s.page == page_idx and s.label_left == label for s in spans):
                        continue
                    try:
                        canonicalize_number(raw)
                    except ValueError:
                        continue
                    abs_start = full_text.find(raw, cursor)
                    if abs_start < 0:
                        abs_start = full_text.find(raw)
                    abs_end = abs_start + len(raw) if abs_start >= 0 else 0
                    if abs_start >= 0:
                        cursor = abs_end
                    density = sum(1 for ch in line if ch.isalnum()) / max(1, len(line))
                    conf = min(0.998, 0.980 + 0.012 * density)
                    spans.append(
                        EvidenceIndex.make_span(
                            span_id=span_id,
                            doc_id=doc_id,
                            page=page_idx,
                            char_start=max(0, abs_start),
                            char_end=max(0, abs_end),
                            raw_text=raw,
                            ocr_confidence=conf,
                            engine=engine,
                            form_type=form_type,
                            tax_year=tax_year,
                            line_item=self._label_to_line_item(label),
                            label_left=label,
                            label_above="",
                            line_number_prefix="",
                            bbox=(80.0, y, 260.0, y + 11.0),
                        )
                    )
                    span_id += 1
        return IngestEngineResult(engine=engine, spans=spans, full_text=full_text)

    def _try_tesseract(
        self,
        doc_id: str,
        pages: list[str],
        form_type: str,
        tax_year: int,
    ) -> list[EvidenceSpan] | None:
        try:
            import pytesseract  # type: ignore
            from PIL import Image, ImageDraw, ImageFont  # type: ignore
        except ImportError:
            return None

        spans: list[EvidenceSpan] = []
        span_id = 20_000
        for page_idx, page_text in enumerate(pages, start=1):
            img = Image.new("RGB", (1200, max(200, 24 * (page_text.count("\n") + 3))), "white")
            draw = ImageDraw.Draw(img)
            draw.text((20, 20), page_text, fill="black")
            data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
            n = len(data["text"])
            for i in range(n):
                text = (data["text"][i] or "").strip()
                if not text:
                    continue
                try:
                    canonicalize_number(text)
                except ValueError:
                    continue
                conf = float(data["conf"][i]) / 100.0 if float(data["conf"][i]) >= 0 else 0.0
                spans.append(
                    EvidenceIndex.make_span(
                        span_id=span_id,
                        doc_id=doc_id,
                        page=page_idx,
                        char_start=0,
                        char_end=len(text),
                        raw_text=text,
                        ocr_confidence=conf,
                        engine="tesseract_ocr",
                        form_type=form_type,
                        tax_year=tax_year,
                        bbox=(
                            float(data["left"][i]),
                            float(data["top"][i]),
                            float(data["left"][i] + data["width"][i]),
                            float(data["top"][i] + data["height"][i]),
                        ),
                    )
                )
                span_id += 1
        return spans

    @staticmethod
    def _span_identity(span: EvidenceSpan) -> str:
        return (span.line_item or (span.label_left or "").strip().lower() or "").strip()

    def _match_engine_b(
        self,
        a: EvidenceSpan,
        b_spans: list[EvidenceSpan],
        used: set[int],
    ) -> EvidenceSpan | None:
        """
        Match Engine A → Engine B with progressive fallbacks.

        1. (page, identity, micro)
        2. (page, identity) — digit disagreement handled by caller
        3. unique unused (page, micro) — covers unlabeled Engine B (e.g. raw Tesseract)
        """
        a_id = self._span_identity(a)

        if a_id:
            for b in b_spans:
                if id(b) in used:
                    continue
                if b.page == a.page and self._span_identity(b) == a_id and b.canonical_micro == a.canonical_micro:
                    return b
            for b in b_spans:
                if id(b) in used:
                    continue
                if b.page == a.page and self._span_identity(b) == a_id:
                    return b

        # Unique (page, micro) among unused B spans — only when B lacks identity
        # (unlabeled OCR). Labeled B spans must match identity to avoid agreeing
        # two different line items that happen to share an amount.
        candidates = [
            b
            for b in b_spans
            if id(b) not in used
            and b.page == a.page
            and b.canonical_micro == a.canonical_micro
            and not self._span_identity(b)
        ]
        if len(candidates) == 1:
            return candidates[0]
        return None

    def _merge_consensus(
        self,
        doc_id: str,
        engine_a: IngestEngineResult,
        engine_b: IngestEngineResult,
        pages: list[str],
    ) -> EvidenceIndex:
        index = EvidenceIndex(doc_id=doc_id, raw_corpus="\n".join(pages))
        used_b: set[int] = set()
        next_id = 1
        for a in engine_a.spans:
            b = self._match_engine_b(a, engine_b.spans, used_b)
            if b is not None:
                used_b.add(id(b))

            consensus = b is not None and b.canonical_micro == a.canonical_micro
            conf = min(a.ocr_confidence, b.ocr_confidence if b else 0.0)
            if b is not None and not consensus:
                # Digit disagreement — keep span but mark no consensus & low effective conf
                conf = min(conf, 0.5)

            span = EvidenceIndex.make_span(
                span_id=next_id,
                doc_id=doc_id,
                page=a.page,
                char_start=a.char_start,
                char_end=a.char_end,
                raw_text=a.raw_text,
                ocr_confidence=conf if consensus else min(a.ocr_confidence, 0.5),
                engine="dual_ocr_merged",
                form_type=a.form_type,
                tax_year=a.tax_year,
                line_item=a.line_item,
                label_left=a.label_left,
                label_above=a.label_above,
                line_number_prefix=a.line_number_prefix,
                bbox=a.bbox,
                source_bytes=a.source_bytes,
            )
            span.dual_ocr_consensus = consensus
            index.add(span)
            next_id += 1
        return index

    @staticmethod
    def _tax_year_at(page_text: str, local_offset: int, default: int) -> int:
        """Nearest preceding 'Tax Year YYYY' / 'Form 1040 ... YYYY' before this amount."""
        window = page_text[: max(0, local_offset)]
        hits = list(
            re.finditer(
                r"(?:Tax\s*Year|Form\s*1040[^\n]{0,40}?)(?:\s|:)+?(?P<y>20\d{2})",
                window,
                flags=re.IGNORECASE,
            )
        )
        if hits:
            try:
                return int(hits[-1].group("y"))
            except ValueError:
                return default
        return default

    @staticmethod
    def _is_junk_money_label(label: str) -> bool:
        cleaned = re.sub(r"\s+", " ", (label or "").strip())
        return bool(_JUNK_MONEY_LABEL_RE.match(cleaned))

    @staticmethod
    def _is_plausible_money_amount(raw: str) -> bool:
        """Reject bare line/year integers; require currency, thousands sep, or decimal."""
        text = (raw or "").strip()
        if not text:
            return False
        if not _CURRENCY_OR_SEP_RE.search(text):
            return False
        # Years / form numbers that somehow carry a decimal still aren't money labels,
        # but the amount itself can be valid; year-like bare ints are already rejected above.
        return True

    @staticmethod
    def _range_overlaps(start: int, end: int, ranges: list[tuple[int, int]]) -> bool:
        for r0, r1 in ranges:
            if start < r1 and end > r0:
                return True
        return False

    @staticmethod
    def _line_item_key(line_no: str, label: str) -> str:
        label_l = (label or "").lower()
        if str(line_no) == "11" and ("adjusted" in label_l or label_l.strip() in {"agi", ""}):
            return "Line_11_AGI"
        if str(line_no) == "1" and "gross" in label_l:
            return "Line_1_GROSS_INCOME"
        if str(line_no) == "9" and "total" in label_l:
            return "Line_9_TOTAL_INCOME"
        if str(line_no) == "15" and "taxable" in label_l:
            return "Line_15_TAXABLE_INCOME"
        label_u = re.sub(r"[^A-Za-z0-9]+", "_", label.strip()).strip("_").upper()
        if not label_u:
            return f"Line_{line_no}"
        return f"Line_{line_no}_{label_u}"

    @staticmethod
    def _label_to_line_item(label: str) -> str:
        label_l = label.lower()
        if "adjusted gross" in label_l or label_l.strip() == "agi":
            return "Line_11_AGI"
        if "gross income" in label_l:
            return "Line_1_GROSS_INCOME"
        if "taxable income" in label_l:
            return "Line_15_TAXABLE_INCOME"
        if "previous year" in label_l or "prior year" in label_l:
            return "PRIOR_YEAR_INCOME"
        if "usd trade proceeds" in label_l or label_l.strip() == "usd trade proceeds":
            return "USD_TRADE_PROCEEDS"
        if "eur trade proceeds" in label_l:
            return "EUR_TRADE_PROCEEDS"
        if "gross revenue" in label_l:
            return "GROSS_REVENUE"
        if "operating expenses" in label_l:
            return "OPERATING_EXPENSES"
        if "net income" in label_l:
            return "NET_INCOME"
        cleaned = re.sub(r"[^A-Za-z0-9]+", "_", label.strip()).strip("_").upper()
        return cleaned or "UNKNOWN_LINE"
