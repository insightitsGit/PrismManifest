"""CUDA host↔device parity proof (real GPU only — never inflate with cuda_sim)."""

from __future__ import annotations

from typing import Any

import numpy as np

from prismmanifest.cuda.device import cuda_available, parity_ok, resolve_device_backend, verify_gate_device
from prismmanifest.cuda.verify_core import GateVerifyInput, micro_fingerprint_prefix, verify_gate_host


def _sample_inputs() -> list[tuple[str, GateVerifyInput]]:
    micros = np.array([450000_000000, 470000_000000, 45000_000000], dtype=np.int64)
    fps = np.array([micro_fingerprint_prefix(int(m)) for m in micros], dtype=np.uint64)
    cases: list[tuple[str, GateVerifyInput]] = [
        (
            "pass",
            GateVerifyInput(
                disagreement_micro=np.array([0], dtype=np.int64),
                ocr_confidence=np.array([0.99], dtype=np.float64),
                span_grounded=np.array([1], dtype=np.uint8),
                anchors_verified=np.array([1], dtype=np.uint8),
                plausibility_ok=np.array([1], dtype=np.uint8),
                evidence_micro=micros,
                evidence_fp_prefix=fps,
                query_micro=np.array([450000_000000], dtype=np.int64),
                query_fp_prefix=np.array(
                    [micro_fingerprint_prefix(450000_000000)], dtype=np.uint64
                ),
            ),
        ),
        (
            "pwh",
            GateVerifyInput(
                disagreement_micro=np.array([500_000000], dtype=np.int64),
                ocr_confidence=np.array([0.99], dtype=np.float64),
                span_grounded=np.array([1], dtype=np.uint8),
                anchors_verified=np.array([1], dtype=np.uint8),
                plausibility_ok=np.array([1], dtype=np.uint8),
                evidence_micro=micros,
                evidence_fp_prefix=fps,
                query_micro=np.array([450000_000000], dtype=np.int64),
                query_fp_prefix=np.array(
                    [micro_fingerprint_prefix(450000_000000)], dtype=np.uint64
                ),
            ),
        ),
        (
            "refuse",
            GateVerifyInput(
                disagreement_micro=np.array([0], dtype=np.int64),
                ocr_confidence=np.array([0.99], dtype=np.float64),
                span_grounded=np.array([0], dtype=np.uint8),
                anchors_verified=np.array([1], dtype=np.uint8),
                plausibility_ok=np.array([1], dtype=np.uint8),
                evidence_micro=micros,
                evidence_fp_prefix=fps,
                query_micro=np.array([450000_000000], dtype=np.int64),
                query_fp_prefix=np.array(
                    [micro_fingerprint_prefix(450000_000000)], dtype=np.uint64
                ),
            ),
        ),
    ]
    return cases


def run_parity_proof(*, require_cuda: bool = False) -> dict[str, Any]:
    """
    Run host vs real CUDA parity proof.

    Returns dict with keys:
      cuda_available, backend, checked, mismatches, status: PASS|SKIP|FAIL
      and optional details / message.

    SKIP means real CUDA is not available — never treated as PASS/parity success.
    """
    available = bool(cuda_available())
    backend = resolve_device_backend(prefer_cuda=True)
    result: dict[str, Any] = {
        "cuda_available": available,
        "backend": backend,
        "checked": 0,
        "mismatches": 0,
        "status": "SKIP",
        "cases": [],
        "message": "",
    }

    if not available or backend != "cuda":
        result["status"] = "SKIP"
        result["backend"] = "cuda_sim" if not available else backend
        result["message"] = (
            "SKIP: real CUDA not available — cuda_sim is predicate self-check only, "
            "not host↔GPU parity proof"
        )
        if require_cuda:
            result["message"] += " (--require-cuda set; treat as proof failure)"
        return result

    mismatches = 0
    checked = 0
    case_rows: list[dict[str, Any]] = []
    for name, inp in _sample_inputs():
        host = verify_gate_host(inp)
        device = verify_gate_device(inp, backend="cuda")
        ok = bool(parity_ok(host, device))
        checked += 1
        if not ok:
            mismatches += 1
        case_rows.append(
            {
                "case": name,
                "host_gate": int(host.gate),
                "device_gate": int(device.gate),
                "parity_ok": ok,
            }
        )

    result["checked"] = checked
    result["mismatches"] = mismatches
    result["cases"] = case_rows
    if mismatches == 0:
        result["status"] = "PASS"
        result["message"] = f"PASS: host↔cuda parity on {checked} cases"
    else:
        result["status"] = "FAIL"
        result["message"] = f"FAIL: {mismatches}/{checked} host↔cuda parity mismatches"
    return result
