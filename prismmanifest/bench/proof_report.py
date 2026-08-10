"""
Production proof report writer.

Runs host latency, text FinancePackBench, optional PDF-path bench, and records
CUDA availability into PROOF_REPORT.md + proof.json.
"""

from __future__ import annotations

import json
import platform
import sys
import time
import traceback
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from prismmanifest.bench.latency import HOST_GATE_P99_SLO_MS, measure_host_gate_latency
from prismmanifest.bench.runner import BenchReport, run_financepackbench, run_financepackbench_pdf
from prismmanifest.cuda.device import cuda_available, resolve_device_backend


@dataclass
class ProofReport:
    generated_at_unix: int
    python: str
    platform: str
    cuda_available: bool
    device_backend: str
    latency: dict[str, Any] | None = None
    text_bench: dict[str, Any] | None = None
    pdf_bench: dict[str, Any] | None = None
    pdf_skipped: bool = False
    pdf_skip_reason: str = ""
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _bench_summary(report: BenchReport) -> dict[str, Any]:
    return {
        "total_packages": report.total_packages,
        "critical_fields": report.critical_fields,
        "false_accept_rate": report.false_accept_rate,
        "escalation_rate": report.escalation_rate,
        "cuda_parity_rate": report.cuda_parity_rate,
        "planted_false_accepts": report.planted_false_accepts,
        "planted_total": report.planted_total,
        "passes": report.passes,
        "escalations": report.escalations,
        "refuses": report.refuses,
        "kind_counts": report.kind_counts,
        "device_backend": report.device_backend,
        "cuda_parity_skipped": report.cuda_parity_skipped,
        "latency": report.latency.to_dict() if report.latency else None,
        "sla_pass": report.sla_pass(),
    }


def _render_markdown(proof: ProofReport) -> str:
    lat = proof.latency or {}
    text = proof.text_bench or {}
    pdf = proof.pdf_bench or {}
    lines = [
        "# PrismManifest Production Proof Report",
        "",
        f"Generated: `{proof.generated_at_unix}` (unix)",
        f"Python: `{proof.python}`",
        f"Platform: `{proof.platform}`",
        "",
        "## CUDA / device",
        "",
        f"- **cuda_available**: `{proof.cuda_available}`",
        f"- **device_backend**: `{proof.device_backend}`",
        "",
        f"> Note: `cuda_sim` is a host-predicate self-check only — not real GPU parity. "
        f"Real CUDA requires Numba + a GPU.",
        "",
        "## Host gate latency",
        "",
    ]
    if lat:
        lines.extend(
            [
                f"- iterations: {lat.get('iterations')}",
                f"- p50_ms: {lat.get('p50_ms')}",
                f"- p99_ms: {lat.get('p99_ms')}",
                f"- slo_ms: {lat.get('slo_ms', HOST_GATE_P99_SLO_MS)}",
                f"- slo_pass: `{lat.get('slo_pass')}`",
                "",
            ]
        )
    else:
        lines.extend(["_Latency measurement not run._", ""])

    lines.extend(
        [
            "## FinancePackBench (text)",
            "",
            f"- packages: {text.get('total_packages')}",
            f"- passes: {text.get('passes')}",
            f"- planted_false_accepts: {text.get('planted_false_accepts')}",
            f"- planted_total: {text.get('planted_total')}",
            f"- false_accept_rate: {text.get('false_accept_rate')}",
            f"- escalation_rate: {text.get('escalation_rate')}",
            f"- sla_pass: `{text.get('sla_pass')}`",
            f"- kind_counts: `{text.get('kind_counts')}`",
            "",
            "## FinancePackBench (PDF path)",
            "",
        ]
    )
    if proof.pdf_skipped:
        lines.extend([f"_Skipped_: {proof.pdf_skip_reason or 'not feasible'}", ""])
    elif pdf:
        lines.extend(
            [
                f"- packages: {pdf.get('total_packages')}",
                f"- passes: {pdf.get('passes')}",
                f"- planted_false_accepts: {pdf.get('planted_false_accepts')}",
                f"- planted_total: {pdf.get('planted_total')}",
                f"- false_accept_rate: {pdf.get('false_accept_rate')}",
                f"- sla_pass: `{pdf.get('sla_pass')}`",
                "",
            ]
        )
    else:
        lines.extend(["_PDF bench not run._", ""])

    if proof.notes:
        lines.extend(["## Notes", ""])
        for n in proof.notes:
            lines.append(f"- {n}")
        lines.append("")

    lines.extend(
        [
            "## How to reproduce",
            "",
            "```",
            "prismmanifest-gate latency --iterations 200",
            "prismmanifest-gate bench --packages 100",
            "prismmanifest-gate bench-pdf --packages 20 --out .corpus/pdf",
            "prismmanifest-gate proof --out reports/proof",
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def write_proof_report(
    out_dir: str | Path,
    *,
    text_packages: int = 100,
    pdf_packages: int = 20,
    latency_iterations: int = 200,
    include_planted: bool = True,
    run_pdf: bool = True,
) -> ProofReport:
    """
    Run production proof suite and write ``PROOF_REPORT.md`` + ``proof.json``.

    PDF bench is attempted when ``run_pdf`` is True; failures are recorded as
    skipped (feasibility gate) rather than aborting the whole report.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    backend = resolve_device_backend(prefer_cuda=True)
    notes: list[str] = []
    if not cuda_available():
        notes.append(
            "CUDA not available in this environment; device_backend falls back to cuda_sim "
            "(predicate self-check only)."
        )

    latency_report = measure_host_gate_latency(iterations=latency_iterations)
    text_report = run_financepackbench(
        n_packages=text_packages,
        include_planted=include_planted,
        measure_latency=False,
        check_cuda_parity=True,
    )

    pdf_summary: dict[str, Any] | None = None
    pdf_skipped = False
    pdf_skip_reason = ""
    if run_pdf and pdf_packages > 0:
        pdf_out = out / "pdf_corpus"
        try:
            pdf_report = run_financepackbench_pdf(
                n_packages=pdf_packages,
                out_dir=pdf_out,
                include_planted=include_planted,
                measure_latency=False,
                check_cuda_parity=True,
            )
            pdf_summary = _bench_summary(pdf_report)
        except Exception as exc:  # noqa: BLE001 — feasibility gate
            pdf_skipped = True
            pdf_skip_reason = f"{type(exc).__name__}: {exc}"
            notes.append(f"PDF bench skipped: {pdf_skip_reason}")
            notes.append(traceback.format_exc(limit=3))
    else:
        pdf_skipped = True
        pdf_skip_reason = "PDF bench disabled (run_pdf=False or pdf_packages=0)"

    proof = ProofReport(
        generated_at_unix=int(time.time()),
        python=sys.version.split()[0],
        platform=platform.platform(),
        cuda_available=cuda_available(),
        device_backend=backend,
        latency=latency_report.to_dict(),
        text_bench=_bench_summary(text_report),
        pdf_bench=pdf_summary,
        pdf_skipped=pdf_skipped,
        pdf_skip_reason=pdf_skip_reason,
        notes=notes,
    )

    (out / "proof.json").write_text(json.dumps(proof.to_dict(), indent=2) + "\n", encoding="utf-8")
    (out / "PROOF_REPORT.md").write_text(_render_markdown(proof), encoding="utf-8")
    return proof
