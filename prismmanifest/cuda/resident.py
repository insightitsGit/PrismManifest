"""Persistent GPU-resident verification (warm path)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from prismmanifest.cuda.device import cuda_available
from prismmanifest.cuda.kernels_numba import launch_gate_kernel
from prismmanifest.cuda.verify_core import GateCode, GateVerifyInput, GateVerifyOutput


@dataclass
class StageTimesMs:
    h2d_ms: float = 0.0
    alloc_ms: float = 0.0
    kernel_ms: float = 0.0
    sync_ms: float = 0.0
    d2h_ms: float = 0.0
    total_ms: float = 0.0
    package_ms: float = 0.0

    def to_dict(self) -> dict[str, float]:
        return {
            "h2d_ms": self.h2d_ms,
            "alloc_ms": self.alloc_ms,
            "kernel_ms": self.kernel_ms,
            "sync_ms": self.sync_ms,
            "d2h_ms": self.d2h_ms,
            "package_ms": self.package_ms,
            "total_ms": self.total_ms,
        }


class ResidentCudaVerifier:
    """
    Keep a CUDA context + device buffers alive across requests.

    Capacity is fixed at construction; inputs with larger F/E raise ValueError.
    """

    def __init__(self, *, max_fields: int = 1024, max_evidence: int = 4096) -> None:
        if not cuda_available():
            raise RuntimeError("ResidentCudaVerifier requires real CUDA")
        from numba import cuda  # type: ignore

        self._cuda = cuda
        self.max_fields = int(max_fields)
        self.max_evidence = int(max_evidence)
        # Force context
        cuda.select_device(0)
        ctx = cuda.current_context()
        _ = ctx.get_memory_info()

        self.d_dis = cuda.device_array(self.max_fields, dtype=np.int64)
        self.d_ocr = cuda.device_array(self.max_fields, dtype=np.float64)
        self.d_span = cuda.device_array(self.max_fields, dtype=np.uint8)
        self.d_anc = cuda.device_array(self.max_fields, dtype=np.uint8)
        self.d_plaus = cuda.device_array(self.max_fields, dtype=np.uint8)
        self.d_qmicro = cuda.device_array(self.max_fields, dtype=np.int64)
        self.d_qfp = cuda.device_array(self.max_fields, dtype=np.uint64)
        self.d_hits = cuda.device_array(self.max_fields, dtype=np.int32)
        self.d_fgates = cuda.device_array(self.max_fields, dtype=np.int8)
        self.d_emicro = cuda.device_array(self.max_evidence, dtype=np.int64)
        self.d_efp = cuda.device_array(self.max_evidence, dtype=np.uint64)
        self._evidence_loaded = False
        self._n_e = 0

        # Warm JIT once
        self._warmup()

    def _warmup(self) -> None:
        f, e = 1, 1
        self.d_dis[:f].copy_to_device(np.zeros(f, dtype=np.int64))
        self.d_ocr[:f].copy_to_device(np.array([0.99], dtype=np.float64))
        self.d_span[:f].copy_to_device(np.ones(f, dtype=np.uint8))
        self.d_anc[:f].copy_to_device(np.ones(f, dtype=np.uint8))
        self.d_plaus[:f].copy_to_device(np.ones(f, dtype=np.uint8))
        self.d_qmicro[:f].copy_to_device(np.array([1], dtype=np.int64))
        self.d_qfp[:f].copy_to_device(np.array([1], dtype=np.uint64))
        self.d_emicro[:e].copy_to_device(np.array([1], dtype=np.int64))
        self.d_efp[:e].copy_to_device(np.array([1], dtype=np.uint64))
        launch_gate_kernel(
            self.d_dis[:f],
            self.d_ocr[:f],
            self.d_span[:f],
            self.d_anc[:f],
            self.d_plaus[:f],
            self.d_emicro[:e],
            self.d_efp[:e],
            self.d_qmicro[:f],
            self.d_qfp[:f],
            self.d_hits[:f],
            self.d_fgates[:f],
            e,
            strict_anchors=False,
        )
        self._cuda.synchronize()

    def load_evidence(self, evidence_micro: np.ndarray, evidence_fp_prefix: np.ndarray) -> None:
        e = int(evidence_micro.shape[0])
        if e > self.max_evidence:
            raise ValueError(f"evidence {e} > max_evidence {self.max_evidence}")
        self.d_emicro[:e].copy_to_device(np.ascontiguousarray(evidence_micro))
        self.d_efp[:e].copy_to_device(np.ascontiguousarray(evidence_fp_prefix))
        self._n_e = e
        self._evidence_loaded = True

    def verify(
        self,
        inp: GateVerifyInput,
        *,
        profile: bool = False,
        reload_evidence: bool = False,
    ) -> tuple[GateVerifyOutput, StageTimesMs | None]:
        import time

        f = int(inp.disagreement_micro.shape[0])
        e = int(inp.evidence_micro.shape[0])
        if f > self.max_fields:
            raise ValueError(f"fields {f} > max_fields {self.max_fields}")
        if e > self.max_evidence:
            raise ValueError(f"evidence {e} > max_evidence {self.max_evidence}")

        stages = StageTimesMs() if profile else None
        t_total0 = time.perf_counter()

        if reload_evidence or not self._evidence_loaded or e != self._n_e:
            t0 = time.perf_counter()
            self.load_evidence(inp.evidence_micro, inp.evidence_fp_prefix)
            if stages is not None:
                stages.h2d_ms += (time.perf_counter() - t0) * 1000.0

        t0 = time.perf_counter()
        self.d_dis[:f].copy_to_device(np.ascontiguousarray(inp.disagreement_micro))
        self.d_ocr[:f].copy_to_device(np.ascontiguousarray(inp.ocr_confidence))
        self.d_span[:f].copy_to_device(np.ascontiguousarray(inp.span_grounded))
        self.d_anc[:f].copy_to_device(np.ascontiguousarray(inp.anchors_verified))
        self.d_plaus[:f].copy_to_device(np.ascontiguousarray(inp.plausibility_ok))
        self.d_qmicro[:f].copy_to_device(np.ascontiguousarray(inp.query_micro))
        self.d_qfp[:f].copy_to_device(np.ascontiguousarray(inp.query_fp_prefix))
        if stages is not None:
            stages.h2d_ms += (time.perf_counter() - t0) * 1000.0

        # Use CUDA events for kernel+sync when profiling
        if stages is not None:
            start = self._cuda.event(timing=True)
            end = self._cuda.event(timing=True)
            start.record()
            launch_gate_kernel(
                self.d_dis[:f],
                self.d_ocr[:f],
                self.d_span[:f],
                self.d_anc[:f],
                self.d_plaus[:f],
                self.d_emicro[:e],
                self.d_efp[:e],
                self.d_qmicro[:f],
                self.d_qfp[:f],
                self.d_hits[:f],
                self.d_fgates[:f],
                e,
                strict_anchors=inp.strict_anchors,
            )
            end.record()
            end.synchronize()
            stages.kernel_ms = float(self._cuda.event_elapsed_time(start, end))
            stages.sync_ms = 0.0  # included in event elapsed
        else:
            launch_gate_kernel(
                self.d_dis[:f],
                self.d_ocr[:f],
                self.d_span[:f],
                self.d_anc[:f],
                self.d_plaus[:f],
                self.d_emicro[:e],
                self.d_efp[:e],
                self.d_qmicro[:f],
                self.d_qfp[:f],
                self.d_hits[:f],
                self.d_fgates[:f],
                e,
                strict_anchors=inp.strict_anchors,
            )
            self._cuda.synchronize()

        t0 = time.perf_counter()
        field_gates = self.d_fgates[:f].copy_to_host()
        hits = self.d_hits[:f].copy_to_host()
        if stages is not None:
            stages.d2h_ms = (time.perf_counter() - t0) * 1000.0

        t0 = time.perf_counter()
        if np.any(field_gates == 0):
            package = GateCode.REFUSE
        elif np.any(field_gates == 1):
            package = GateCode.PASS_WITH_HUMAN
        else:
            package = GateCode.PASS
        out = GateVerifyOutput(gate=package, fingerprint_hits=hits, field_gates=field_gates)
        if stages is not None:
            stages.package_ms = (time.perf_counter() - t0) * 1000.0
            stages.total_ms = (time.perf_counter() - t_total0) * 1000.0
        return out, stages

    def info(self) -> dict[str, Any]:
        free, total = self._cuda.current_context().get_memory_info()
        return {
            "max_fields": self.max_fields,
            "max_evidence": self.max_evidence,
            "evidence_loaded": self._evidence_loaded,
            "n_evidence": self._n_e,
            "gpu_mem_free": int(free),
            "gpu_mem_total": int(total),
        }
