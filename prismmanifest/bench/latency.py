"""Host gate verification latency SLO harness (FEAT-7). Target p99 ≤ 15 ms."""

from __future__ import annotations

import statistics
import time
from dataclasses import dataclass

from prismmanifest.attestation import KeyRing, sign_manifest
from prismmanifest.binary_codec import encode_manifest
from prismmanifest.canonicalize import blake3_digit_fingerprint, format_fixed, to_micro_units
from prismmanifest.gate import enforce_group3_boundary
from prismmanifest.schema import (
    FieldClaim,
    GateStatus,
    ParameterManifest,
    ProvenanceSpan,
    QuorumProof,
    VerifyFlags,
)

# Production SLA from Implementation Plan
HOST_GATE_P99_SLO_MS = 15.0


@dataclass(slots=True)
class LatencyReport:
    samples_ms: list[float]
    iterations: int
    warmup: int
    p50_ms: float
    p99_ms: float
    mean_ms: float
    max_ms: float
    slo_ms: float = HOST_GATE_P99_SLO_MS

    @property
    def slo_pass(self) -> bool:
        return self.p99_ms <= self.slo_ms

    def to_dict(self) -> dict:
        return {
            "iterations": self.iterations,
            "warmup": self.warmup,
            "p50_ms": self.p50_ms,
            "p99_ms": self.p99_ms,
            "mean_ms": self.mean_ms,
            "max_ms": self.max_ms,
            "slo_ms": self.slo_ms,
            "slo_pass": self.slo_pass,
        }


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    k = (len(ordered) - 1) * (pct / 100.0)
    f = int(k)
    c = min(f + 1, len(ordered) - 1)
    if f == c:
        return ordered[f]
    return ordered[f] + (ordered[c] - ordered[f]) * (k - f)


def _sample_signed_manifest(keyring: KeyRing) -> tuple[ParameterManifest, bytes]:
    value = "450000.00"
    micro = to_micro_units(value)
    manifest = ParameterManifest(
        dag_id="capital_gains_v3",
        dag_compatibility_hash="a" * 64,
        fields=[
            FieldClaim(
                name="agi_usd",
                value_fixed=format_fixed(value),
                value_fixed_micro=micro,
                unit="USD",
                digit_fingerprint=blake3_digit_fingerprint(value),
                provenance=[
                    ProvenanceSpan(
                        doc_id="latency.pdf",
                        page=1,
                        form_anchor="Form 1040, Line 11",
                        tax_year=2024,
                        char_start=10,
                        char_end=20,
                        raw_text="450,000",
                        ocr_confidence=0.99,
                    )
                ],
                method_votes=["bench"],
                verify=VerifyFlags(
                    span_match=True,
                    anchor_match=True,
                    digit_match=True,
                    dual_ocr_consensus=True,
                    rule_ok=True,
                ),
            )
        ],
        quorum=QuorumProof(required_votes=1, obtained_votes=1),
        gate=GateStatus.PASS,
    )
    sign_manifest(manifest, keyring)
    return manifest, encode_manifest(manifest)


def measure_host_gate_latency(
    *,
    iterations: int = 500,
    warmup: int = 50,
    keyring: KeyRing | None = None,
    use_flatbuffer: bool = True,
    slo_ms: float = HOST_GATE_P99_SLO_MS,
) -> LatencyReport:
    """
    Time enforce_group3_boundary on a sealed FlatBuffer (or in-memory manifest).

    Measures the production host path: decode (optional) + Ed25519 verify + gate.
    """
    keyring = keyring or KeyRing.generate(key_id="latency-key")
    manifest, fb = _sample_signed_manifest(keyring)
    payload: ParameterManifest | bytes = fb if use_flatbuffer else manifest

    for _ in range(warmup):
        enforce_group3_boundary(payload, public_keys=keyring, max_skew_seconds=None)

    samples: list[float] = []
    for _ in range(iterations):
        # Re-sign each iter so freshness/replay don't dominate; disable skew for pure verify cost
        if use_flatbuffer:
            m, fb = _sample_signed_manifest(keyring)
            payload = fb
        else:
            sign_manifest(manifest, keyring)
            payload = manifest
        t0 = time.perf_counter_ns()
        enforce_group3_boundary(payload, public_keys=keyring, max_skew_seconds=None)
        t1 = time.perf_counter_ns()
        samples.append((t1 - t0) / 1_000_000.0)

    return LatencyReport(
        samples_ms=samples,
        iterations=iterations,
        warmup=warmup,
        p50_ms=_percentile(samples, 50),
        p99_ms=_percentile(samples, 99),
        mean_ms=statistics.fmean(samples) if samples else 0.0,
        max_ms=max(samples) if samples else 0.0,
        slo_ms=slo_ms,
    )
