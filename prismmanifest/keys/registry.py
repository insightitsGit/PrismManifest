"""Resolve signing backends by key_id / URI (FEAT-5)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from prismmanifest.attestation import AttestationError, KeyRing
from prismmanifest.keys.kms_envelope import KmsEnvelopeBackend
from prismmanifest.keys.local import LocalPemBackend
from prismmanifest.keys.protocol import SigningBackend
from prismmanifest.keys.software_hsm import SoftwareHsmBackend


@dataclass
class KeyRegistry:
    """Map key_id → SigningBackend; supports rotation via multiple active ids."""

    backends: dict[str, SigningBackend] = field(default_factory=dict)
    active_key_id: str | None = None

    def register(self, backend: SigningBackend, *, make_active: bool = False) -> None:
        self.backends[backend.key_id] = backend
        if make_active or self.active_key_id is None:
            self.active_key_id = backend.key_id

    def get(self, key_id: str | None = None) -> SigningBackend:
        kid = key_id or self.active_key_id
        if kid is None:
            raise AttestationError("no active signing backend")
        try:
            return self.backends[kid]
        except KeyError as exc:
            raise AttestationError(f"unknown key_id: {kid}") from exc

    def public_keys(self) -> dict[str, Ed25519PublicKey]:
        return {kid: b.public_key for kid, b in self.backends.items()}

    def rotate(self, new_backend: SigningBackend) -> None:
        self.register(new_backend, make_active=True)


def resolve_signing_backend(
    spec: str | Path | KeyRing | SigningBackend,
    *,
    key_id: str | None = None,
) -> SigningBackend:
    """
    Resolve a backend from:
      - SigningBackend / KeyRing instance
      - path to local PEM directory
      - URI: local://path | hsm://path | kms://path
    """
    if isinstance(spec, KeyRing):
        return LocalPemBackend(spec)
    if isinstance(spec, (LocalPemBackend, SoftwareHsmBackend, KmsEnvelopeBackend)):
        return spec
    # Protocol duck-typing
    if hasattr(spec, "sign") and hasattr(spec, "key_id") and hasattr(spec, "public_key"):
        return spec  # type: ignore[return-value]

    text = str(spec)
    if text.startswith("hsm://"):
        return SoftwareHsmBackend.load(text[len("hsm://") :], key_id=key_id)
    if text.startswith("kms://"):
        return KmsEnvelopeBackend.load(text[len("kms://") :], key_id=key_id)
    if text.startswith("local://"):
        return LocalPemBackend.load(text[len("local://") :], key_id=key_id)
    path = Path(text)
    if (path / f"{(key_id or (path / 'active_key_id.txt').read_text(encoding='utf-8').strip())}.hsm.json").exists():
        return SoftwareHsmBackend.load(path, key_id=key_id)
    if any(path.glob("*.kms.json")):
        return KmsEnvelopeBackend.load(path, key_id=key_id)
    return LocalPemBackend.load(path, key_id=key_id)
