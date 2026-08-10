"""
Performance campaign: CUDA stage profile, C++ breakdown, warm residency, batching.

Implements next steps after PRISMMANIFEST-GPU-BASELINE-2026-08-09 without changing
security acceptance criteria.
"""

from __future__ import annotations

import json
import os
import statistics
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np

from prismmanifest.attestation import KeyRing
from prismmanifest.bench.latency import _percentile, _sample_signed_manifest
from prismmanifest.binary_codec import encode_manifest
from prismmanifest.cuda.device import cuda_available, parity_ok, verify_gate_device
from prismmanifest.cuda.resident import ResidentCudaVerifier
from prismmanifest.cuda.verify_core import GateVerifyInput, micro_fingerprint_prefix, verify_gate_host
from prismmanifest.gate import enforce_group3_boundary


BATCH_SIZES = (1, 8, 32, 128, 512, 1024)


def _make_input(*, fields: int = 1, evidence: int = 64) -> GateVerifyInput:
    """Synthetic SoA input; first field is a clean PASS case."""
    f = max(1, fields)
    e = max(f, evidence)
    micros = np.arange(e, dtype=np.int64) * 1000 + 450000_000000
    fps = np.array([micro_fingerprint_prefix(int(m)) for m in micros], dtype=np.uint64)
    # Queries: field i looks up evidence i
    qmicro = micros[:f].copy()
    qfp = fps[:f].copy()
    return GateVerifyInput(
        disagreement_micro=np.zeros(f, dtype=np.int64),
        ocr_confidence=np.full(f, 0.99, dtype=np.float64),
        span_grounded=np.ones(f, dtype=np.uint8),
        anchors_verified=np.ones(f, dtype=np.uint8),
        plausibility_ok=np.ones(f, dtype=np.uint8),
        evidence_micro=micros,
        evidence_fp_prefix=fps,
        query_micro=qmicro,
        query_fp_prefix=qfp,
    )


def _stats(samples: list[float]) -> dict[str, float]:
    if not samples:
        return {"n": 0, "p50_ms": 0.0, "p95_ms": 0.0, "p99_ms": 0.0, "mean_ms": 0.0}
    return {
        "n": len(samples),
        "p50_ms": _percentile(samples, 50),
        "p95_ms": _percentile(samples, 95),
        "p99_ms": _percentile(samples, 99),
        "mean_ms": float(statistics.fmean(samples)),
    }


def profile_cuda_stages(
    *,
    iterations: int = 50,
    warmup: int = 10,
    fields: int = 1,
) -> dict[str, Any]:
    """Cold-ish per-call path (alloc+upload each time) with stage breakdown via resident.profile."""
    if not cuda_available():
        return {"status": "SKIP", "reason": "CUDA not available"}

    inp = _make_input(fields=fields, evidence=max(64, fields))
    # Cold path: new allocations each call via verify_gate_device
    cold: list[float] = []
    for i in range(warmup + iterations):
        t0 = time.perf_counter()
        verify_gate_device(inp, backend="cuda")
        dt = (time.perf_counter() - t0) * 1000.0
        if i >= warmup:
            cold.append(dt)

    # Staged warm path
    verifier = ResidentCudaVerifier(max_fields=max(1024, fields), max_evidence=max(4096, fields * 4))
    verifier.load_evidence(inp.evidence_micro, inp.evidence_fp_prefix)
    stage_acc = {
        "h2d_ms": [],
        "kernel_ms": [],
        "d2h_ms": [],
        "package_ms": [],
        "total_ms": [],
    }
    for i in range(warmup + iterations):
        _out, stages = verifier.verify(inp, profile=True, reload_evidence=False)
        if i >= warmup and stages is not None:
            for k in stage_acc:
                stage_acc[k].append(getattr(stages, k))

    # Parity check warm vs host
    host = verify_gate_host(inp)
    warm_out, _ = verifier.verify(inp, profile=False)
    return {
        "status": "PASS",
        "fields": fields,
        "cold_verify_gate_device": _stats(cold),
        "warm_resident_stages_mean_ms": {k: float(statistics.fmean(v)) if v else 0.0 for k, v in stage_acc.items()},
        "warm_resident_stages_p50_ms": {k: _percentile(v, 50) if v else 0.0 for k, v in stage_acc.items()},
        "warm_resident_total": _stats(stage_acc["total_ms"]),
        "parity_warm_vs_host": bool(parity_ok(host, warm_out)),
        "resident_info": verifier.info(),
        "stage_table_markdown": _stage_table(stage_acc),
    }


def _stage_table(stage_acc: dict[str, list[float]]) -> str:
    lines = [
        "| Stage | mean ms | p50 ms |",
        "|-------|---------|--------|",
    ]
    order = ["h2d_ms", "kernel_ms", "d2h_ms", "package_ms", "total_ms"]
    labels = {
        "h2d_ms": "H→D (field upload)",
        "kernel_ms": "kernel (+ GPU sync via event)",
        "d2h_ms": "D→H",
        "package_ms": "host package",
        "total_ms": "total warm",
    }
    for k in order:
        vals = stage_acc.get(k) or []
        mean = statistics.fmean(vals) if vals else 0.0
        p50 = _percentile(vals, 50) if vals else 0.0
        lines.append(f"| {labels[k]} | {mean:.4f} | {p50:.4f} |")
    return "\n".join(lines)


def profile_cpp_breakdown(
    *,
    iterations: int = 40,
    warmup: int = 5,
) -> dict[str, Any]:
    """Separate file write, process spawn+enforce, and Python in-process enforce."""
    exe = os.environ.get("PRISMMANIFEST_GATE_ENFORCE") or ""
    path = Path(exe) if exe else Path("cpp/gate/build/Release/prismmanifest_gate_enforce.exe")
    keyring = KeyRing.generate(key_id="cpp-prof")

    py_samples: list[float] = []
    for i in range(warmup + iterations):
        m, _ = _sample_signed_manifest(keyring)
        t0 = time.perf_counter()
        enforce_group3_boundary(m, public_keys=keyring, allow_pass_with_human=False)
        if i >= warmup:
            py_samples.append((time.perf_counter() - t0) * 1000.0)

    if not path.is_file():
        return {
            "status": "SKIP",
            "reason": f"C++ binary missing: {path}",
            "python_inprocess_enforce": _stats(py_samples),
        }

    write_ms: list[float] = []
    spawn_enforce_ms: list[float] = []
    wall_ms: list[float] = []
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        pem = td_path / "pub.pem"
        pem.write_bytes(keyring.export_public_pem())
        for i in range(warmup + iterations):
            m, fb = _sample_signed_manifest(keyring)
            fb_bytes = fb if fb else encode_manifest(m)
            fb_path = td_path / "m.fb"
            t_wall0 = time.perf_counter()
            t0 = time.perf_counter()
            fb_path.write_bytes(fb_bytes)
            w = (time.perf_counter() - t0) * 1000.0
            t0 = time.perf_counter()
            proc = subprocess.run(
                [str(path), str(fb_path), str(pem), keyring.key_id],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            s = (time.perf_counter() - t0) * 1000.0
            wall = (time.perf_counter() - t_wall0) * 1000.0
            if i >= warmup and proc.returncode == 0:
                write_ms.append(w)
                spawn_enforce_ms.append(s)
                wall_ms.append(wall)

    # Null process cost: spawn `cmd /c exit 0` or python -c pass
    null_ms: list[float] = []
    for i in range(warmup + iterations):
        t0 = time.perf_counter()
        subprocess.run(
            [str(path), "--help"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if i >= warmup:
            null_ms.append((time.perf_counter() - t0) * 1000.0)

    return {
        "status": "PASS",
        "binary": str(path),
        "python_inprocess_enforce": _stats(py_samples),
        "cpp_file_write": _stats(write_ms),
        "cpp_spawn_plus_enforce": _stats(spawn_enforce_ms),
        "cpp_wall_write_plus_spawn": _stats(wall_ms),
        "cpp_binary_help_spawn_only": _stats(null_ms),
        "interpretation": (
            "cpp_spawn_plus_enforce includes process create + FlatBuffer load + OpenSSL verify. "
            "Compare to cpp_binary_help_spawn_only for lower bound on process overhead. "
            "python_inprocess_enforce is the true in-process Group-3 boundary cost."
        ),
    }


def bench_batch_throughput(
    *,
    batches: tuple[int, ...] = BATCH_SIZES,
    iterations: int = 30,
    warmup: int = 5,
    evidence: int = 256,
) -> dict[str, Any]:
    if not cuda_available():
        return {"status": "SKIP", "reason": "CUDA not available"}

    verifier = ResidentCudaVerifier(max_fields=max(batches), max_evidence=max(evidence, max(batches)))
    rows: list[dict[str, Any]] = []
    for b in batches:
        inp = _make_input(fields=b, evidence=max(evidence, b))
        verifier.load_evidence(inp.evidence_micro, inp.evidence_fp_prefix)
        samples: list[float] = []
        for i in range(warmup + iterations):
            t0 = time.perf_counter()
            out, _ = verifier.verify(inp, profile=False, reload_evidence=False)
            dt = (time.perf_counter() - t0) * 1000.0
            if i >= warmup:
                samples.append(dt)
        # host compare for batch=1 and batch=max
        host = verify_gate_host(inp)
        warm_out, _ = verifier.verify(inp, profile=False)
        st = _stats(samples)
        mean = st["mean_ms"] or 1e-9
        rows.append(
            {
                "batch": b,
                **st,
                "latency_per_field_ms": mean / b,
                "throughput_fields_per_s": (b * 1000.0) / mean,
                "parity_ok": bool(parity_ok(host, warm_out)),
            }
        )

    # CPU host batch for comparison
    cpu_rows: list[dict[str, Any]] = []
    for b in batches:
        inp = _make_input(fields=b, evidence=max(evidence, b))
        samples = []
        for i in range(warmup + iterations):
            t0 = time.perf_counter()
            verify_gate_host(inp)
            if i >= warmup:
                samples.append((time.perf_counter() - t0) * 1000.0)
        st = _stats(samples)
        mean = st["mean_ms"] or 1e-9
        cpu_rows.append(
            {
                "batch": b,
                **st,
                "latency_per_field_ms": mean / b,
                "throughput_fields_per_s": (b * 1000.0) / mean,
            }
        )

    return {
        "status": "PASS",
        "cuda_resident": rows,
        "cpu_host": cpu_rows,
        "note": "batch = number of fields verified in one kernel launch (SoA).",
    }


def run_perf_campaign(*, out_dir: Path, iterations: int = 40) -> dict[str, Any]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    from prismmanifest.cuda.graphs import run_cuda_graph_campaign
    from prismmanifest.cpp_bridge import bridge_status
    from prismmanifest.bench.backend_latency import _cpp_inprocess_samples
    from prismmanifest.bench.latency import _percentile as _pct

    cuda_prof = profile_cuda_stages(iterations=iterations, warmup=10, fields=1)
    cpp_prof = profile_cpp_breakdown(iterations=iterations, warmup=5)
    batch = bench_batch_throughput(iterations=max(20, iterations // 2), warmup=5)
    graphs = run_cuda_graph_campaign(iterations=max(20, iterations // 2)).to_dict()
    ip_samples = _cpp_inprocess_samples(iterations, warmup=5)
    cpp_inprocess = {
        "status": "PASS" if ip_samples else "SKIP",
        "p50_ms": _pct(ip_samples, 50) if ip_samples else None,
        "p99_ms": _pct(ip_samples, 99) if ip_samples else None,
        "n": len(ip_samples or []),
        "bridge": bridge_status(),
    }

    payload = {
        "campaign": "PRISMMANIFEST-PERF-NEXT-2026-08-09",
        "baseline_ref": "PRISMMANIFEST-GPU-BASELINE-2026-08-09",
        "cuda_stages": cuda_prof,
        "cpp_breakdown": cpp_prof,
        "cpp_inprocess": cpp_inprocess,
        "cuda_graphs": graphs,
        "batch": batch,
        "improvements": [
            "Moved @cuda.jit kernel to module-level (no per-request redefinition).",
            "Added ResidentCudaVerifier for warm/persistent GPU buffers.",
            "Profiled C++ spawn vs Python in-process enforce.",
            "In-process C++ DLL (prismmanifest_c) via ctypes.",
            "Stream-fused CUDA path + Graphs/TMA status (honest SKIP when unavailable).",
        ],
    }
    (out_dir / "perf_campaign.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    (out_dir / "PERF_CAMPAIGN.md").write_text(_to_markdown(payload), encoding="utf-8")
    return payload


def _to_markdown(payload: dict[str, Any]) -> str:
    c = payload.get("cuda_stages") or {}
    p = payload.get("cpp_breakdown") or {}
    b = payload.get("batch") or {}
    lines = [
        "# PrismManifest Performance Campaign",
        "",
        f"- campaign: `{payload.get('campaign')}`",
        f"- baseline ref: `{payload.get('baseline_ref')}`",
        "",
        "## 1. CUDA stages (warm resident)",
        "",
    ]
    if c.get("status") == "PASS":
        lines.append(c.get("stage_table_markdown") or "")
        lines.append("")
        cold = c.get("cold_verify_gate_device") or {}
        warm = c.get("warm_resident_total") or {}
        lines.append(
            f"- cold `verify_gate_device` p50: **{cold.get('p50_ms', 0):.3f} ms**"
        )
        lines.append(
            f"- warm resident total p50: **{warm.get('p50_ms', 0):.3f} ms**"
        )
        lines.append(f"- parity warm vs host: `{c.get('parity_warm_vs_host')}`")
    else:
        lines.append(f"SKIP: {c.get('reason')}")

    lines += ["", "## 2. C++ latency breakdown", ""]
    if p.get("status") == "PASS":
        for key in (
            "python_inprocess_enforce",
            "cpp_file_write",
            "cpp_spawn_plus_enforce",
            "cpp_wall_write_plus_spawn",
            "cpp_binary_help_spawn_only",
        ):
            st = p.get(key) or {}
            lines.append(
                f"- **{key}**: p50={st.get('p50_ms', 0):.3f} ms, p99={st.get('p99_ms', 0):.3f} ms"
            )
        lines.append("")
        lines.append(p.get("interpretation") or "")
    else:
        lines.append(f"SKIP/partial: {p.get('reason', p.get('status'))}")

    lines += ["", "## 3. Batch throughput (CUDA resident vs CPU host)", ""]
    lines.append("| batch | CUDA p50 ms | CUDA fields/s | CPU p50 ms | CPU fields/s | parity |")
    lines.append("|------:|------------:|--------------:|-----------:|-------------:|:------:|")
    cuda_rows = {r["batch"]: r for r in (b.get("cuda_resident") or [])}
    cpu_rows = {r["batch"]: r for r in (b.get("cpu_host") or [])}
    for batch in BATCH_SIZES:
        cr = cuda_rows.get(batch, {})
        hr = cpu_rows.get(batch, {})
        lines.append(
            f"| {batch} | {cr.get('p50_ms', 0):.4f} | {cr.get('throughput_fields_per_s', 0):.0f} | "
            f"{hr.get('p50_ms', 0):.4f} | {hr.get('throughput_fields_per_s', 0):.0f} | "
            f"{cr.get('parity_ok', '')} |"
        )

    lines += [
        "",
        "## Improvements landed",
        "",
    ]
    for item in payload.get("improvements") or []:
        lines.append(f"- {item}")
    lines.append("")
    lines.append(
        "## Still next\n\n"
        "5. GPU-resident LLM → PrismManifest CUDA → Group 3 E2E\n"
        "6. Real-document + real-LLM critical FA\n"
        "7. Package pilot\n"
    )
    return "\n".join(lines)
