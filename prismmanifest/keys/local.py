"""Local PEM Ed25519 backend (dev / Phase 0)."""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from prismmanifest.attestation import AttestationError, KeyRing


@dataclass(slots=True)
class LocalPemBackend:
    """Wraps KeyRing so production code can depend on SigningBackend only."""

    keyring: KeyRing

    @property
    def key_id(self) -> str:
        return self.keyring.key_id

    @property
    def public_key(self) -> Ed25519PublicKey:
        return self.keyring.public_key

    @property
    def backend_kind(self) -> str:
        return "local_pem"

    def sign(self, message: bytes) -> bytes:
        return self.keyring.private_key.sign(message)

    def approval_mac(self, material: bytes) -> bytes:
        key = self.keyring.private_key.private_bytes_raw()
        return hmac.new(key, material, hashlib.sha256).digest()

    @classmethod
    def generate(cls, key_id: str = "local-dev-ed25519") -> LocalPemBackend:
        return cls(KeyRing.generate(key_id=key_id))

    @classmethod
    def load(cls, directory: str | Path, key_id: str | None = None) -> LocalPemBackend:
        return cls(KeyRing.load(directory, key_id=key_id))

    def save(self, directory: str | Path) -> None:
        self.keyring.save(directory)

    def as_keyring(self) -> KeyRing:
        return self.keyring

    @classmethod
    def from_private_key(cls, key_id: str, private_key: Ed25519PrivateKey) -> LocalPemBackend:
        if not isinstance(private_key, Ed25519PrivateKey):
            raise AttestationError("expected Ed25519PrivateKey")
        return cls(KeyRing(key_id=key_id, private_key=private_key, public_key=private_key.public_key()))
