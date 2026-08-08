"""Pluggable attestation key backends (local PEM, software HSM, KMS envelope)."""

from paramgate.keys.protocol import SigningBackend, VerifierBackend
from paramgate.keys.local import LocalPemBackend
from paramgate.keys.software_hsm import SoftwareHsmBackend
from paramgate.keys.kms_envelope import KmsEnvelopeBackend
from paramgate.keys.registry import KeyRegistry, resolve_signing_backend

__all__ = [
    "KeyRegistry",
    "KmsEnvelopeBackend",
    "LocalPemBackend",
    "SigningBackend",
    "SoftwareHsmBackend",
    "VerifierBackend",
    "resolve_signing_backend",
]
