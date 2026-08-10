"""CPU / C++ / CUDA gate latency comparison table."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np

from prismmanifest.attestation import KeyRing
from prismmanifest.bench.latency import _percentile, _sample_signed_manifest
from prismmanifest.binary_codec import encode_manifest
from prismmanifest.cuda.device import cuda_available, resolve_device_backend, verify_gate_device
from prismmanifest.cuda.verify_core import GateVerifyInput, micro_fingerprint_prefix, verify_gate_host
from prismmanifest.gate import enforce_group3_boundary


def _host_samples(iterations: int, warmup: int) -> list[float]:
    keyring = KeyRing.generate(key_id="lat-host")
    samples: list[float] = []
    for i in range(warmup + iterations):
        m, _ = _sample_signed_manifest(keyring)
        t0 = time.perf_counter()
        enforce_group3_boundary(m, public_keys=keyring, allow_pass_with_human=False)
        dt = (time.perf_counter() - t0) * 1000.0
        if i >= warmup:
            samples.append(dt)
    return samples


def _cpp_samples(iterations: int, warmup: int) -> list[float] | None:
    exe = os.environ.get("PRISMMANIFEST_GATE_ENFORCE") or ""
    path = Path(exe) if exe else Path("cpp/gate/build/Release/prismmanifest_gate_enforce.exe")
    if not path.is_file():
        return None
    keyring = KeyRing.generate(key_id="lat-cpp")
    samples: list[float] = []
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        pem = td_path / "pub.pem"
        pem.write_bytes(keyring.export_public_pem())
        for i in range(warmup + iterations):
            m, fb = _sample_signed_manifest(keyring)
            fb_path = td_path / "m.fb"
            fb_path.write_bytes(fb if fb else encode_manifest(m))
            t0 = time.perf_counter()
            proc = subprocess.run(
                [str(path), str(fb_path), str(pem), keyring.key_id],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            dt = (time.perf_counter() - t0) * 1000.0
            if i >= warmup and proc.returncode == 0:
                samples.append(dt)
    return samples or None


def _cpp_inprocess_samples(iterations: int, warmup: int) -> list[float] | None:
    from prismmanifest.cpp_bridge import cpp_inprocess_available, enforce_fb_inprocess

    if not cpp_inprocess_available():
        return None
    keyring = KeyRing.generate(key_id="lat-cpp-ip")
    pem = keyring.export_public_pem()
    samples: list[float] = []
    for i in range(warmup + iterations):
        m, fb = _sample_signed_manifest(keyring)
        raw = fb if fb else encode_manifest(m)
        t0 = time.perf_counter()
        res = enforce_fb_inprocess(raw, public_pem=pem, key_id=keyring.key_id)
        dt = (time.perf_counter() - t0) * 1000.0
        if i >= warmup and res.code == 0:
            samples.append(dt)
    return samples or None


def _device_samples(iterations: int, warmup: int, backend: str) -> list[float] | None:
    micros = np.array([450000_000000], dtype=np.int64)
    fps = np.array([micro_fingerprint_prefix(int(micros[0]))], dtype=np.uint64)
    inp = GateVerifyInput(
        disagreement_micro=np.array([0], dtype=np.int64),
        ocr_confidence=np.array([0.99], dtype=np.float64),
        span_grounded=np.array([1], dtype=np.uint8),
        anchors_verified=np.array([1], dtype=np.uint8),
        plausibility_ok=np.array([1], dtype=np.uint8),
        evidence_micro=micros,
        evidence_fp_prefix=fps,
        query_micro=micros.copy(),
        query_fp_prefix=fps.copy(),
    )
    samples: list[float] = []
    for i in range(warmup + iterations):
        t0 = time.perf_counter()
        if backend == "cpu_ref":
            verify_gate_host(inp)
        else:
            verify_gate_device(inp, backend=backend)
        dt = (time.perf_counter() - t0) * 1000.0
        if i >= warmup:
            samples.append(dt)
    return samples


def _row(name: str, samples: list[float] | None, status: str) -> dict[str, Any]:
    if not samples:
        return {
            "backend": name,
            "status": status,
            "p50_ms": None,
            "p95_ms": None,
            "p99_ms": None,
            "n": 0,
        }
    return {
        "backend": name,
        "status": status,
        "p50_ms": _percentile(samples, 50),
        "p95_ms": _percentile(samples, 95),
        "p99_ms": _percentile(samples, 99),
        "n": len(samples),
    }


def run_backend_latency(
    *,
    iterations: int = 100,
    warmup: int = 20,
    out_dir: Path | None = None,
) -> dict[str, Any]:
    rows = [
        _row("CPU_host_gate", _host_samples(iterations, warmup), "PASS"),
        _row(
            "CPU_verify_core",
            _device_samples(iterations, warmup, "cpu_ref"),
            "PASS",
        ),
    ]
    cpp = _cpp_samples(iterations, min(warmup, 5))
    rows.append(_row("C++_CLI_spawn", cpp, "PASS" if cpp else "SKIP"))
    cpp_ip = _cpp_inprocess_samples(iterations, warmup)
    rows.append(_row("C++_inprocess", cpp_ip, "PASS" if cpp_ip else "SKIP"))

    if cuda_available() and resolve_device_backend() == "cuda":
        rows.append(
            _row("CUDA", _device_samples(iterations, warmup, "cuda"), "PASS")
        )
    else:
        rows.append(
            _row(
                "CUDA",
                None,
                "SKIP: real CUDA not available (need Numba + CUDA toolkit/nvvm)",
            )
        )

    payload = {
        "family": "B6_backend_latency",
        "iterations": iterations,
        "rows": rows,
        "cuda_available": bool(cuda_available()),
        "device_backend": resolve_device_backend(),
    }
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "backend_latency.json").write_text(
            json.dumps(payload, indent=2) + "\n", encoding="utf-8"
        )
        md = [
            "# Backend latency — CPU / C++ / CUDA",
            "",
            "| Backend | Status | p50 ms | p95 ms | p99 ms | n |",
            "|---------|--------|--------|--------|--------|---|",
        ]
        for r in rows:
            md.append(
                f"| {r['backend']} | {r['status']} | "
                f"{r['p50_ms'] if r['p50_ms'] is not None else '—'} | "
                f"{r['p95_ms'] if r['p95_ms'] is not None else '—'} | "
                f"{r['p99_ms'] if r['p99_ms'] is not None else '—'} | "
                f"{r['n']} |"
            )
        (out_dir / "BACKEND_LATENCY.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return payload
