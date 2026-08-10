"""Module-level Numba CUDA gate kernel (compiled once — not per request)."""

from __future__ import annotations

from prismmanifest.cuda.env_bootstrap import ensure_cuda_home_shim

ensure_cuda_home_shim()

from numba import cuda  # type: ignore

from prismmanifest.cuda.verify_core import IMMATERIAL_MICRO, OCR_FLOOR


@cuda.jit
def gate_verify_kernel(
    dis, ocr, span, anc, plaus, emicro, efp, qmicro, qfp, hits, fgates, n_e, strict_anchors
):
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
    if anc[i] == 0 and strict_anchors != 0:
        fgates[i] = 0  # REFUSE under enterprise strict anchors
        return
    if dis[i] > 0 or ocr[i] < OCR_FLOOR or anc[i] == 0:
        fgates[i] = 1  # PASS_WITH_HUMAN
        return
    fgates[i] = 2  # PASS


def launch_gate_kernel(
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
    n_e: int,
    stream=None,
    *,
    strict_anchors: bool = False,
) -> None:
    f = d_dis.shape[0]
    threads = 128 if f >= 128 else 32
    blocks = max(1, (f + threads - 1) // threads)
    launch = gate_verify_kernel[blocks, threads]
    if stream is not None:
        launch = gate_verify_kernel[blocks, threads, stream]
    launch(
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
        n_e,
        1 if strict_anchors else 0,
    )
