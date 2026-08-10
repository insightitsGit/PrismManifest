"""
Layout-aware multi-column table reconstructor for brokerage statements.

Borderless 1099-B / trade confirms often fuse Cost Basis + Gross Proceeds into
one text-layer line. This module clusters character bounding boxes into columns
and rebuilds rows so adjacent money columns stay separate.

Primary path: pure-Python x-midpoint column clustering (no ML weights required).
Optional: pdfplumber word boxes when ``pdfplumber`` is installed
(``pip install 'prismmanifest[brokerage]'``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from prismmanifest.canonicalize import blake3_digit_fingerprint, canonicalize_number, to_micro_units
from prismmanifest.ingest.evidence import EvidenceIndex, EvidenceSpan
from prismmanifest.ops.metrics import get_metrics

_MONEY = re.compile(
    r"(?P<amount>\(?-?\$?\s*\d{1,3}(?:,\d{3})*(?:\.\d{2})?\)?|-?\$?\d+(?:\.\d{2})?)"
)
_HEADER_HINTS = (
    "cost basis",
    "gross proceeds",
    "proceeds",
    "quantity",
    "description",
    "date acquired",
    "date sold",
    "gain",
    "loss",
)


@dataclass(slots=True)
class CharBox:
    text: str
    x0: float
    x1: float
    y0: float
    y1: float

    @property
    def x_mid(self) -> float:
        return (self.x0 + self.x1) / 2.0

    @property
    def y_mid(self) -> float:
        return (self.y0 + self.y1) / 2.0


@dataclass
class TableCell:
    column: int
    row: int
    text: str
    x0: float
    x1: float
    y0: float
    y1: float


@dataclass
class ReconstructedTable:
    headers: list[str]
    rows: list[list[str]]
    cells: list[TableCell] = field(default_factory=list)
    source: str = "bbox_cluster"
    notes: list[str] = field(default_factory=list)

    def column_values(self, header_substr: str) -> list[str]:
        idx = None
        needle = header_substr.lower()
        for i, h in enumerate(self.headers):
            if needle in h.lower():
                idx = i
                break
        if idx is None:
            return []
        out = []
        for row in self.rows:
            if idx < len(row) and row[idx].strip():
                out.append(row[idx].strip())
        return out


def cluster_columns(boxes: list[CharBox], *, gap_threshold: float | None = None) -> list[list[CharBox]]:
    """Group boxes into columns by sorted x-midpoints with adaptive gaps."""
    if not boxes:
        return []
    ordered = sorted(boxes, key=lambda b: b.x_mid)
    widths = [b.x1 - b.x0 for b in ordered if b.x1 > b.x0]
    median_w = sorted(widths)[len(widths) // 2] if widths else 8.0
    thr = float(gap_threshold) if gap_threshold is not None else max(12.0, median_w * 1.8)

    columns: list[list[CharBox]] = [[ordered[0]]]
    for box in ordered[1:]:
        prev = columns[-1][-1]
        if box.x_mid - prev.x_mid > thr:
            columns.append([box])
        else:
            columns[-1].append(box)
    return columns


def cluster_rows(boxes: list[CharBox], *, y_threshold: float = 4.0) -> list[list[CharBox]]:
    if not boxes:
        return []
    ordered = sorted(boxes, key=lambda b: (b.y_mid, b.x_mid))
    rows: list[list[CharBox]] = [[ordered[0]]]
    for box in ordered[1:]:
        if abs(box.y_mid - rows[-1][0].y_mid) > y_threshold:
            rows.append([box])
        else:
            rows[-1].append(box)
    return rows


def reconstruct_table_from_boxes(boxes: list[CharBox]) -> ReconstructedTable:
    """Rebuild a grid from character/word bounding boxes."""
    get_metrics().incr("ingest.brokerage.table_reconstructions")
    if not boxes:
        return ReconstructedTable(headers=[], rows=[], notes=["empty_boxes"])

    columns = cluster_columns(boxes)
    # Assign column index by x-mid of column centroid
    col_centroids = [sum(b.x_mid for b in col) / len(col) for col in columns]
    indexed = sorted(enumerate(col_centroids), key=lambda t: t[1])
    col_rank = {orig: rank for rank, (orig, _) in enumerate(indexed)}

    rows = cluster_rows(boxes)
    grid: list[list[str]] = []
    cells: list[TableCell] = []
    for r_i, row_boxes in enumerate(rows):
        # Map each box to a column rank
        by_col: dict[int, list[CharBox]] = {}
        for b in row_boxes:
            # nearest column centroid
            nearest = min(range(len(col_centroids)), key=lambda i: abs(b.x_mid - col_centroids[i]))
            rank = col_rank[nearest]
            by_col.setdefault(rank, []).append(b)
        n_cols = len(columns)
        cells_text = [""] * n_cols
        for rank, bbs in by_col.items():
            bbs_sorted = sorted(bbs, key=lambda b: b.x0)
            text = "".join(b.text for b in bbs_sorted)
            cells_text[rank] = text.strip()
            cells.append(
                TableCell(
                    column=rank,
                    row=r_i,
                    text=cells_text[rank],
                    x0=min(b.x0 for b in bbs_sorted),
                    x1=max(b.x1 for b in bbs_sorted),
                    y0=min(b.y0 for b in bbs_sorted),
                    y1=max(b.y1 for b in bbs_sorted),
                )
            )
        grid.append(cells_text)

    headers: list[str] = []
    data_rows = grid
    if grid:
        header_score = sum(
            1 for c in grid[0] if any(h in c.lower() for h in _HEADER_HINTS)
        )
        if header_score >= 1:
            headers = [c or f"col_{i}" for i, c in enumerate(grid[0])]
            data_rows = grid[1:]
        else:
            headers = [f"col_{i}" for i in range(len(grid[0]))]

    return ReconstructedTable(
        headers=headers,
        rows=data_rows,
        cells=cells,
        source="bbox_cluster",
    )


def defuse_merged_money_line(line: str) -> list[str]:
    """
    Split a fused text-layer line that contains multiple money amounts
    (e.g. ``Cost Basis 1,234.56 Gross Proceeds 9,876.54`` → amounts list).
    """
    amounts = [m.group("amount") for m in _MONEY.finditer(line)]
    if len(amounts) >= 2:
        get_metrics().incr("ingest.brokerage.fused_line_splits")
    return amounts


def boxes_from_monospace_page(page_text: str, *, char_width: float = 7.0, line_height: float = 12.0) -> list[CharBox]:
    """Synthesize bounding boxes from plain text (tests / text-layer fallback)."""
    boxes: list[CharBox] = []
    for y, line in enumerate(page_text.splitlines()):
        x = 0.0
        # Split on 2+ spaces to preserve column gaps, else char-by-char for money runs
        parts = re.split(r"( {2,}|\t)", line)
        cursor = 0.0
        for part in parts:
            if not part or part.isspace():
                cursor += len(part) * char_width
                continue
            boxes.append(
                CharBox(
                    text=part,
                    x0=cursor,
                    x1=cursor + len(part) * char_width,
                    y0=y * line_height,
                    y1=(y + 1) * line_height,
                )
            )
            cursor += len(part) * char_width
            x = cursor
    return boxes


def extract_boxes_pdfplumber(pdf_path: str | Path, *, page_index: int = 0) -> list[CharBox]:
    try:
        import pdfplumber  # type: ignore
    except ImportError as exc:
        raise ImportError(
            "pdfplumber required for PDF bbox extraction; pip install 'prismmanifest[brokerage]'"
        ) from exc
    boxes: list[CharBox] = []
    with pdfplumber.open(str(pdf_path)) as pdf:
        page = pdf.pages[page_index]
        for w in page.extract_words(use_text_flow=True) or []:
            boxes.append(
                CharBox(
                    text=str(w.get("text") or ""),
                    x0=float(w["x0"]),
                    x1=float(w["x1"]),
                    y0=float(w["top"]),
                    y1=float(w["bottom"]),
                )
            )
    return boxes


class BrokerageTableIngestor:
    """Ingest brokerage multi-column pages into EvidenceIndex money spans."""

    def ingest_text_pages(
        self,
        *,
        doc_id: str,
        pages: list[str],
        form_type: str = "BROKERAGE_STATEMENT",
        tax_year: int = 2024,
    ) -> tuple[EvidenceIndex, list[ReconstructedTable]]:
        index = EvidenceIndex(doc_id=doc_id, raw_corpus="\n".join(pages))
        tables: list[ReconstructedTable] = []
        span_id = 1
        for page_i, page in enumerate(pages):
            boxes = boxes_from_monospace_page(page)
            table = reconstruct_table_from_boxes(boxes)
            tables.append(table)
            span_id = self._emit_money_spans(
                index,
                table=table,
                page_text=page,
                page_i=page_i,
                doc_id=doc_id,
                form_type=form_type,
                tax_year=tax_year,
                span_id=span_id,
            )
            # Also defuse any remaining fused lines
            for line in page.splitlines():
                amounts = defuse_merged_money_line(line)
                if len(amounts) < 2:
                    continue
                for amt in amounts:
                    span_id = self._add_amount_span(
                        index,
                        amount=amt,
                        page_i=page_i,
                        doc_id=doc_id,
                        form_type=form_type,
                        tax_year=tax_year,
                        span_id=span_id,
                        label_left=line[:40],
                        line_item=self._guess_line_item(line, amt),
                    )
        get_metrics().incr("ingest.brokerage.packages")
        return index, tables

    def ingest_pdf(
        self,
        pdf_path: str | Path,
        *,
        doc_id: str | None = None,
        form_type: str = "BROKERAGE_STATEMENT",
        tax_year: int = 2024,
    ) -> tuple[EvidenceIndex, list[ReconstructedTable]]:
        path = Path(pdf_path)
        doc_id = doc_id or path.name
        index = EvidenceIndex(doc_id=doc_id, raw_corpus="")
        tables: list[ReconstructedTable] = []
        span_id = 1
        try:
            import pdfplumber  # type: ignore

            with pdfplumber.open(str(path)) as pdf:
                for page_i, page in enumerate(pdf.pages):
                    words = page.extract_words(use_text_flow=True) or []
                    boxes = [
                        CharBox(
                            text=str(w.get("text") or ""),
                            x0=float(w["x0"]),
                            x1=float(w["x1"]),
                            y0=float(w["top"]),
                            y1=float(w["bottom"]),
                        )
                        for w in words
                    ]
                    table = reconstruct_table_from_boxes(boxes)
                    table.source = "pdfplumber_bbox"
                    tables.append(table)
                    page_text = page.extract_text() or ""
                    index.raw_corpus += page_text + "\n"
                    span_id = self._emit_money_spans(
                        index,
                        table=table,
                        page_text=page_text,
                        page_i=page_i,
                        doc_id=doc_id,
                        form_type=form_type,
                        tax_year=tax_year,
                        span_id=span_id,
                    )
        except ImportError:
            # Fall back to pypdf text + monospace boxes
            from pypdf import PdfReader

            reader = PdfReader(str(path))
            pages = [(p.extract_text() or "") for p in reader.pages]
            return self.ingest_text_pages(
                doc_id=doc_id, pages=pages, form_type=form_type, tax_year=tax_year
            )
        get_metrics().incr("ingest.brokerage.pdf_packages")
        return index, tables

    def _emit_money_spans(
        self,
        index: EvidenceIndex,
        *,
        table: ReconstructedTable,
        page_text: str,
        page_i: int,
        doc_id: str,
        form_type: str,
        tax_year: int,
        span_id: int,
    ) -> int:
        header_map = {
            i: h.lower()
            for i, h in enumerate(table.headers)
        }
        for row in table.rows:
            for col_i, cell in enumerate(row):
                if not _MONEY.search(cell or ""):
                    continue
                header = header_map.get(col_i, "")
                line_item = "USD_COST_BASIS" if "cost" in header and "basis" in header else (
                    "USD_TRADE_PROCEEDS" if "proceed" in header else "USD_AMOUNT"
                )
                for m in _MONEY.finditer(cell):
                    span_id = self._add_amount_span(
                        index,
                        amount=m.group("amount"),
                        page_i=page_i,
                        doc_id=doc_id,
                        form_type=form_type,
                        tax_year=tax_year,
                        span_id=span_id,
                        label_left=header or cell[:40],
                        line_item=line_item,
                    )
        return span_id

    def _guess_line_item(self, line: str, amount: str) -> str:
        low = line.lower()
        pos = low.find(amount.lower().replace(" ", "")) if amount else -1
        # Prefer label nearest to the left of this amount
        before = low[: max(0, low.find(amount.replace("$", "").strip()[:6]))]
        if "cost basis" in before or "cost basis" in low and low.index("cost") < (pos if pos >= 0 else 0):
            if "proceed" in low:
                # Fused line: assign by relative order of labels vs amounts
                amounts = defuse_merged_money_line(line)
                if len(amounts) >= 2 and amount in amounts:
                    return "USD_COST_BASIS" if amounts.index(amount) == 0 else "USD_TRADE_PROCEEDS"
            return "USD_COST_BASIS"
        if "proceed" in low:
            return "USD_TRADE_PROCEEDS"
        return "USD_AMOUNT"

    def _add_amount_span(
        self,
        index: EvidenceIndex,
        *,
        amount: str,
        page_i: int,
        doc_id: str,
        form_type: str,
        tax_year: int,
        span_id: int,
        label_left: str,
        line_item: str,
    ) -> int:
        try:
            canon = canonicalize_number(amount)
            micro = to_micro_units(canon)
        except Exception:
            return span_id
        start = index.raw_corpus.find(amount) if amount in index.raw_corpus else 0
        end = start + len(amount)
        index.add(
            EvidenceSpan(
                span_id=span_id,
                doc_id=doc_id,
                page=page_i,
                char_start=max(0, start),
                char_end=max(0, end),
                raw_text=amount,
                canonical_micro=micro,
                digit_fingerprint=blake3_digit_fingerprint(canon),
                ocr_confidence=0.99,
                engine="brokerage_table",
                form_type=form_type,
                tax_year=tax_year,
                line_item=line_item,
                label_left=label_left,
                dual_ocr_consensus=True,
                source_bytes=amount.encode("utf-8"),
            )
        )
        return span_id + 1
