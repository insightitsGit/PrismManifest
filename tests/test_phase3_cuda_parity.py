import numpy as np
import pytest

from prismmanifest.cuda.device import cuda_available, parity_ok, verify_gate_device
from prismmanifest.cuda.parity_report import run_parity_proof
from prismmanifest.cuda.verify_core import (
    GateCode,
    GateVerifyInput,
    micro_fingerprint_prefix,
    verify_gate_host,
)


def _sample_input(gate_case: str) -> GateVerifyInput:
    micros = np.array([450000_000000, 470000_000000, 45000_000000], dtype=np.int64)
    fps = np.array([micro_fingerprint_prefix(int(m)) for m in micros], dtype=np.uint64)
    if gate_case == "pass":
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
    if gate_case == "pwh":
        return GateVerifyInput(
            disagreement_micro=np.array([500_000000], dtype=np.int64),
            ocr_confidence=np.array([0.99], dtype=np.float64),
            span_grounded=np.array([1], dtype=np.uint8),
            anchors_verified=np.array([1], dtype=np.uint8),
            plausibility_ok=np.array([1], dtype=np.uint8),
            evidence_micro=micros,
            evidence_fp_prefix=fps,
            query_micro=np.array([450000_000000], dtype=np.int64),
            query_fp_prefix=np.array([micro_fingerprint_prefix(450000_000000)], dtype=np.uint64),
        )
    return GateVerifyInput(
        disagreement_micro=np.array([0], dtype=np.int64),
        ocr_confidence=np.array([0.99], dtype=np.float64),
        span_grounded=np.array([0], dtype=np.uint8),
        anchors_verified=np.array([1], dtype=np.uint8),
        plausibility_ok=np.array([1], dtype=np.uint8),
        evidence_micro=micros,
        evidence_fp_prefix=fps,
        query_micro=np.array([450000_000000], dtype=np.int64),
        query_fp_prefix=np.array([micro_fingerprint_prefix(450000_000000)], dtype=np.uint64),
    )


def test_host_gate_cases():
    assert verify_gate_host(_sample_input("pass")).gate == GateCode.PASS
    assert verify_gate_host(_sample_input("pwh")).gate == GateCode.PASS_WITH_HUMAN
    assert verify_gate_host(_sample_input("refuse")).gate == GateCode.REFUSE


def test_cuda_sim_parity():
    for case in ("pass", "pwh", "refuse"):
        inp = _sample_input(case)
        host = verify_gate_host(inp)
        device = verify_gate_device(inp, backend="cuda_sim")
        assert parity_ok(host, device)


def test_cuda_real_parity_or_explicit_skip():
    """
    Real GPU parity proof: assert host↔backend=cuda when CUDA is available.
    Otherwise pytest.skip — never a silent pass pretending parity.
    """
    if not cuda_available():
        proof = run_parity_proof()
        assert proof["status"] == "SKIP"
        assert proof["cuda_available"] is False
        pytest.skip("real CUDA not available (NOT a pass pretending parity)")

    for case in ("pass", "pwh", "refuse"):
        inp = _sample_input(case)
        host = verify_gate_host(inp)
        device = verify_gate_device(inp, backend="cuda")
        assert parity_ok(host, device), f"host↔cuda mismatch on case={case}"

    proof = run_parity_proof()
    assert proof["cuda_available"] is True
    assert proof["backend"] == "cuda"
    assert proof["checked"] >= 3
    assert proof["mismatches"] == 0
    assert proof["status"] == "PASS"
