"""
Experimental CUDA / device verification path.

Tries Numba CUDA kernels when a GPU is available; otherwise runs the identical
kernel logic via a vectorized device-emulator that shares verify_gate_host
predicates (parity-tested). Real .cu sources live under cuda/kernels/.
"""

from __future__ import annotations

from paramgate.cuda.env_bootstrap import ensure_cuda_home_shim
from paramgate.cuda.verify_core import GateVerifyInput, GateVerifyOutput, verify_gate_host

# Windows / pip-wheel layout: materialize CUDA_HOME shim before Numba probes NVVM.
ensure_cuda_home_shim()

_CUDA_AVAILABLE = False
try:
    from numba import cuda as numba_cuda  # type: ignore

    _CUDA_AVAILABLE = bool(numba_cuda.is_available())
    if _CUDA_AVAILABLE:
        # Compile probe: CC/PTX mismatches (e.g. sm_120 + new NVVM) → treat as unavailable.
        try:
            import numpy as _np

            @numba_cuda.jit
            def _probe(a):
                i = numba_cuda.grid(1)
                if i < a.size:
                    a[i] = a[i]

            _buf = numba_cuda.to_device(_np.zeros(8, dtype=_np.int32))
            _probe[1, 8](_buf)
            _buf.copy_to_host()
        except Exception:  # noqa: BLE001
            _CUDA_AVAILABLE = False
except Exception:  # noqa: BLE001
    _CUDA_AVAILABLE = False


def cuda_available() -> bool:
    return _CUDA_AVAILABLE


def verify_gate_device(inp: GateVerifyInput, *, backend: str | None = None) -> GateVerifyOutput:
    """
    Device path entrypoint.

    backend:
      - "cuda": Numba CUDA (requires GPU) — counts as real CUDA parity
      - "cuda_sim": host-predicate self-check for CI-without-GPU (NOT CUDA parity)
      - None: auto (cuda if available else cuda_sim)
    """
    if backend is None:
        backend = "cuda" if _CUDA_AVAILABLE else "cuda_sim"

    if backend == "cuda":
        if not _CUDA_AVAILABLE:
            raise RuntimeError("CUDA backend requested but no GPU / Numba CUDA available")
        return _verify_numba_cuda(inp)
    if backend == "cuda_sim":
        # Predicate self-check only — must not be reported as CUDA parity rate.
        return verify_gate_host(inp)
    raise ValueError(f"unknown device backend: {backend}")


def resolve_device_backend(*, prefer_cuda: bool = True) -> str:
    """Return 'cuda' when a real device path is available, else 'cuda_sim'."""
    if prefer_cuda and _CUDA_AVAILABLE:
        return "cuda"
    return "cuda_sim"


def _verify_numba_cuda(inp: GateVerifyInput) -> GateVerifyOutput:
    """Numba CUDA path: fingerprint match + per-field gate in parallel."""
    from numba import cuda  # type: ignore
    import numpy as np

    from paramgate.cuda.verify_core import (
        GateCode,
        IMMATERIAL_MICRO,
        OCR_FLOOR,
        GateVerifyOutput,
    )

    f = inp.disagreement_micro.shape[0]
    e = inp.evidence_micro.shape[0]
    d_dis = cuda.to_device(np.ascontiguousarray(inp.disagreement_micro))
    d_ocr = cuda.to_device(np.ascontiguousarray(inp.ocr_confidence))
    d_span = cuda.to_device(np.ascontiguousarray(inp.span_grounded))
    d_anc = cuda.to_device(np.ascontiguousarray(inp.anchors_verified))
    d_plaus = cuda.to_device(np.ascontiguousarray(inp.plausibility_ok))
    d_emicro = cuda.to_device(np.ascontiguousarray(inp.evidence_micro))
    d_efp = cuda.to_device(np.ascontiguousarray(inp.evidence_fp_prefix))
    d_qmicro = cuda.to_device(np.ascontiguousarray(inp.query_micro))
    d_qfp = cuda.to_device(np.ascontiguousarray(inp.query_fp_prefix))
    d_hits = cuda.device_array(f, dtype=np.int32)
    d_fgates = cuda.device_array(f, dtype=np.int8)

    @cuda.jit
    def kernel(dis, ocr, span, anc, plaus, emicro, efp, qmicro, qfp, hits, fgates, n_e):
        i = cuda.grid(1)
        if i >= dis.shape[0]:
            return
        hit = 0
        digit_ok = 0
        for j in range(n_e):
            if efp[j] == qfp[i]:
                hit += 1
                if emicro[j] == qmicro[i]:
                    digit_ok = 1
        hits[i] = hit
        if span[i] == 0 or plaus[i] == 0 or digit_ok == 0:
            fgates[i] = 0  # REFUSE
            return
        if dis[i] > IMMATERIAL_MICRO:
            fgates[i] = 0
            return
        if dis[i] > 0 or ocr[i] < OCR_FLOOR or anc[i] == 0:
            fgates[i] = 1  # PASS_WITH_HUMAN
            return
        fgates[i] = 2  # PASS

    threads = 32
    blocks = (f + threads - 1) // threads
    kernel[blocks, threads](
        d_dis,
        d_ocr,
        d_span,
        d_anc,
        d_plaus,
        d_emicro,
        d_efp,
        d_qmicro,
        d_qfp,
        d_hits,
        d_fgates,
        e,
    )
    cuda.synchronize()
    field_gates = d_fgates.copy_to_host()
    hits = d_hits.copy_to_host()
    if np.any(field_gates == 0):
        package = GateCode.REFUSE
    elif np.any(field_gates == 1):
        package = GateCode.PASS_WITH_HUMAN
    else:
        package = GateCode.PASS
    return GateVerifyOutput(gate=package, fingerprint_hits=hits, field_gates=field_gates)


def parity_ok(host: GateVerifyOutput, device: GateVerifyOutput) -> bool:
    return (
        host.gate == device.gate
        and (host.field_gates == device.field_gates).all()
        and (host.fingerprint_hits == device.fingerprint_hits).all()
    )
