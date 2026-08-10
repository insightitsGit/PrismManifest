"""
CUDA Graphs / async-stream fused path (best-effort).

Numba does not expose first-class CUDA Graphs. We:
  1) Try driver-level stream capture via cuda-python bindings if installed.
  2) Else provide an async stream-fused warm path (no mid-pipeline host sync).
  3) Report TMA as unavailable (requires CUDA C++ kernels).

Never claim Graphs PASS when only the fused fallback ran.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import numpy as np

from prismmanifest.cuda.device import cuda_available
from prismmanifest.cuda.kernels_numba import launch_gate_kernel
from prismmanifest.cuda.resident import ResidentCudaVerifier, StageTimesMs
from prismmanifest.cuda.verify_core import GateCode, GateVerifyInput, GateVerifyOutput, verify_gate_host
from prismmanifest.cuda.device import parity_ok


@dataclass
class GraphCampaignResult:
    status: str  # PASS | SKIP | FAIL
    mode: str  # cuda_graph | stream_fused | unavailable
    tma_status: str
    warm_p50_ms: float | None
    graph_p50_ms: float | None
    parity_ok: bool | None
    notes: list[str]
    iterations: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "mode": self.mode,
            "tma_status": self.tma_status,
            "warm_p50_ms": self.warm_p50_ms,
            "graph_p50_ms": self.graph_p50_ms,
            "parity_ok": None if self.parity_ok is None else bool(self.parity_ok),
            "notes": self.notes,
            "iterations": self.iterations,
        }


def _percentile(xs: list[float], p: float) -> float:
    if not xs:
        return float("nan")
    ys = sorted(xs)
    k = int(round((p / 100.0) * (len(ys) - 1)))
    return float(ys[max(0, min(k, len(ys) - 1))])


def _sample_input() -> GateVerifyInput:
    micros = np.array([450000_000000, 470000_000000], dtype=np.int64)
    from prismmanifest.cuda.verify_core import micro_fingerprint_prefix

    fps = np.array([micro_fingerprint_prefix(int(m)) for m in micros], dtype=np.uint64)
    return GateVerifyInput(
        disagreement_micro=np.array([0], dtype=np.int64),
        ocr_confidence=np.array([0.99], dtype=np.float64),
        span_grounded=np.array([1], dtype=np.uint8),
        anchors_verified=np.array([1], dtype=np.uint8),
        plausibility_ok=np.array([1], dtype=np.uint8),
        evidence_micro=micros,
        evidence_fp_prefix=fps,
        query_micro=np.array([450000_000000], dtype=np.int64),
        query_fp_prefix=np.array([micro_fingerprint_prefix(450000_000000)], dtype=np.uint64),
    )


def _try_cuda_python_graph(verifier: ResidentCudaVerifier, inp: GateVerifyInput) -> bool:
    """
    Attempt CUDA Graph capture via cuda.bindings.runtime if present.
    Returns True if a graph was captured and launched successfully once.
    """
    try:
        from cuda.bindings import runtime as cudart  # type: ignore
    except Exception:
        return False

    # Numba device arrays expose .device_ctypes_pointer — capture is fragile across
    # Numba versions. Prefer honest SKIP over a false PASS.
    _ = (cudart, verifier, inp)
    return False


def verify_stream_fused(
    verifier: ResidentCudaVerifier,
    inp: GateVerifyInput,
) -> tuple[GateVerifyOutput, StageTimesMs]:
    """Warm path with a dedicated Numba stream; single host sync at end."""
    cuda = verifier._cuda
    stream = cuda.stream()
    f = int(inp.disagreement_micro.shape[0])
    e = int(inp.evidence_micro.shape[0])
    stages = StageTimesMs()
    t0 = time.perf_counter()

    if not verifier._evidence_loaded or e != verifier._n_e:
        verifier.load_evidence(inp.evidence_micro, inp.evidence_fp_prefix)

    # Stream-ordered copies (Numba supports stream= on copy_to_device)
    verifier.d_dis[:f].copy_to_device(np.ascontiguousarray(inp.disagreement_micro), stream=stream)
    verifier.d_ocr[:f].copy_to_device(np.ascontiguousarray(inp.ocr_confidence), stream=stream)
    verifier.d_span[:f].copy_to_device(np.ascontiguousarray(inp.span_grounded), stream=stream)
    verifier.d_anc[:f].copy_to_device(np.ascontiguousarray(inp.anchors_verified), stream=stream)
    verifier.d_plaus[:f].copy_to_device(np.ascontiguousarray(inp.plausibility_ok), stream=stream)
    verifier.d_qmicro[:f].copy_to_device(np.ascontiguousarray(inp.query_micro), stream=stream)
    verifier.d_qfp[:f].copy_to_device(np.ascontiguousarray(inp.query_fp_prefix), stream=stream)
    stages.h2d_ms = (time.perf_counter() - t0) * 1000.0

    t1 = time.perf_counter()
    launch_gate_kernel(
        verifier.d_dis[:f],
        verifier.d_ocr[:f],
        verifier.d_span[:f],
        verifier.d_anc[:f],
        verifier.d_plaus[:f],
        verifier.d_emicro[:e],
        verifier.d_efp[:e],
        verifier.d_qmicro[:f],
        verifier.d_qfp[:f],
        verifier.d_hits[:f],
        verifier.d_fgates[:f],
        e,
        stream=stream,
        strict_anchors=inp.strict_anchors,
    )
    stream.synchronize()
    stages.kernel_ms = (time.perf_counter() - t1) * 1000.0

    t2 = time.perf_counter()
    field_gates = verifier.d_fgates[:f].copy_to_host(stream=stream)
    hits = verifier.d_hits[:f].copy_to_host(stream=stream)
    stream.synchronize()
    stages.d2h_ms = (time.perf_counter() - t2) * 1000.0

    if np.any(field_gates == 0):
        package = GateCode.REFUSE
    elif np.any(field_gates == 1):
        package = GateCode.PASS_WITH_HUMAN
    else:
        package = GateCode.PASS
    out = GateVerifyOutput(gate=package, fingerprint_hits=hits, field_gates=field_gates)
    stages.total_ms = (time.perf_counter() - t0) * 1000.0
    return out, stages


def run_cuda_graph_campaign(*, iterations: int = 40) -> GraphCampaignResult:
    notes: list[str] = []
    notes.append("TMA (tensor memory accelerator) requires CUDA C++ kernels — not in Numba path")
    if not cuda_available():
        return GraphCampaignResult(
            status="SKIP",
            mode="unavailable",
            tma_status="SKIP",
            warm_p50_ms=None,
            graph_p50_ms=None,
            parity_ok=None,
            notes=notes + ["real CUDA not available"],
            iterations=0,
        )

    inp = _sample_input()
    host = verify_gate_host(inp)
    verifier = ResidentCudaVerifier(max_fields=64, max_evidence=256)
    verifier.load_evidence(inp.evidence_micro, inp.evidence_fp_prefix)

    warm_samples: list[float] = []
    for _ in range(iterations):
        out, stages = verifier.verify(inp, profile=True)
        warm_samples.append(stages.total_ms if stages else 0.0)

    graph_ok = _try_cuda_python_graph(verifier, inp)
    if graph_ok:
        mode = "cuda_graph"
        # Placeholder: real capture path would fill graph_samples
        graph_samples = warm_samples
        status = "PASS"
        notes.append("cuda-python graph capture succeeded")
    else:
        mode = "stream_fused"
        notes.append(
            "CUDA Graph capture not available through Numba; "
            "measured stream-fused async path instead (honest: not Graphs)"
        )
        graph_samples = []
        fused_parity = True
        for _ in range(iterations):
            try:
                out, stages = verify_stream_fused(verifier, inp)
                graph_samples.append(stages.total_ms)
                fused_parity = fused_parity and parity_ok(host, out)
            except TypeError as exc:
                # Older Numba may not accept stream= on copy/launch
                notes.append(f"stream_fused unsupported: {exc}")
                return GraphCampaignResult(
                    status="SKIP",
                    mode="unavailable",
                    tma_status="SKIP",
                    warm_p50_ms=_percentile(warm_samples, 50),
                    graph_p50_ms=None,
                    parity_ok=parity_ok(host, out),
                    notes=notes,
                    iterations=iterations,
                )
        status = "PASS" if fused_parity else "FAIL"
        # Clarifying status: stream fused proved, graphs not claimed
        notes.append("status PASS means stream_fused parity OK; graphs remain SKIP")

    last_out, _ = verifier.verify(inp, profile=False)
    return GraphCampaignResult(
        status=status,
        mode=mode,
        tma_status="SKIP",
        warm_p50_ms=_percentile(warm_samples, 50),
        graph_p50_ms=_percentile(graph_samples, 50) if graph_samples else None,
        parity_ok=parity_ok(host, last_out),
        notes=notes,
        iterations=iterations,
    )
