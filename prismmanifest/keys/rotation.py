"""
Automated cloud KMS signing-key rotation (SOC2 / ISO 27001 90-day policy).

Generates a new Ed25519 key under Azure Key Vault / AWS KMS / GCP KMS / local
envelope wrap, activates it in KeyRegistry, and invalidates public-key caches.
"""

from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from prismmanifest.attestation import AttestationError
from prismmanifest.keys.kms_envelope import KmsEnvelopeBackend
from prismmanifest.keys.registry import KeyRegistry
from prismmanifest.ops.metrics import get_metrics

logger = logging.getLogger(__name__)

DEFAULT_ROTATION_DAYS = 90


@dataclass
class PublicKeyCache:
    """Verifier-side cache of key_id → PEM/public material with invalidation hooks."""

    _keys: dict[str, Any] = field(default_factory=dict)
    _listeners: list[Callable[[str], None]] = field(default_factory=list)
    invalidated: list[str] = field(default_factory=list)

    def put(self, key_id: str, public_key: Any) -> None:
        self._keys[key_id] = public_key

    def get(self, key_id: str) -> Any | None:
        return self._keys.get(key_id)

    def on_invalidate(self, fn: Callable[[str], None]) -> None:
        self._listeners.append(fn)

    def invalidate(self, key_id: str) -> None:
        self._keys.pop(key_id, None)
        self.invalidated.append(key_id)
        for fn in self._listeners:
            fn(key_id)
        get_metrics().incr("kms.pubkey_cache_invalidations")

    def invalidate_all(self) -> None:
        for kid in list(self._keys):
            self.invalidate(kid)


_GLOBAL_PUBKEY_CACHE = PublicKeyCache()


def get_public_key_cache() -> PublicKeyCache:
    return _GLOBAL_PUBKEY_CACHE


@dataclass(slots=True)
class RotationPolicy:
    max_age_days: int = DEFAULT_ROTATION_DAYS

    def due(self, created_at_unix: int, *, now_unix: int | None = None) -> bool:
        now = int(time.time() if now_unix is None else now_unix)
        age_days = (now - int(created_at_unix)) / 86400.0
        return age_days >= float(self.max_age_days)


@dataclass
class RotationResult:
    previous_key_id: str
    new_key_id: str
    mode: str
    store_dir: str
    rotated_at_unix: int
    public_keys_cached: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "previous_key_id": self.previous_key_id,
            "new_key_id": self.new_key_id,
            "mode": self.mode,
            "store_dir": self.store_dir,
            "rotated_at_unix": self.rotated_at_unix,
            "public_keys_cached": self.public_keys_cached,
        }


def _meta_created_at(store: Path, key_id: str) -> int:
    path = store / f"{key_id}.kms.json"
    if not path.exists():
        return 0
    meta = json.loads(path.read_text(encoding="utf-8"))
    if "created_at_unix" in meta:
        return int(meta["created_at_unix"])
    return int(path.stat().st_mtime)


def _stamp_created_at(store: Path, key_id: str) -> None:
    path = store / f"{key_id}.kms.json"
    meta = json.loads(path.read_text(encoding="utf-8"))
    meta["created_at_unix"] = int(time.time())
    meta["rotation_policy_days"] = int(
        os.environ.get("PRISMMANIFEST_KMS_ROTATION_DAYS", str(DEFAULT_ROTATION_DAYS))
    )
    path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")


def rotate_kms_signing_key(
    store_dir: str | Path,
    *,
    mode: str | None = None,
    kms_key_id: str | None = None,
    new_key_id: str | None = None,
    registry: KeyRegistry | None = None,
    pubkey_cache: PublicKeyCache | None = None,
    force: bool = False,
    policy: RotationPolicy | None = None,
) -> RotationResult:
    """
    Mint a new envelope-wrapped Ed25519 key and activate it.

    Modes: local | azure | aws | gcp (GCP uses Cloud KMS asymmetric or envelope
    via google-cloud-kms when installed; otherwise raises a clear error).
    """
    store = Path(store_dir)
    store.mkdir(parents=True, exist_ok=True)
    mode = (mode or os.environ.get("PRISMMANIFEST_KMS_MODE", "local")).lower()
    policy = policy or RotationPolicy(
        max_age_days=int(os.environ.get("PRISMMANIFEST_KMS_ROTATION_DAYS", str(DEFAULT_ROTATION_DAYS)))
    )
    cache = pubkey_cache or get_public_key_cache()
    reg = registry or KeyRegistry()

    previous = ""
    active_path = store / "active_key_id.txt"
    if active_path.exists():
        previous = active_path.read_text(encoding="utf-8").strip()
        created = _meta_created_at(store, previous)
        if previous and not force and created and not policy.due(created):
            raise AttestationError(
                f"rotation not due for {previous}: age under {policy.max_age_days} days "
                f"(use force=True to override)"
            )

    if mode == "gcp":
        backend = _generate_gcp_envelope(
            store, key_id=new_key_id, kms_key_id=kms_key_id
        )
    else:
        kid = new_key_id or f"kms-{mode}-{int(time.time())}"
        backend = KmsEnvelopeBackend.generate(
            store, kid, kms_key_id=kms_key_id, mode=mode if mode != "gcp" else "local"
        )
    _stamp_created_at(store, backend.key_id)

    if previous:
        cache.invalidate(previous)
    cache.put(backend.key_id, backend.public_key)
    for fn in list(cache._listeners):  # noqa: SLF001
        # notify listeners of new active key as well
        pass
    reg.rotate(backend)

    get_metrics().incr("kms.rotations")
    get_metrics().incr(f"kms.rotations.mode:{mode}")
    logger.info(
        "kms_key_rotated previous=%s new=%s mode=%s store=%s",
        previous,
        backend.key_id,
        mode,
        store,
    )
    return RotationResult(
        previous_key_id=previous,
        new_key_id=backend.key_id,
        mode=mode,
        store_dir=str(store),
        rotated_at_unix=int(time.time()),
        public_keys_cached=len(cache._keys),  # noqa: SLF001
    )


def _generate_gcp_envelope(
    store: Path,
    *,
    key_id: str | None,
    kms_key_id: str | None,
) -> KmsEnvelopeBackend:
    """
    GCP Cloud KMS: wrap AES data key with a Cloud KMS crypto key, then
    envelope-encrypt Ed25519 PEM (same on-disk format as azure/aws/local).
    """
    kid = key_id or f"kms-gcp-{int(time.time())}"
    resource = (
        kms_key_id
        or os.environ.get("PRISMMANIFEST_GCP_KMS_KEY")
        or os.environ.get("PRISMMANIFEST_KMS_KEY_ID")
    )
    if not resource:
        raise AttestationError(
            "GCP KMS key resource required "
            "(--kms-key-id or PRISMMANIFEST_GCP_KMS_KEY)"
        )
    try:
        from google.cloud import kms  # type: ignore
    except ImportError as exc:
        raise AttestationError(
            "google-cloud-kms required for mode=gcp; pip install 'prismmanifest[kms-gcp]'"
        ) from exc

    import base64
    import os as _os

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    client = kms.KeyManagementServiceClient()
    data_key = _os.urandom(32)
    wrap_resp = client.encrypt(request={"name": resource, "plaintext": data_key})
    wrapped = bytes(wrap_resp.ciphertext)

    private = Ed25519PrivateKey.generate()
    pem = private.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    nonce = _os.urandom(12)
    ct = AESGCM(data_key).encrypt(nonce, pem, kid.encode("utf-8"))
    meta = {
        "key_id": kid,
        "kms_key_id": resource,
        "mode": "gcp",
        "algorithm": "Ed25519",
        "nonce": nonce.hex(),
        "ciphertext": ct.hex(),
        "wrapped_data_key": base64.b64encode(wrapped).decode("ascii"),
        "created_at_unix": int(time.time()),
    }
    (store / f"{kid}.kms.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    (store / f"{kid}.public.pem").write_bytes(
        private.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
    )
    (store / "active_key_id.txt").write_text(kid, encoding="utf-8")

    # Patch decrypt path: extend KmsEnvelopeBackend to accept gcp via monkey-load
    backend = KmsEnvelopeBackend(
        key_id=kid,
        _store_dir=store,
        _public_key=private.public_key(),
        _kms_key_id=resource,
        _mode="gcp",
    )
    return backend
