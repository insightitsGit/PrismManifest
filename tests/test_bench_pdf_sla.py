"""PDF-path FinancePackBench SLA runner."""

from __future__ import annotations

from prismmanifest.bench.runner import run_financepackbench_pdf
from prismmanifest.cli import main


def test_run_financepackbench_pdf_planted_zero_fa(tmp_path):
    report = run_financepackbench_pdf(
        n_packages=6,
        out_dir=tmp_path / "pdf",
        include_planted=True,
        measure_latency=False,
        check_cuda_parity=True,
    )
    assert report.total_packages == 6
    assert report.planted_total > 0
    assert report.planted_false_accepts == 0
    assert report.passes >= 1
    # PDFs were materialized
    assert any((tmp_path / "pdf").rglob("*.pdf"))


def test_cli_bench_pdf(tmp_path):
    out = tmp_path / "corpus"
    code = main(["bench-pdf", "--packages", "3", "--out", str(out), "--no-planted"])
    assert code in (0, 3)  # sla may flap on refuse rate; path must run
    assert any(out.rglob("*.pdf"))
