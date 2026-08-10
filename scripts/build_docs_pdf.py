#!/usr/bin/env python3
"""
Build PDF documentation packs from Markdown sources (pure Python via fpdf2).

Usage:
  python scripts/build_docs_pdf.py
  python scripts/build_docs_pdf.py --out docs/pdf
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

DOC_PACK: list[tuple[str, Path]] = [
    ("00_README", ROOT / "README.md"),
    ("01_USAGE_FOR_ENGINEERS_AND_ARCHITECTS", ROOT / "docs" / "USAGE_FOR_ENGINEERS_AND_ARCHITECTS.md"),
    ("02_MASTER_SPECIFICATION", ROOT / "docs" / "PRISMMANIFEST_MASTER_SPECIFICATION.md"),
    ("03_SYSTEM_DESIGN", ROOT / "docs" / "PRISMMANIFEST_SYSTEM_DESIGN.md"),
    ("04_IMPLEMENTATION_PLAN", ROOT / "docs" / "PRISMMANIFEST_IMPLEMENTATION_PLAN.md"),
    ("05_G4_ADVERSARIAL_SUITE", ROOT / "docs" / "FINANCEPACKBENCH_G4_ADVERSARIAL_SUITE.md"),
    ("06_PROMPT_INJECTION_SEMANTICS", ROOT / "docs" / "FINANCEPACKBENCH_PROMPT_INJECTION_SEMANTICS.md"),
    ("07_PILOT_DEPLOY", ROOT / "docs" / "handoff" / "PILOT_DEPLOY.md"),
    ("08_PUBLISHING", ROOT / "docs" / "PUBLISHING.md"),
    ("09_DOCS_INDEX", ROOT / "docs" / "README.md"),
]


def _latin1_safe(text: str) -> str:
    """fpdf core fonts are Latin-1; replace common Unicode punctuation."""
    repl = {
        "\u2014": "-",
        "\u2013": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2026": "...",
        "\u00a0": " ",
        "\u2192": "->",
        "\u2264": "<=",
        "\u2265": ">=",
        "\u2248": "~",
        "\u00b7": "-",
        "\u2022": "*",
        "\u2713": "[OK]",
        "\u2717": "[X]",
        "\ufffd": "?",
    }
    for k, v in repl.items():
        text = text.replace(k, v)
    return text.encode("latin-1", errors="replace").decode("latin-1")


def _strip_md_inline(text: str) -> str:
    text = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    text = re.sub(r"\*([^*]+)\*", r"\1", text)
    text = re.sub(r"__([^_]+)__", r"\1", text)
    return text


class DocPDF:
    def __init__(self) -> None:
        from fpdf import FPDF

        class _PDF(FPDF):
            def footer(self) -> None:
                self.set_y(-15)
                self.set_font("Helvetica", "I", 8)
                self.set_text_color(110, 110, 110)
                self.cell(0, 10, f"PrismManifest documentation  |  page {self.page_no()}/{{nb}}", align="C")

        self.pdf = _PDF(format="Letter", unit="mm")
        self.pdf.alias_nb_pages()
        self.pdf.set_auto_page_break(auto=True, margin=18)
        self.pdf.add_page()
        self.pdf.set_margins(18, 18, 18)

    def _ensure_page(self) -> None:
        if self.pdf.page_no() == 0:
            self.pdf.add_page()

    def heading(self, level: int, text: str) -> None:
        self._ensure_page()
        sizes = {1: 18, 2: 14, 3: 12, 4: 11}
        size = sizes.get(level, 11)
        self.pdf.ln(4 if level <= 2 else 2)
        self.pdf.set_font("Helvetica", "B", size)
        self.pdf.set_text_color(11, 61, 92)
        self.pdf.multi_cell(0, size * 0.45 + 2, _latin1_safe(_strip_md_inline(text)))
        self.pdf.set_text_color(20, 20, 20)

    def para(self, text: str) -> None:
        self._ensure_page()
        self.pdf.set_x(self.pdf.l_margin)
        self.pdf.set_font("Helvetica", size=10)
        self.pdf.multi_cell(0, 5, _latin1_safe(_strip_md_inline(text)))
        self.pdf.ln(1)

    def code_block(self, text: str) -> None:
        self._ensure_page()
        self.pdf.set_x(self.pdf.l_margin)
        self.pdf.set_font("Courier", size=8)
        self.pdf.set_fill_color(244, 246, 248)
        for line in text.splitlines() or [""]:
            self.pdf.set_x(self.pdf.l_margin)
            self.pdf.multi_cell(0, 4, _latin1_safe(line[:500]), fill=True)
        self.pdf.ln(2)
        self.pdf.set_font("Helvetica", size=10)

    def bullet(self, text: str, ordered: bool = False, idx: int = 1) -> None:
        self._ensure_page()
        self.pdf.set_x(self.pdf.l_margin)
        prefix = f"{idx}. " if ordered else "* "
        self.pdf.set_font("Helvetica", size=10)
        self.pdf.multi_cell(0, 5, _latin1_safe(prefix + _strip_md_inline(text)))

    def table(self, rows: list[list[str]]) -> None:
        if not rows:
            return
        self._ensure_page()
        cols = max(len(r) for r in rows)
        usable = self.pdf.epw
        col_w = usable / max(cols, 1)
        for ri, row in enumerate(rows):
            cells = [(c if c is not None else "") for c in row]
            while len(cells) < cols:
                cells.append("")
            cells = [_strip_md_inline(c) for c in cells]
            # Skip separator rows
            if all(re.fullmatch(r"[\s:\-]*", c or "") for c in cells):
                continue
            if ri == 0:
                self.pdf.set_font("Helvetica", "B", 8)
                self.pdf.set_fill_color(232, 238, 243)
            else:
                self.pdf.set_font("Helvetica", size=8)
                self.pdf.set_fill_color(255, 255, 255)
            # Single-line truncated cells to avoid nested multi_cell width bugs
            line = " | ".join(_latin1_safe(c)[:40] for c in cells)
            self.pdf.set_x(self.pdf.l_margin)
            if self.pdf.get_y() + 6 > self.pdf.page_break_trigger:
                self.pdf.add_page()
            self.pdf.cell(usable, 6, line[:180], border=1, fill=True)
            self.pdf.ln()
        self.pdf.ln(2)
        self.pdf.set_font("Helvetica", size=10)
        self.pdf.set_x(self.pdf.l_margin)

    def rule(self) -> None:
        self._ensure_page()
        self.pdf.set_x(self.pdf.l_margin)
        y = self.pdf.get_y() + 2
        self.pdf.set_draw_color(180, 180, 180)
        self.pdf.line(self.pdf.l_margin, y, self.pdf.l_margin + self.pdf.epw, y)
        self.pdf.ln(4)

    def render_markdown(self, md: str, title: str) -> None:
        self.heading(1, title)
        self.rule()
        lines = md.replace("\r\n", "\n").split("\n")
        i = 0
        in_code = False
        code_buf: list[str] = []
        para_buf: list[str] = []
        table_buf: list[list[str]] = []
        ol = 0

        def flush_para() -> None:
            nonlocal para_buf
            if para_buf:
                self.para(" ".join(para_buf))
                para_buf = []

        def flush_table() -> None:
            nonlocal table_buf
            if table_buf:
                # drop markdown separator rows like |---|
                cleaned = []
                for row in table_buf:
                    joined = "".join(row)
                    if re.fullmatch(r"[\s:\-|]+", joined):
                        continue
                    cleaned.append(row)
                self.table(cleaned)
                table_buf = []

        while i < len(lines):
            line = lines[i]
            if line.strip().startswith("```"):
                flush_para()
                flush_table()
                if in_code:
                    self.code_block("\n".join(code_buf))
                    code_buf = []
                    in_code = False
                else:
                    in_code = True
                i += 1
                continue
            if in_code:
                code_buf.append(line)
                i += 1
                continue

            if line.strip().startswith("|") and "|" in line.strip()[1:]:
                flush_para()
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                table_buf.append(cells)
                i += 1
                continue
            else:
                flush_table()

            if re.match(r"^#{1,6}\s+", line):
                flush_para()
                m = re.match(r"^(#{1,6})\s+(.*)$", line)
                assert m
                self.heading(len(m.group(1)), m.group(2).strip())
                ol = 0
                i += 1
                continue

            if re.match(r"^---+\s*$", line.strip()):
                flush_para()
                self.rule()
                i += 1
                continue

            if re.match(r"^>\s?", line):
                flush_para()
                self.para(line.lstrip("> ").strip())
                i += 1
                continue

            m_ul = re.match(r"^[-*]\s+(.*)$", line)
            if m_ul:
                flush_para()
                self.bullet(m_ul.group(1))
                i += 1
                continue

            m_ol = re.match(r"^(\d+)\.\s+(.*)$", line)
            if m_ol:
                flush_para()
                ol = int(m_ol.group(1))
                self.bullet(m_ol.group(2), ordered=True, idx=ol)
                i += 1
                continue

            if not line.strip():
                flush_para()
                i += 1
                continue

            para_buf.append(line.strip())
            i += 1

        flush_para()
        flush_table()
        if in_code and code_buf:
            self.code_block("\n".join(code_buf))

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.pdf.output(str(path))


def build_one(src: Path, out_pdf: Path, title: str) -> None:
    md = src.read_text(encoding="utf-8")
    doc = DocPDF()
    doc.render_markdown(md, title=title)
    doc.save(out_pdf)


def build_combined(sources: list[tuple[str, Path]], out_pdf: Path) -> None:
    doc = DocPDF()
    doc.heading(1, "PrismManifest Full Documentation Pack")
    doc.para("Apache-2.0 open-source package for engineers and AI architects.")
    doc.para("Generated by scripts/build_docs_pdf.py")
    doc.rule()
    for stem, path in sources:
        if not path.is_file():
            continue
        title = stem.replace("_", " ")
        md = path.read_text(encoding="utf-8")
        doc.pdf.add_page()
        doc.render_markdown(md, title=f"PrismManifest — {title}")
        doc.para(f"Source: {path.relative_to(ROOT).as_posix()}")
    doc.save(out_pdf)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build PrismManifest PDF documentation")
    ap.add_argument("--out", type=Path, default=ROOT / "docs" / "pdf")
    ap.add_argument("--skip-combined", action="store_true")
    args = ap.parse_args(argv)
    out_dir: Path = args.out
    out_dir.mkdir(parents=True, exist_ok=True)

    index_lines = [
        "# PrismManifest PDF Documentation",
        "",
        "Generated PDFs for open-source / PyPI consumers.",
        "",
        "| File | Source |",
        "|------|--------|",
    ]
    built: list[Path] = []
    for stem, src in DOC_PACK:
        if not src.is_file():
            print(f"SKIP missing {src}", file=sys.stderr)
            continue
        title = "PrismManifest — " + stem.split("_", 1)[-1].replace("_", " ")
        pdf_path = out_dir / f"{stem}.pdf"
        print(f"Building {pdf_path.name} from {src.relative_to(ROOT)} ...")
        try:
            build_one(src, pdf_path, title=title)
            built.append(pdf_path)
            index_lines.append(
                f"| [{pdf_path.name}](./{pdf_path.name}) | `{src.relative_to(ROOT).as_posix()}` |"
            )
        except Exception as exc:  # noqa: BLE001
            print(f"FAIL {stem}: {exc}", file=sys.stderr)
            import traceback

            traceback.print_exc()
            return 1

    if not args.skip_combined and built:
        combined = out_dir / "PRISMMANIFEST_FULL_DOCUMENTATION.pdf"
        print(f"Building combined {combined.name} ...")
        build_combined([(s, p) for s, p in DOC_PACK if p.is_file()], combined)
        index_lines.append(f"| [{combined.name}](./{combined.name}) | all sources above |")

    index_lines += [
        "",
        "Regenerate:",
        "",
        "```powershell",
        "python scripts/build_docs_pdf.py",
        "```",
        "",
    ]
    (out_dir / "README.md").write_text("\n".join(index_lines) + "\n", encoding="utf-8")
    print(f"Wrote {len(built)} PDFs -> {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
