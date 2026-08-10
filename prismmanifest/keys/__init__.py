"""Pluggable attestation key backends (local PEM, software HSM, KMS envelope)."""

from prismmanifest.keys.protocol import SigningBackend, VerifierBackend
from prismmanifest.keys.local import LocalPemBackend
from prismmanifest.keys.software_hsm import SoftwareHsmBackend
from prismmanifest.keys.kms_envelope import KmsEnvelopeBackend
from prismmanifest.keys.registry import KeyRegistry, resolve_signing_backend
from prismmanifest.keys.rotation import (
    PublicKeyCache,
    RotationPolicy,
    RotationResult,
    get_public_key_cache,
    rotate_kms_signing_key,
)

__all__ = [
    "KeyRegistry",
    "KmsEnvelopeBackend",
    "LocalPemBackend",
    "PublicKeyCache",
    "RotationPolicy",
    "RotationResult",
    "SigningBackend",
    "SoftwareHsmBackend",
    "VerifierBackend",
    "get_public_key_cache",
    "resolve_signing_backend",
    "rotate_kms_signing_key",
]
