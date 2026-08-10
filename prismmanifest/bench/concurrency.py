"""
Benchmark 6 — Concurrent host-gate verification stress.

Levels: 1, 10, 100, 1000, 10000 concurrent requests (thread pool).
"""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from prismmanifest.attestation import KeyRing, sign_manifest
from prismmanifest.bench.latency import _sample_signed_manifest
from prismmanifest.gate import GateDecision, enforce_group3_boundary


LEVELS = (1, 10, 100, 1_000, 10_000)


@dataclass
class ConcurrencyLevelResult:
    concurrency: int
    completed: int
    errors: int
    accepts: int
    p50_ms: float
    p95_ms: float
    p99_ms: float
    throughput_rps: float
    wall_s: float

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


def _pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    k = (len(ordered) - 1) * (p / 100.0)
    f = int(k)
    c = min(f + 1, len(ordered) - 1)
    if f == c:
        return ordered[f]
    return ordered[f] + (ordered[c] - ordered[f]) * (k - f)


def run_concurrency_bench(
    *,
    levels: tuple[int, ...] = LEVELS,
    out_dir: Path | None = None,
    max_level: int | None = None,
) -> dict[str, Any]:
    keyring = KeyRing.generate(key_id="b6-conc")
    manifest, _fb = _sample_signed_manifest(keyring)
    # Fresh signature per enforce would hit replay — use unsigned? No: enforce needs signature.
    # Use unique manifests per request to avoid replay cache collisions.
    results: list[ConcurrencyLevelResult] = []
    for n in levels:
        if max_level is not None and n > max_level:
            break
        samples: list[float] = []
        errors = 0
        accepts = 0

        def one(_: int) -> tuple[float, bool]:
            m, _ = _sample_signed_manifest(keyring)
            t0 = time.perf_counter()
            try:
                r = enforce_group3_boundary(m, public_keys=keyring, allow_pass_with_human=False)
                ok = r.decision is GateDecision.ACCEPT
            except Exception:  # noqa: BLE001
                return (time.perf_counter() - t0) * 1000.0, False
            return (time.perf_counter() - t0) * 1000.0, ok

        wall0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=min(n, 256)) as pool:
            futs = [pool.submit(one, i) for i in range(n)]
            for fut in as_completed(futs):
                ms, ok = fut.result()
                samples.append(ms)
                if ok:
                    accepts += 1
                else:
                    errors += 1
        wall = time.perf_counter() - wall0
        results.append(
            ConcurrencyLevelResult(
                concurrency=n,
                completed=len(samples),
                errors=errors,
                accepts=accepts,
                p50_ms=_pct(samples, 50),
                p95_ms=_pct(samples, 95),
                p99_ms=_pct(samples, 99),
                throughput_rps=(len(samples) / wall) if wall > 0 else 0.0,
                wall_s=wall,
            )
        )

    payload = {
        "family": "B6_concurrency",
        "backend": "host_python",
        "levels": [r.to_dict() for r in results],
        "note": "CUDA column added when real Numba CUDA path is available on host",
    }
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "concurrency.json").write_text(
            json.dumps(payload, indent=2) + "\n", encoding="utf-8"
        )
        md = [
            "# Benchmark 6 — Concurrency",
            "",
            "| Concurrency | p50 ms | p95 ms | p99 ms | throughput rps | errors |",
            "|-------------|--------|--------|--------|----------------|--------|",
        ]
        for r in results:
            md.append(
                f"| {r.concurrency} | {r.p50_ms:.3f} | {r.p95_ms:.3f} | "
                f"{r.p99_ms:.3f} | {r.throughput_rps:.1f} | {r.errors} |"
            )
        (out_dir / "CONCURRENCY.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return payload
