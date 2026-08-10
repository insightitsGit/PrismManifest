"""
Hard security boundary for Group 3 execution.

The Python @parameter_gated decorator is DX only. This module implements the
real gate checks that the C++/gRPC Group 3 entrypoint must enforce.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Literal, MutableSet

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from prismmanifest.attestation import AttestationError, KeyRing, verify_manifest
from prismmanifest.binary_codec import decode_manifest, encode_manifest
from prismmanifest.ops.telemetry import record_enforce_decision
from prismmanifest.policy import replay_guard_enabled, replay_store_path
from prismmanifest.schema import GateStatus, ParameterManifest

# Default clock-skew window for attestation freshness (threat model §7).
DEFAULT_MAX_SKEW_SECONDS = 300

_PROCESS_REPLAY: ReplayGuard | None = None
_PROCESS_REPLAY_LOCK = threading.Lock()


@dataclass
class ReplayGuard:
    """Reject previously seen attestation signatures / receipt ids at the gate."""

    seen_signatures: MutableSet[str] = field(default_factory=set)
    seen_receipt_ids: MutableSet[str] = field(default_factory=set)

    def check_and_record(self, *, signature_b64: str, receipt_id: str | None = None) -> str | None:
        if not signature_b64:
            return "missing attestation signature"
        if signature_b64 in self.seen_signatures:
            return "replay rejected: attestation signature already consumed"
        if receipt_id and receipt_id in self.seen_receipt_ids:
            return "replay rejected: receipt_id already consumed"
        self.seen_signatures.add(signature_b64)
        if receipt_id:
            self.seen_receipt_ids.add(receipt_id)
        return None


class FileReplayGuard(ReplayGuard):
    """Durable replay log (jsonl) with thread lock — pilot multi-worker shared disk."""

    def __init__(self, path: str | Path) -> None:
        super().__init__()
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            sig = row.get("signature_b64") or ""
            rid = row.get("receipt_id")
            if sig:
                self.seen_signatures.add(sig)
            if rid:
                self.seen_receipt_ids.add(str(rid))

    def check_and_record(self, *, signature_b64: str, receipt_id: str | None = None) -> str | None:
        with self._lock:
            err = super().check_and_record(signature_b64=signature_b64, receipt_id=receipt_id)
            if err:
                return err
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(
                    json.dumps(
                        {
                            "signature_b64": signature_b64,
                            "receipt_id": receipt_id,
                            "at_unix": int(time.time()),
                        }
                    )
                    + "\n"
                )
            return None


def get_default_replay_guard() -> ReplayGuard | None:
    """Process-wide default guard when policy enables replay protection."""
    if not replay_guard_enabled():
        return None
    global _PROCESS_REPLAY
    with _PROCESS_REPLAY_LOCK:
        if _PROCESS_REPLAY is None:
            store = replay_store_path()
            _PROCESS_REPLAY = FileReplayGuard(store) if store else ReplayGuard()
        return _PROCESS_REPLAY


def reset_default_replay_guard_for_tests() -> None:
    """Clear process-default guard (tests only)."""
    global _PROCESS_REPLAY
    with _PROCESS_REPLAY_LOCK:
        _PROCESS_REPLAY = None


class GateError(Exception):
    """Raised when the Group 3 boundary refuses execution."""


class GateDecision(str, Enum):
    ACCEPT = "ACCEPT"
    ACCEPT_PENDING_HUMAN = "ACCEPT_PENDING_HUMAN"
    REJECT = "REJECT"


@dataclass(slots=True)
class GateResult:
    decision: GateDecision
    gate_status: GateStatus
    message: str
    manifest: ParameterManifest


def make_human_approval_token(manifest: ParameterManifest, keyring: KeyRing | object) -> str:
    """
    Authorized human-clearance artifact for PASS_WITH_HUMAN manifests.

    Token = hex HMAC-SHA256 over canonical signing material + gate status.
    Uses SigningBackend.approval_mac when available (HSM/KMS); else KeyRing raw key.
    """
    from prismmanifest.attestation import canonical_signing_bytes

    material = canonical_signing_bytes(manifest) + b"|PASS_WITH_HUMAN|" + manifest.dag_id.encode()
    if hasattr(keyring, "approval_mac"):
        return keyring.approval_mac(material).hex()  # type: ignore[no-any-return]
    if isinstance(keyring, KeyRing):
        key = keyring.private_key.private_bytes_raw()
        return hmac.new(key, material, hashlib.sha256).hexdigest()
    raise GateError("human approval requires KeyRing or SigningBackend with approval_mac")


def verify_human_approval_token(
    manifest: ParameterManifest,
    keyring: KeyRing | object,
    token: str,
) -> bool:
    expected = make_human_approval_token(manifest, keyring)
    return hmac.compare_digest(expected, token or "")


def enforce_group3_boundary(
    manifest: ParameterManifest | bytes,
    *,
    public_keys: dict[str, Ed25519PublicKey] | KeyRing | object,
    expected_dag_id: str | None = None,
    expected_dag_compatibility_hash: str | None = None,
    allow_pass_with_human: bool = False,
    human_approval_token: str | None = None,
    now_unix: int | None = None,
    max_skew_seconds: int | None = DEFAULT_MAX_SKEW_SECONDS,
    replay_guard: ReplayGuard | None | Literal[False] = None,
    receipt_id: str | None = None,
) -> GateResult:
    """
    Binary/service gate: verify attestation and gate status before DAG execution.

    - REFUSE -> always reject
    - PASS -> accept
    - PASS_WITH_HUMAN -> accept only with a valid human_approval_token
      (allow_pass_with_human alone is NOT sufficient — closes unauthorized override)
    - Unsigned / bad signature -> reject
    - Stale signed_at_unix (outside skew window) -> reject when max_skew_seconds set
    - Replayed signature / receipt_id -> reject when replay guard active
      (default: on via process guard / ``PRISMMANIFEST_REPLAY_STORE``;
      pass ``replay_guard=False`` to disable for a call)
    """
    if isinstance(manifest, (bytes, bytearray, memoryview)):
        try:
            manifest = decode_manifest(bytes(manifest))
        except Exception as exc:  # noqa: BLE001
            raise GateError(f"invalid FlatBuffer ParameterManifest: {exc}") from exc

    try:
        verify_manifest(manifest, public_keys)
    except AttestationError as exc:
        raise GateError(f"attestation failed: {exc}") from exc

    if max_skew_seconds is not None:
        ts = int(manifest.attestation.signed_at_unix or 0)
        if ts <= 0:
            raise GateError("attestation freshness failed: missing signed_at_unix")
        now = int(time.time() if now_unix is None else now_unix)
        skew = abs(now - ts)
        if skew > int(max_skew_seconds):
            raise GateError(
                f"attestation freshness failed: signed_at skew {skew}s exceeds "
                f"max_skew_seconds={max_skew_seconds}"
            )

    active_replay: ReplayGuard | None
    if replay_guard is False:
        active_replay = None
    elif replay_guard is None:
        active_replay = get_default_replay_guard()
    else:
        active_replay = replay_guard
    if active_replay is not None:
        replay_err = active_replay.check_and_record(
            signature_b64=manifest.attestation.signature_base64,
            receipt_id=receipt_id,
        )
        if replay_err:
            raise GateError(replay_err)

    if expected_dag_id is not None and manifest.dag_id != expected_dag_id:
        raise GateError(
            f"dag_id mismatch: expected {expected_dag_id!r}, got {manifest.dag_id!r}"
        )

    if (
        expected_dag_compatibility_hash is not None
        and manifest.dag_compatibility_hash != expected_dag_compatibility_hash
    ):
        raise GateError("dag_compatibility_hash mismatch; stale manifest rejected")

    if manifest.gate is GateStatus.REFUSE:
        result = GateResult(
            decision=GateDecision.REJECT,
            gate_status=manifest.gate,
            message="gate=REFUSE: Group 3 execution blocked",
            manifest=manifest,
        )
        record_enforce_decision(
            result.decision.value,
            gate_status=manifest.gate.value,
            dag_id=manifest.dag_id,
        )
        return result

    if manifest.gate is GateStatus.PASS_WITH_HUMAN:
        if not allow_pass_with_human:
            result = GateResult(
                decision=GateDecision.ACCEPT_PENDING_HUMAN,
                gate_status=manifest.gate,
                message="gate=PASS_WITH_HUMAN: awaiting human review clearance",
                manifest=manifest,
            )
            record_enforce_decision(
                result.decision.value,
                gate_status=manifest.gate.value,
                dag_id=manifest.dag_id,
            )
            return result
        can_approve = isinstance(public_keys, KeyRing) or hasattr(public_keys, "approval_mac")
        if not can_approve:
            result = GateResult(
                decision=GateDecision.ACCEPT_PENDING_HUMAN,
                gate_status=manifest.gate,
                message="gate=PASS_WITH_HUMAN: human approval requires KeyRing/SigningBackend issuer",
                manifest=manifest,
            )
            record_enforce_decision(
                result.decision.value,
                gate_status=manifest.gate.value,
                dag_id=manifest.dag_id,
            )
            return result
        if not verify_human_approval_token(manifest, public_keys, human_approval_token or ""):
            result = GateResult(
                decision=GateDecision.REJECT,
                gate_status=manifest.gate,
                message="gate=PASS_WITH_HUMAN: missing or unauthorized human approval artifact",
                manifest=manifest,
            )
            record_enforce_decision(
                result.decision.value,
                gate_status=manifest.gate.value,
                dag_id=manifest.dag_id,
            )
            return result
        result = GateResult(
            decision=GateDecision.ACCEPT,
            gate_status=manifest.gate,
            message="gate=PASS_WITH_HUMAN: authorized human clearance granted",
            manifest=manifest,
        )
        record_enforce_decision(
            result.decision.value,
            gate_status=manifest.gate.value,
            dag_id=manifest.dag_id,
        )
        return result

    if manifest.gate is GateStatus.PASS:
        result = GateResult(
            decision=GateDecision.ACCEPT,
            gate_status=manifest.gate,
            message="gate=PASS: execution allowed",
            manifest=manifest,
        )
        record_enforce_decision(
            result.decision.value,
            gate_status=manifest.gate.value,
            dag_id=manifest.dag_id,
        )
        return result

    raise GateError(f"unknown gate status: {manifest.gate}")


def require_executable(
    manifest: ParameterManifest | bytes,
    *,
    public_keys: dict[str, Ed25519PublicKey] | KeyRing | object,
    expected_dag_id: str | None = None,
    expected_dag_compatibility_hash: str | None = None,
    allow_pass_with_human: bool = False,
    human_approval_token: str | None = None,
    now_unix: int | None = None,
    max_skew_seconds: int | None = DEFAULT_MAX_SKEW_SECONDS,
    replay_guard: ReplayGuard | None | Literal[False] = None,
    receipt_id: str | None = None,
) -> ParameterManifest:
    """Raise GateError unless the manifest is accepted for Group 3 execution."""
    result = enforce_group3_boundary(
        manifest,
        public_keys=public_keys,
        expected_dag_id=expected_dag_id,
        expected_dag_compatibility_hash=expected_dag_compatibility_hash,
        allow_pass_with_human=allow_pass_with_human,
        human_approval_token=human_approval_token,
        now_unix=now_unix,
        max_skew_seconds=max_skew_seconds,
        replay_guard=replay_guard,
        receipt_id=receipt_id,
    )
    if result.decision is not GateDecision.ACCEPT:
        raise GateError(result.message)
    return result.manifest


def sealed_flatbuffer(manifest: ParameterManifest) -> bytes:
    """Encode a (typically signed) manifest to FlatBuffer bytes for the wire."""
    return encode_manifest(manifest)
