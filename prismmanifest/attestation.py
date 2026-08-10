"""Ed25519 attestation for Parameter Manifests (Group 4d)."""

from __future__ import annotations

import base64
import hashlib
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from prismmanifest.schema import Attestation, ParameterManifest


class AttestationError(Exception):
    """Raised when signing or verification fails."""


def canonical_signing_bytes(manifest: ParameterManifest) -> bytes:
    """
    Deterministic UTF-8 JSON bytes over the signing payload.

    Keys are sorted; separators are compact. Attestation signature is excluded.
    """
    payload = manifest.signing_payload()
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def canonical_bytes_sha256(manifest: ParameterManifest) -> str:
    return hashlib.sha256(canonical_signing_bytes(manifest)).hexdigest()


@dataclass(slots=True)
class KeyRing:
    """Local Ed25519 keyring (Phase 0). Production uses HSM/KMS via key_id."""

    key_id: str
    private_key: Ed25519PrivateKey
    public_key: Ed25519PublicKey

    @classmethod
    def generate(cls, key_id: str = "local-dev-ed25519") -> KeyRing:
        private_key = Ed25519PrivateKey.generate()
        return cls(key_id=key_id, private_key=private_key, public_key=private_key.public_key())

    def export_private_pem(self) -> bytes:
        return self.private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )

    def export_public_pem(self) -> bytes:
        return self.public_key.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )

    def save(self, directory: str | Path) -> None:
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / f"{self.key_id}.private.pem").write_bytes(self.export_private_pem())
        (directory / f"{self.key_id}.public.pem").write_bytes(self.export_public_pem())
        (directory / "active_key_id.txt").write_text(self.key_id, encoding="utf-8")

    @classmethod
    def load(cls, directory: str | Path, key_id: str | None = None) -> KeyRing:
        directory = Path(directory)
        if key_id is None:
            key_id = (directory / "active_key_id.txt").read_text(encoding="utf-8").strip()
        private_pem = (directory / f"{key_id}.private.pem").read_bytes()
        private_key = serialization.load_pem_private_key(private_pem, password=None)
        if not isinstance(private_key, Ed25519PrivateKey):
            raise AttestationError(f"key {key_id} is not Ed25519")
        return cls(key_id=key_id, private_key=private_key, public_key=private_key.public_key())

    @classmethod
    def load_public(cls, public_pem: bytes, key_id: str) -> KeyRing:
        public_key = serialization.load_pem_public_key(public_pem)
        if not isinstance(public_key, Ed25519PublicKey):
            raise AttestationError(f"key {key_id} is not Ed25519 public key")
        # Placeholder private key unused for verify-only rings.
        return cls(key_id=key_id, private_key=Ed25519PrivateKey.generate(), public_key=public_key)


def _as_signer(keyring: KeyRing | Any) -> Any:
    """Accept KeyRing or SigningBackend."""
    if isinstance(keyring, KeyRing):
        return keyring
    if hasattr(keyring, "sign") and hasattr(keyring, "key_id"):
        return keyring
    raise AttestationError("signer must be KeyRing or SigningBackend")


def sign_manifest(
    manifest: ParameterManifest,
    keyring: KeyRing | Any,
    *,
    signed_at: int | None = None,
) -> ParameterManifest:
    """Attach Ed25519 attestation (KeyRing or pluggable SigningBackend)."""
    signer = _as_signer(keyring)
    ts = int(time.time() if signed_at is None else signed_at)
    key_id = signer.key_id
    # Clear any prior signature before hashing.
    manifest.attestation = Attestation(
        algorithm="Ed25519",
        key_id=key_id,
        signature_base64="",
        signed_at_unix=ts,
    )
    digest = canonical_signing_bytes(manifest)
    if isinstance(signer, KeyRing):
        if signer.private_key is None:
            raise AttestationError("keyring has no private key")
        signature = signer.private_key.sign(digest)
    else:
        signature = signer.sign(digest)
    manifest.attestation.signature_base64 = base64.b64encode(signature).decode("ascii")
    return manifest


def verify_manifest(
    manifest: ParameterManifest,
    public_keys: dict[str, Ed25519PublicKey] | KeyRing | Any,
) -> bool:
    """
    Verify Ed25519 signature over canonical signing bytes.

    `public_keys` may be a KeyRing, SigningBackend, or key_id -> public key map.
    """
    att = manifest.attestation
    if att.algorithm != "Ed25519":
        raise AttestationError(f"unsupported attestation algorithm: {att.algorithm}")
    if not att.signature_base64:
        raise AttestationError("missing attestation signature")
    if not att.key_id:
        raise AttestationError("missing attestation key_id")

    if isinstance(public_keys, KeyRing):
        key_map = {public_keys.key_id: public_keys.public_key}
    elif hasattr(public_keys, "public_key") and hasattr(public_keys, "key_id"):
        key_map = {public_keys.key_id: public_keys.public_key}
    else:
        key_map = public_keys

    try:
        public_key = key_map[att.key_id]
    except KeyError as exc:
        raise AttestationError(f"unknown key_id: {att.key_id}") from exc

    try:
        signature = base64.b64decode(att.signature_base64, validate=True)
    except Exception as exc:  # noqa: BLE001
        raise AttestationError("invalid signature_base64") from exc

    digest = canonical_signing_bytes(manifest)
    try:
        public_key.verify(signature, digest)
    except InvalidSignature as exc:
        raise AttestationError("Ed25519 signature verification failed") from exc
    return True
