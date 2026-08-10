"""
Software HSM backend: Ed25519 keys encrypted at rest; sign-only API.

Simulates HSM/PKCS#11 constraints for production wiring without requiring
physical hardware. Private key bytes are decrypted ephemerally for each sign()
and never written back as plaintext PEM.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from dataclasses import dataclass
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from prismmanifest.attestation import AttestationError


def _derive_master(master: bytes) -> bytes:
    return hashlib.sha256(b"prismmanifest-software-hsm-v1|" + master).digest()


@dataclass(slots=True)
class SoftwareHsmBackend:
    key_id: str
    _store_dir: Path
    _master: bytes
    _public_key: Ed25519PublicKey

    @property
    def public_key(self) -> Ed25519PublicKey:
        return self._public_key

    @property
    def backend_kind(self) -> str:
        return "software_hsm"

    def sign(self, message: bytes) -> bytes:
        private = self._load_private()
        try:
            return private.sign(message)
        finally:
            del private

    def approval_mac(self, material: bytes) -> bytes:
        private = self._load_private()
        try:
            return hmac.new(private.private_bytes_raw(), material, hashlib.sha256).digest()
        finally:
            del private

    def _blob_path(self) -> Path:
        return self._store_dir / f"{self.key_id}.hsm.json"

    def _load_private(self) -> Ed25519PrivateKey:
        path = self._blob_path()
        if not path.exists():
            raise AttestationError(f"software HSM key missing: {self.key_id}")
        blob = json.loads(path.read_text(encoding="utf-8"))
        nonce = bytes.fromhex(blob["nonce"])
        ct = bytes.fromhex(blob["ciphertext"])
        aes = AESGCM(_derive_master(self._master))
        pem = aes.decrypt(nonce, ct, self.key_id.encode("utf-8"))
        key = serialization.load_pem_private_key(pem, password=None)
        if not isinstance(key, Ed25519PrivateKey):
            raise AttestationError(f"HSM key {self.key_id} is not Ed25519")
        return key

    @classmethod
    def generate(
        cls,
        store_dir: str | Path,
        key_id: str,
        *,
        master_key: bytes | None = None,
    ) -> SoftwareHsmBackend:
        store = Path(store_dir)
        store.mkdir(parents=True, exist_ok=True)
        if master_key is not None:
            master = master_key
        else:
            env = os.environ.get("PRISMMANIFEST_HSM_MASTER_KEY")
            # Deterministic local-dev master if unset (tests); production must set env.
            master = env.encode("utf-8") if env else hashlib.sha256(b"prismmanifest-dev-hsm-master").digest()
        private = Ed25519PrivateKey.generate()
        pem = private.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
        nonce = os.urandom(12)
        aes = AESGCM(_derive_master(master))
        ct = aes.encrypt(nonce, pem, key_id.encode("utf-8"))
        path = store / f"{key_id}.hsm.json"
        path.write_text(
            json.dumps(
                {
                    "key_id": key_id,
                    "algorithm": "Ed25519",
                    "nonce": nonce.hex(),
                    "ciphertext": ct.hex(),
                    "backend": "software_hsm",
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        (store / "active_key_id.txt").write_text(key_id, encoding="utf-8")
        pub_path = store / f"{key_id}.public.pem"
        pub_path.write_bytes(
            private.public_key().public_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PublicFormat.SubjectPublicKeyInfo,
            )
        )
        return cls(
            key_id=key_id,
            _store_dir=store,
            _master=master,
            _public_key=private.public_key(),
        )

    @classmethod
    def load(
        cls,
        store_dir: str | Path,
        key_id: str | None = None,
        *,
        master_key: bytes | None = None,
    ) -> SoftwareHsmBackend:
        store = Path(store_dir)
        if key_id is None:
            key_id = (store / "active_key_id.txt").read_text(encoding="utf-8").strip()
        master = master_key
        if master is None:
            env = os.environ.get("PRISMMANIFEST_HSM_MASTER_KEY")
            master = env.encode("utf-8") if env else hashlib.sha256(b"prismmanifest-dev-hsm-master").digest()
        pub_pem = (store / f"{key_id}.public.pem").read_bytes()
        public_key = serialization.load_pem_public_key(pub_pem)
        if not isinstance(public_key, Ed25519PublicKey):
            raise AttestationError(f"HSM public key {key_id} is not Ed25519")
        backend = cls(key_id=key_id, _store_dir=store, _master=master, _public_key=public_key)
        # Touch decrypt once to fail fast on bad master
        _ = backend._load_private()
        return backend
