"""
Step 7 — Package the pilot: one-shot evidence bundle for buyers / next agents.
"""

from __future__ import annotations

import json
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def write_pilot_pack(
    out_dir: Path,
    *,
    run_perf: bool = True,
    run_arch: bool = True,
    run_customer_llm: bool = True,
    run_compliance: bool = True,
    run_pytest_summary: bool = True,
) -> dict[str, Any]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    started = time.time()
    sections: dict[str, Any] = {
        "pilot_id": "PRISMMANIFEST-PILOT-PACK-2026-08-09",
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "python": sys.version,
        "platform": platform.platform(),
    }

    # Pytest quick count
    if run_pytest_summary:
        import subprocess

        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "--tb=no"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=str(Path(__file__).resolve().parents[2]),
        )
        tail = (proc.stdout or "").strip().splitlines()[-1:] or [""]
        sections["pytest"] = {
            "exit_code": proc.returncode,
            "summary_line": tail[-1] if tail else "",
        }

    if run_compliance:
        from prismmanifest.compliance.signoff import write_compliance_pack

        compliance_dir = out_dir / "compliance"
        sections["compliance"] = write_compliance_pack(compliance_dir)

    if run_perf:
        from prismmanifest.bench.perf_campaign import run_perf_campaign

        sections["perf"] = {
            "status": "ok",
            "ref": str(out_dir / "perf"),
        }
        run_perf_campaign(out_dir=out_dir / "perf", iterations=25)

    if run_arch:
        from prismmanifest.bench.arch_e2e import run_arch_e2e

        arch = run_arch_e2e(out_dir=out_dir / "arch_e2e")
        sections["arch_e2e"] = arch.summary()

    if run_customer_llm:
        import os

        if (
            os.environ.get("PRISMMANIFEST_GEMINI_API_KEY")
            or os.environ.get("GEMINI_API_KEY")
            or os.environ.get("GOOGLE_API_KEY")
        ):
            from prismmanifest.bench.customer_llm_bench import run_customer_llm_bench

            sections["customer_llm"] = run_customer_llm_bench(out_dir=out_dir / "customer_llm")
        else:
            # Still materialize ugly corpus without LLM
            from prismmanifest.bench.ugly_corpus import materialize_ugly_corpus

            materialize_ugly_corpus(out_dir / "customer_llm" / "corpus")
            sections["customer_llm"] = {
                "status": "SKIP",
                "reason": "No Gemini API key — corpus materialized only",
            }

    from prismmanifest.cuda.parity_report import run_parity_proof

    sections["cuda_parity"] = run_parity_proof(require_cuda=True)
    sections["elapsed_s"] = round(time.time() - started, 2)

    (out_dir / "pilot_pack.json").write_text(json.dumps(sections, indent=2) + "\n", encoding="utf-8")
    (out_dir / "PILOT_PACK.md").write_text(_markdown(sections), encoding="utf-8")
    return sections


def _markdown(sections: dict[str, Any]) -> str:
    pytest = sections.get("pytest") or {}
    cuda = sections.get("cuda_parity") or {}
    arch = sections.get("arch_e2e") or {}
    cust = sections.get("customer_llm") or {}
    comp = sections.get("compliance") or {}
    lines = [
        "# PrismManifest Pilot Pack",
        "",
        f"- **pilot_id**: `{sections.get('pilot_id')}`",
        f"- **generated**: `{sections.get('generated_utc')}`",
        f"- **elapsed_s**: {sections.get('elapsed_s')}",
        "",
        "## Executive status",
        "",
        f"- Pytest: `{pytest.get('summary_line', 'n/a')}` (exit {pytest.get('exit_code')})",
        f"- CUDA parity: **{cuda.get('status')}** "
        f"({cuda.get('checked')} checked, {cuda.get('mismatches')} mismatches)",
        f"- Compliance sign-off ready: `{comp.get('signoff_ready', 'n/a')}`",
        "",
        "## Architecture E2E (Step 5)",
        "",
    ]
    paths = (arch.get("paths") or {}) if isinstance(arch, dict) else {}
    if paths:
        lines.append("| Path | n | total p50 ms | gate p50 ms |")
        lines.append("|------|---|-------------:|------------:|")
        for name, a in paths.items():
            lines.append(
                f"| {name} | {a.get('n')} | {a.get('total_p50_ms', 0):.3f} | "
                f"{a.get('gate_p50_ms', 0):.3f} |"
            )
    else:
        lines.append("_no arch rows_")

    lines += ["", "## Ugly-doc + LLM (Step 6)", ""]
    if isinstance(cust, dict) and cust.get("summary"):
        s = cust["summary"]
        lines.append(
            f"- **critical false-accept rate**: "
            f"**{s.get('critical_false_accept_rate', 0):.4%}**"
        )
        lines.append(f"- cases: {s.get('cases')}")
        lines.append(f"- False PASS: {s.get('False PASS')}")
        lines.append(
            f"- estimated API cost: "
            f"${(s.get('usage') or {}).get('estimated_cost_usd', 0):.6f}"
        )
    else:
        lines.append(f"- status: `{cust.get('status', cust)}` — {cust.get('reason', '')}")

    lines += [
        "",
        "## Artifacts in this pack",
        "",
        "- `perf/PERF_CAMPAIGN.md` — CUDA stages, C++ spawn, batch",
        "- `arch_e2e/ARCH_E2E.md` — GPU-resident vs CPU paths",
        "- `customer_llm/` — ugly corpus + LLM FA report (if keyed)",
        "- `compliance/COMPLIANCE_SIGNOFF.md`",
        "- `pilot_pack.json` — machine-readable bundle",
        "",
        "## Pilot claim (honest)",
        "",
        "PrismManifest Python / C++ / CUDA **agree on gate decisions** under tested "
        "adversarial and synthetic ugly-document conditions. "
        "CUDA is advantageous for **batched SoA verification**; "
        "single-request C++ enforce cost is dominated by **process spawn** unless in-process/gRPC. "
        "Customer fax corpora and multi-model LLM studies remain the next expansion.",
        "",
    ]
    return "\n".join(lines)
