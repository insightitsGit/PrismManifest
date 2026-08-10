"""
KMS envelope encryption for Ed25519 signing keys (FEAT-5).

Production paths:
  - **Azure Key Vault** (preferred for this deployment): wrap/unwrap AES-256 data key
  - AWS KMS CMK via GenerateDataKey / Decrypt
  - Local AES envelope when PRISMMANIFEST_KMS_MODE=local (CI / offline)

Signing still uses Ed25519 locally after ephemeral unwrap — Key Vault/KMS holds
the wrapping key; Ed25519 private PEM never rests in plaintext.
"""

from __future__ import annotations

import base64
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


@dataclass(slots=True)
class KmsEnvelopeBackend:
    key_id: str
    _store_dir: Path
    _public_key: Ed25519PublicKey
    _kms_key_id: str
    _mode: str  # "azure" | "aws" | "local"

    @property
    def public_key(self) -> Ed25519PublicKey:
        return self._public_key

    @property
    def backend_kind(self) -> str:
        return f"kms_envelope:{self._mode}"

    def sign(self, message: bytes) -> bytes:
        private = self._unwrap_private()
        try:
            return private.sign(message)
        finally:
            del private

    def approval_mac(self, material: bytes) -> bytes:
        private = self._unwrap_private()
        try:
            return hmac.new(private.private_bytes_raw(), material, hashlib.sha256).digest()
        finally:
            del private

    def _meta_path(self) -> Path:
        return self._store_dir / f"{self.key_id}.kms.json"

    def _unwrap_private(self) -> Ed25519PrivateKey:
        meta = json.loads(self._meta_path().read_text(encoding="utf-8"))
        wrapped = base64.b64decode(meta["wrapped_data_key"])
        nonce = bytes.fromhex(meta["nonce"])
        ct = bytes.fromhex(meta["ciphertext"])
        data_key = self._decrypt_data_key(wrapped, meta.get("kms_key_id", self._kms_key_id))
        try:
            pem = AESGCM(data_key).decrypt(nonce, ct, self.key_id.encode("utf-8"))
            key = serialization.load_pem_private_key(pem, password=None)
            if not isinstance(key, Ed25519PrivateKey):
                raise AttestationError("unwrapped key is not Ed25519")
            return key
        finally:
            # best-effort wipe
            data_key = b"\x00" * len(data_key)

    def _decrypt_data_key(self, wrapped: bytes, kms_key_id: str) -> bytes:
        if self._mode == "azure":
            return _azure_unwrap_data_key(wrapped, kms_key_id)
        if self._mode == "aws":
            try:
                import boto3  # type: ignore
            except ImportError as exc:
                raise AttestationError(
                    "boto3 required for AWS KMS envelope; pip install 'prismmanifest[kms-aws]' "
                    "or use mode=azure / mode=local"
                ) from exc
            client = boto3.client("kms")
            resp = client.decrypt(CiphertextBlob=wrapped, KeyId=kms_key_id)
            return resp["Plaintext"]
        if self._mode == "gcp":
            try:
                from google.cloud import kms  # type: ignore
            except ImportError as exc:
                raise AttestationError(
                    "google-cloud-kms required for mode=gcp; pip install 'prismmanifest[kms-gcp]'"
                ) from exc
            client = kms.KeyManagementServiceClient()
            resp = client.decrypt(request={"name": kms_key_id, "ciphertext": wrapped})
            return bytes(resp.plaintext)
        # local mode: wrapped = AESGCM(sha256(master))(nonce || data_key)
        master = os.environ.get("PRISMMANIFEST_KMS_LOCAL_MASTER")
        if not master:
            master = "prismmanifest-local-kms-master"
        mk = hashlib.sha256(master.encode("utf-8")).digest()
        nonce, ct = wrapped[:12], wrapped[12:]
        return AESGCM(mk).decrypt(nonce, ct, kms_key_id.encode("utf-8"))

    @classmethod
    def generate(
        cls,
        store_dir: str | Path,
        key_id: str,
        *,
        kms_key_id: str | None = None,
        mode: str | None = None,
    ) -> KmsEnvelopeBackend:
        store = Path(store_dir)
        store.mkdir(parents=True, exist_ok=True)
        mode = (mode or os.environ.get("PRISMMANIFEST_KMS_MODE", "local")).lower()
        if mode not in ("local", "azure", "aws", "gcp"):
            raise AttestationError(f"unsupported KMS mode: {mode!r} (use local|azure|aws|gcp)")
        if mode == "gcp":
            from prismmanifest.keys.rotation import _generate_gcp_envelope

            return _generate_gcp_envelope(store, key_id=key_id, kms_key_id=kms_key_id)
        kms_key_id = (
            kms_key_id
            or os.environ.get("PRISMMANIFEST_AZURE_KEY_ID")
            or os.environ.get("PRISMMANIFEST_KMS_KEY_ID")
            or ("local/prismmanifest-cmk" if mode == "local" else "")
        )
        if mode != "local" and not kms_key_id:
            raise AttestationError(
                "kms_key_id required for azure/aws "
                "(set --kms-key-id or PRISMMANIFEST_AZURE_KEY_ID / PRISMMANIFEST_KMS_KEY_ID)"
            )
        private = Ed25519PrivateKey.generate()
        pem = private.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
        data_key, wrapped = cls._generate_data_key(kms_key_id, mode)
        nonce = os.urandom(12)
        ct = AESGCM(data_key).encrypt(nonce, pem, key_id.encode("utf-8"))
        meta = {
            "key_id": key_id,
            "kms_key_id": kms_key_id,
            "mode": mode,
            "algorithm": "Ed25519",
            "nonce": nonce.hex(),
            "ciphertext": ct.hex(),
            "wrapped_data_key": base64.b64encode(wrapped).decode("ascii"),
            "created_at_unix": int(__import__("time").time()),
        }
        (store / f"{key_id}.kms.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        (store / f"{key_id}.public.pem").write_bytes(
            private.public_key().public_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PublicFormat.SubjectPublicKeyInfo,
            )
        )
        (store / "active_key_id.txt").write_text(key_id, encoding="utf-8")
        return cls(
            key_id=key_id,
            _store_dir=store,
            _public_key=private.public_key(),
            _kms_key_id=kms_key_id,
            _mode=mode,
        )

    @staticmethod
    def _generate_data_key(kms_key_id: str, mode: str) -> tuple[bytes, bytes]:
        if mode == "azure":
            data_key = os.urandom(32)
            wrapped = _azure_wrap_data_key(data_key, kms_key_id)
            return data_key, wrapped
        if mode == "aws":
            try:
                import boto3  # type: ignore
            except ImportError as exc:
                raise AttestationError("boto3 required for AWS KMS mode") from exc
            client = boto3.client("kms")
            resp = client.generate_data_key(KeyId=kms_key_id, KeySpec="AES_256")
            return resp["Plaintext"], resp["CiphertextBlob"]
        data_key = os.urandom(32)
        master = os.environ.get("PRISMMANIFEST_KMS_LOCAL_MASTER", "prismmanifest-local-kms-master")
        mk = hashlib.sha256(master.encode("utf-8")).digest()
        nonce = os.urandom(12)
        wrapped = nonce + AESGCM(mk).encrypt(nonce, data_key, kms_key_id.encode("utf-8"))
        return data_key, wrapped

    @classmethod
    def load(
        cls,
        store_dir: str | Path,
        key_id: str | None = None,
        *,
        mode: str | None = None,
    ) -> KmsEnvelopeBackend:
        store = Path(store_dir)
        if key_id is None:
            key_id = (store / "active_key_id.txt").read_text(encoding="utf-8").strip()
        meta = json.loads((store / f"{key_id}.kms.json").read_text(encoding="utf-8"))
        pub = serialization.load_pem_public_key((store / f"{key_id}.public.pem").read_bytes())
        if not isinstance(pub, Ed25519PublicKey):
            raise AttestationError("KMS public key is not Ed25519")
        backend = cls(
            key_id=key_id,
            _store_dir=store,
            _public_key=pub,
            _kms_key_id=meta["kms_key_id"],
            _mode=mode or meta.get("mode") or "local",
        )
        _ = backend._unwrap_private()
        return backend


def _azure_crypto_client(key_id: str):
    """Build Azure Key Vault cryptography client (DefaultAzureCredential)."""
    try:
        from azure.identity import DefaultAzureCredential  # type: ignore
        from azure.keyvault.keys.crypto import CryptographyClient  # type: ignore
    except ImportError as exc:
        raise AttestationError(
            "Azure SDK required for mode=azure; pip install 'prismmanifest[kms-azure]' "
            "(azure-identity, azure-keyvault-keys)"
        ) from exc
    credential = DefaultAzureCredential()
    return CryptographyClient(key_id, credential)


def _azure_wrap_data_key(data_key: bytes, key_id: str) -> bytes:
    from azure.keyvault.keys.crypto import KeyWrapAlgorithm  # type: ignore

    client = _azure_crypto_client(key_id)
    # Prefer AES-KW; fall back to RSA-OAEP if the vault key is RSA-only.
    try:
        result = client.wrap_key(KeyWrapAlgorithm.aes_256, data_key)
    except Exception:
        result = client.wrap_key(KeyWrapAlgorithm.rsa_oaep_256, data_key)
    return bytes(result.encrypted_key)


def _azure_unwrap_data_key(wrapped: bytes, key_id: str) -> bytes:
    from azure.keyvault.keys.crypto import KeyWrapAlgorithm  # type: ignore

    client = _azure_crypto_client(key_id)
    last_exc: Exception | None = None
    for algo in (KeyWrapAlgorithm.aes_256, KeyWrapAlgorithm.rsa_oaep_256):
        try:
            result = client.unwrap_key(algo, wrapped)
            return bytes(result.key)
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            continue
    raise AttestationError(f"Azure Key Vault unwrap failed: {last_exc}")
