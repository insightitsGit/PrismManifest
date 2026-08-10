"""Warm resident CUDA path must match host predicates."""

from __future__ import annotations

import numpy as np
import pytest

from prismmanifest.cuda.device import cuda_available, parity_ok, verify_gate_device
from prismmanifest.cuda.verify_core import GateVerifyInput, micro_fingerprint_prefix, verify_gate_host


pytestmark = pytest.mark.skipif(not cuda_available(), reason="real CUDA not available")


def _inp() -> GateVerifyInput:
    micros = np.array([450000_000000, 470000_000000], dtype=np.int64)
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


def test_resident_matches_host_and_device():
    from prismmanifest.cuda.resident import ResidentCudaVerifier

    inp = _inp()
    host = verify_gate_host(inp)
    device = verify_gate_device(inp, backend="cuda")
    v = ResidentCudaVerifier(max_fields=16, max_evidence=64)
    warm, stages = v.verify(inp, profile=True)
    assert parity_ok(host, device)
    assert parity_ok(host, warm)
    assert stages is not None
    assert stages.total_ms > 0
