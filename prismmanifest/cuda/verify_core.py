"""
Shared verification predicates for host C++/Python and CUDA paths.

CUDA Parity Invariant: device backend must return identical GateVerifyOutput.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum

import blake3
import numpy as np

from prismmanifest.schema import GateStatus


class GateCode(IntEnum):
    REFUSE = 0
    PASS_WITH_HUMAN = 1
    PASS = 2

    def to_status(self) -> GateStatus:
        return {
            GateCode.REFUSE: GateStatus.REFUSE,
            GateCode.PASS_WITH_HUMAN: GateStatus.PASS_WITH_HUMAN,
            GateCode.PASS: GateStatus.PASS,
        }[self]


IMMATERIAL_MICRO = 1_000 * 1_000_000
OCR_FLOOR = 0.98


@dataclass(slots=True)
class GateVerifyInput:
    """SoA batch for up to N candidate field checks (typically 1 package)."""

    disagreement_micro: np.ndarray  # int64 [F]
    ocr_confidence: np.ndarray  # float64 [F]
    span_grounded: np.ndarray  # uint8 [F]
    anchors_verified: np.ndarray  # uint8 [F]
    plausibility_ok: np.ndarray  # uint8 [F]
    # Evidence table for fingerprint search
    evidence_micro: np.ndarray  # int64 [E]
    evidence_fp_prefix: np.ndarray  # uint64 [E] — first 8 bytes of blake3 as int
    query_micro: np.ndarray  # int64 [F]
    query_fp_prefix: np.ndarray  # uint64 [F]
    # When True, anchors_verified=0 → REFUSE (enterprise hard mode).
    strict_anchors: bool = False


@dataclass(slots=True)
class GateVerifyOutput:
    gate: GateCode
    fingerprint_hits: np.ndarray  # int32 [F] count of evidence matches
    field_gates: np.ndarray  # int8 [F]

    def to_gate_status(self) -> GateStatus:
        return self.gate.to_status()


def fp_prefix64(fingerprint_hex: str) -> int:
    raw = bytes.fromhex(fingerprint_hex[:16])
    return int.from_bytes(raw, "little", signed=False)


def micro_fingerprint_prefix(micro: int) -> int:
    digest = blake3.blake3(str(micro).encode("ascii")).digest()
    return int.from_bytes(digest[:8], "little", signed=False)


def verify_gate_host(inp: GateVerifyInput) -> GateVerifyOutput:
    """Authoritative host-side parallel predicate evaluation (NumPy)."""
    f = int(inp.disagreement_micro.shape[0])
    field_gates = np.zeros(f, dtype=np.int8)
    hits = np.zeros(f, dtype=np.int32)

    for i in range(f):
        # Fingerprint search across evidence
        hits[i] = int(np.sum(inp.evidence_fp_prefix == inp.query_fp_prefix[i]))
        # Also require micro equality among hits
        micro_hits = int(
            np.sum(
                (inp.evidence_fp_prefix == inp.query_fp_prefix[i])
                & (inp.evidence_micro == inp.query_micro[i])
            )
        )
        digit_ok = micro_hits > 0

        if not inp.span_grounded[i] or not inp.plausibility_ok[i] or not digit_ok:
            field_gates[i] = GateCode.REFUSE
            continue
        if int(inp.disagreement_micro[i]) > IMMATERIAL_MICRO:
            field_gates[i] = GateCode.REFUSE
            continue
        if not inp.anchors_verified[i] and inp.strict_anchors:
            field_gates[i] = GateCode.REFUSE
            continue
        if (
            int(inp.disagreement_micro[i]) > 0
            or float(inp.ocr_confidence[i]) < OCR_FLOOR
            or not inp.anchors_verified[i]
        ):
            field_gates[i] = GateCode.PASS_WITH_HUMAN
            continue
        field_gates[i] = GateCode.PASS

    # Package gate = worst field
    if np.any(field_gates == GateCode.REFUSE):
        package = GateCode.REFUSE
    elif np.any(field_gates == GateCode.PASS_WITH_HUMAN):
        package = GateCode.PASS_WITH_HUMAN
    else:
        package = GateCode.PASS

    return GateVerifyOutput(gate=package, fingerprint_hits=hits, field_gates=field_gates)
