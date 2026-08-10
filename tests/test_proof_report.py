"""Production proof report writer."""

from __future__ import annotations

import json

from prismmanifest.bench.proof_report import write_proof_report
from prismmanifest.cli import main


def test_write_proof_report_creates_files(tmp_path):
    proof = write_proof_report(
        tmp_path / "proof",
        text_packages=8,
        pdf_packages=4,
        latency_iterations=40,
        include_planted=True,
        run_pdf=True,
    )
    md = tmp_path / "proof" / "PROOF_REPORT.md"
    js = tmp_path / "proof" / "proof.json"
    assert md.is_file()
    assert js.is_file()
    text = md.read_text(encoding="utf-8")
    assert "PrismManifest Production Proof Report" in text
    assert "cuda_available" in text.lower() or "CUDA" in text
    data = json.loads(js.read_text(encoding="utf-8"))
    assert data["text_bench"] is not None
    assert data["latency"] is not None
    assert "device_backend" in data
    assert proof.cuda_available is False or proof.cuda_available is True
    # PDF ran or was explicitly skipped with reason
    assert data["pdf_bench"] is not None or data["pdf_skipped"] is True


def test_cli_proof(tmp_path):
    out = tmp_path / "reports" / "proof"
    code = main(
        [
            "proof",
            "--out",
            str(out),
            "--text-packages",
            "6",
            "--pdf-packages",
            "3",
            "--latency-iters",
            "30",
        ]
    )
    assert code == 0
    assert (out / "PROOF_REPORT.md").is_file()
    assert (out / "proof.json").is_file()
