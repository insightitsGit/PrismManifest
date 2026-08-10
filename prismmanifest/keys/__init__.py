"""Pluggable attestation key backends (local PEM, software HSM, KMS envelope)."""

from prismmanifest.keys.protocol import SigningBackend, VerifierBackend
from prismmanifest.keys.local import LocalPemBackend
from prismmanifest.keys.software_hsm import SoftwareHsmBackend
from prismmanifest.keys.kms_envelope import KmsEnvelopeBackend
from prismmanifest.keys.registry import KeyRegistry, resolve_signing_backend

__all__ = [
    "KeyRegistry",
    "KmsEnvelopeBackend",
    "LocalPemBackend",
    "SigningBackend",
    "SoftwareHsmBackend",
    "VerifierBackend",
    "resolve_signing_backend",
]
