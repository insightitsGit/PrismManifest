"""ParamGate: zero-trust tool-argument gate for deterministic AI tool execution."""

from paramgate.attestation import AttestationError, KeyRing, sign_manifest, verify_manifest
from paramgate.canonicalize import (
    MICRO_UNITS,
    blake3_digit_fingerprint,
    canonicalize_number,
    to_micro_units,
)
from paramgate.gate import GateDecision, GateError, enforce_group3_boundary
from paramgate.integrations import parameter_gated
from paramgate.schema import (
    Attestation,
    FieldClaim,
    GateStatus,
    ParameterManifest,
    ProvenanceSpan,
    QuorumProof,
    VerifyFlags,
)
from paramgate.verification.pipeline import ParamGatePipeline

__version__ = "0.2.2"

__all__ = [
    "Attestation",
    "AttestationError",
    "FieldClaim",
    "GateDecision",
    "GateError",
    "GateStatus",
    "KeyRing",
    "MICRO_UNITS",
    "ParamGatePipeline",
    "ParameterManifest",
    "ProvenanceSpan",
    "QuorumProof",
    "VerifyFlags",
    "blake3_digit_fingerprint",
    "canonicalize_number",
    "enforce_group3_boundary",
    "parameter_gated",
    "sign_manifest",
    "to_micro_units",
    "verify_manifest",
]
