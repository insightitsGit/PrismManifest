"""
Synthetic PDF package materialization (FEAT-6).

Writes minimal valid PDFs with embedded text so DualOcrIngestor.ingest_pdf
exercises the real PDF text-layer path (not only plain-string pages).
"""

from __future__ import annotations

from pathlib import Path

from prismmanifest.bench.corpus import BenchPackage, FinancePackBench, PackageKind


def _escape_pdf_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _pdf_safe_line(text: str) -> str:
    """
    Helvetica / PDF literal strings are WinAnsi-ish; normalize symbols that
    would otherwise be dropped (breaking multi-currency planted attacks).
    """
    return (
        text.replace("€", "EUR ")
        .replace("£", "GBP ")
        .replace("—", "-")
        .replace("–", "-")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2019", "'")
    )


def pages_to_pdf_bytes(pages: list[str]) -> bytes:
    """Build a minimal multi-page PDF with one text content stream per page."""
    objects: list[bytes] = []
    # Object 1: Catalog
    # Object 2: Pages
    # Then per page: Page, Content

    kids: list[int] = []
    obj_id = 3
    content_ids: list[int] = []
    page_ids: list[int] = []

    for page_text in pages:
        # Content stream
        lines = page_text.splitlines() or [""]
        # PDF text operators: begin text, font, position, show, end
        ops = ["BT", "/F1 10 Tf", "50 750 Td", "12 TL"]
        for i, line in enumerate(lines[:60]):
            safe = _escape_pdf_text(_pdf_safe_line(line))
            if i == 0:
                ops.append(f"({safe}) Tj")
            else:
                ops.append("T*")
                ops.append(f"({safe}) Tj")
        ops.append("ET")
        stream = "\n".join(ops).encode("latin-1", errors="replace")
        content = (
            f"{obj_id} 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode("ascii")
            + stream
            + b"\nendstream\nendobj\n"
        )
        content_ids.append(obj_id)
        objects.append(content)
        obj_id += 1

        page_id = obj_id
        page = (
            f"{page_id} 0 obj\n"
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Contents {content_ids[-1]} 0 R "
            f"/Resources << /Font << /F1 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> >> >> >>\n"
            f"endobj\n"
        ).encode("ascii")
        page_ids.append(page_id)
        objects.append(page)
        kids.append(page_id)
        obj_id += 1

    kids_str = " ".join(f"{k} 0 R" for k in kids)
    pages_obj = (
        f"2 0 obj\n<< /Type /Pages /Kids [{kids_str}] /Count {len(kids)} >>\nendobj\n"
    ).encode("ascii")
    catalog = b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"

    # Assemble with xref
    body = catalog + pages_obj + b"".join(objects)
    # Rebuild with correct object order: 1 catalog, 2 pages, then rest already numbered from 3
    # Actually catalog and pages_obj are separate; objects list starts at 3. Good.

    header = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"
    parts = [header, catalog, pages_obj, *objects]
    # Compute offsets
    offsets = [0]
    buf = bytearray()
    buf.extend(header)
    # Object 1
    offsets.append(len(buf))
    buf.extend(catalog)
    # Object 2
    offsets.append(len(buf))
    buf.extend(pages_obj)
    cursor_obj = 3
    for ob in objects:
        offsets.append(len(buf))
        buf.extend(ob)
        cursor_obj += 1

    xref_pos = len(buf)
    n_objs = cursor_obj  # next free id
    xref = [f"xref\n0 {n_objs}\n", "0000000000 65535 f \n"]
    for i in range(1, n_objs):
        xref.append(f"{offsets[i]:010d} 00000 n \n")
    trailer = (
        f"trailer\n<< /Size {n_objs} /Root 1 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF\n"
    )
    buf.extend("".join(xref).encode("ascii"))
    buf.extend(trailer.encode("ascii"))
    return bytes(buf)


def materialize_pdf_corpus(
    out_dir: str | Path,
    *,
    n_packages: int = 500,
    seed: str = "financepackbench-v2.2.0",
) -> list[Path]:
    """Write synthetic PDF packages for tax/brokerage/underwriting kinds."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    bench = FinancePackBench(seed=seed)
    for pkg in bench.iter_packages(n_packages):
        kind_dir = out / pkg.kind.value
        kind_dir.mkdir(parents=True, exist_ok=True)
        pdf_path = kind_dir / f"{pkg.package_id}.pdf"
        pdf_path.write_bytes(pages_to_pdf_bytes(pkg.pages))
        # Sidecar metadata for runners
        meta = kind_dir / f"{pkg.package_id}.json"
        import json

        meta.write_text(
            json.dumps(
                {
                    "package_id": pkg.package_id,
                    "kind": pkg.kind.value,
                    "form_type": pkg.form_type,
                    "tax_year": pkg.tax_year,
                    "doc_id": pkg.doc_id,
                    "expected_agi": pkg.expected_agi,
                    "expected_gross": pkg.expected_gross,
                    "pdf": str(pdf_path.name),
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        paths.append(pdf_path)
    return paths


def load_package_from_pdf(pdf_path: Path, *, kind: PackageKind, tax_year: int, form_type: str) -> BenchPackage:
    """Rebuild a BenchPackage shell from a materialized PDF (text via ingest)."""
    return BenchPackage(
        package_id=pdf_path.stem,
        kind=kind,
        doc_id=pdf_path.name,
        pages=[],  # filled by runner via ingest_pdf
        tax_year=tax_year,
        form_type=form_type,
        expected_agi="",
        expected_gross="",
    )
