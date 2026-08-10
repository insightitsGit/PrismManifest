"""PrismManifest: zero-trust tool-argument gate for deterministic AI tool execution."""

from prismmanifest.attestation import AttestationError, KeyRing, sign_manifest, verify_manifest
from prismmanifest.canonicalize import (
    MICRO_UNITS,
    blake3_digit_fingerprint,
    canonicalize_number,
    to_micro_units,
)
from prismmanifest.gate import GateDecision, GateError, enforce_group3_boundary
from prismmanifest.integrations import parameter_gated
from prismmanifest.schema import (
    Attestation,
    DocumentVersionTree,
    FieldClaim,
    GateStatus,
    ParameterManifest,
    ProvenanceSpan,
    QuorumProof,
    VerifyFlags,
)
from prismmanifest.verification.pipeline import PrismManifestPipeline

__version__ = "0.3.4"

__all__ = [
    "Attestation",
    "AttestationError",
    "DocumentVersionTree",
    "FieldClaim",
    "GateDecision",
    "GateError",
    "GateStatus",
    "KeyRing",
    "MICRO_UNITS",
    "PrismManifestPipeline",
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
