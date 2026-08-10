"""Signing / verification backend contracts (FEAT-5)."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


@runtime_checkable
class VerifierBackend(Protocol):
    @property
    def key_id(self) -> str: ...

    @property
    def public_key(self) -> Ed25519PublicKey: ...


@runtime_checkable
class SigningBackend(VerifierBackend, Protocol):
    """
    Production signer: private key material never needs to leave the backend.

    Local PEM, software-HSM, and KMS-envelope backends all satisfy this.
    """

    def sign(self, message: bytes) -> bytes: ...

    def approval_mac(self, material: bytes) -> bytes:
        """HMAC-SHA256 over material using backend-held secret (human clearance)."""
        ...

    @property
    def backend_kind(self) -> str: ...
