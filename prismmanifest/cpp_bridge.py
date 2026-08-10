"""
In-process C++ Group 3 FlatBuffer enforce via ctypes.

Falls back to CLI spawn when the shared library is unavailable.
"""

from __future__ import annotations

import ctypes
import hashlib
import os
import subprocess
import tempfile
from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path
from typing import Any

from prismmanifest.attestation import KeyRing, canonical_signing_bytes
from prismmanifest.binary_codec import encode_manifest
from prismmanifest.gate import GateDecision, GateResult
from prismmanifest.schema import GateStatus, ParameterManifest


class CppDecisionCode(IntEnum):
    ACCEPT = 0
    REJECT = 1
    ACCEPT_PENDING_HUMAN = 2


@dataclass(slots=True)
class CppEnforceResult:
    code: int
    message: str
    path: str  # "inprocess" | "cli" | "unavailable"

    @property
    def decision(self) -> GateDecision:
        if self.code == CppDecisionCode.ACCEPT:
            return GateDecision.ACCEPT
        if self.code == CppDecisionCode.ACCEPT_PENDING_HUMAN:
            return GateDecision.ACCEPT_PENDING_HUMAN
        return GateDecision.REJECT


_LIB: ctypes.CDLL | None | bool = False  # False = not probed


def _candidate_dll_paths() -> list[Path]:
    env = os.environ.get("PRISMMANIFEST_C_DLL") or os.environ.get("PRISMMANIFEST_C_LIB")
    roots = [
        Path(__file__).resolve().parents[1] / "cpp" / "gate" / "build" / "Release",
        Path(__file__).resolve().parents[1] / "cpp" / "gate" / "build",
        Path.cwd() / "cpp" / "gate" / "build" / "Release",
    ]
    names = ["prismmanifest_c.dll", "libprismmanifest_c.so", "libprismmanifest_c.dylib", "prismmanifest_c.so"]
    out: list[Path] = []
    if env:
        out.append(Path(env))
    for root in roots:
        for name in names:
            out.append(root / name)
            # MSVC sometimes nests differently
            out.append(root / "Release" / name)
    return out


def load_cpp_lib(*, force_reload: bool = False) -> ctypes.CDLL | None:
    global _LIB
    if _LIB is not False and not force_reload:
        return None if _LIB is None else _LIB  # type: ignore[return-value]
    for path in _candidate_dll_paths():
        if not path.is_file():
            continue
        try:
            lib = ctypes.CDLL(str(path))
            lib.prismmanifest_enforce_fb.argtypes = [
                ctypes.POINTER(ctypes.c_uint8),
                ctypes.c_size_t,
                ctypes.c_char_p,
                ctypes.c_char_p,
                ctypes.c_char_p,
                ctypes.c_int,
                ctypes.c_char_p,
                ctypes.c_size_t,
            ]
            lib.prismmanifest_enforce_fb.restype = ctypes.c_int
            lib.prismmanifest_canonical_signing_sha256.argtypes = [
                ctypes.POINTER(ctypes.c_uint8),
                ctypes.c_size_t,
                ctypes.POINTER(ctypes.c_uint8),
            ]
            lib.prismmanifest_canonical_signing_sha256.restype = ctypes.c_int
            lib.prismmanifest_c_version.restype = ctypes.c_char_p
            _LIB = lib
            return lib
        except OSError:
            continue
    _LIB = None
    return None


def cpp_inprocess_available() -> bool:
    return load_cpp_lib() is not None


def cpp_cli_path() -> Path | None:
    env = os.environ.get("PRISMMANIFEST_GATE_ENFORCE") or ""
    candidates = [
        Path(env) if env else None,
        Path("cpp/gate/build/Release/prismmanifest_gate_enforce.exe"),
        Path(__file__).resolve().parents[1]
        / "cpp"
        / "gate"
        / "build"
        / "Release"
        / "prismmanifest_gate_enforce.exe",
    ]
    for p in candidates:
        if p and p.is_file():
            return p
    return None


def enforce_fb_inprocess(
    fb: bytes,
    *,
    public_pem: bytes | str,
    key_id: str = "",
    dag_id: str = "",
    allow_pass_with_human: bool = False,
) -> CppEnforceResult:
    lib = load_cpp_lib()
    if lib is None:
        return CppEnforceResult(1, "prismmanifest_c shared library not loaded", "unavailable")
    pem = public_pem.encode("utf-8") if isinstance(public_pem, str) else public_pem
    buf = (ctypes.c_uint8 * len(fb)).from_buffer_copy(fb)
    msg = ctypes.create_string_buffer(1024)
    code = int(
        lib.prismmanifest_enforce_fb(
            buf,
            len(fb),
            pem,
            key_id.encode("utf-8"),
            dag_id.encode("utf-8"),
            1 if allow_pass_with_human else 0,
            msg,
            1024,
        )
    )
    return CppEnforceResult(code, msg.value.decode("utf-8", errors="replace"), "inprocess")


def enforce_fb_cli(
    fb: bytes,
    *,
    public_pem: bytes | str,
    key_id: str = "",
    dag_id: str = "",
) -> CppEnforceResult:
    exe = cpp_cli_path()
    if exe is None:
        return CppEnforceResult(1, "prismmanifest_gate_enforce not found", "unavailable")
    pem_bytes = public_pem.encode("utf-8") if isinstance(public_pem, str) else public_pem
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        fb_path = td_path / "m.fb"
        pem_path = td_path / "pub.pem"
        fb_path.write_bytes(fb)
        pem_path.write_bytes(pem_bytes)
        cmd = [str(exe), str(fb_path), str(pem_path)]
        if key_id:
            cmd.append(key_id)
        if dag_id:
            cmd.append(dag_id)
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        msg = (proc.stdout or proc.stderr or "").strip()
        return CppEnforceResult(int(proc.returncode), msg, "cli")


def enforce_fb(
    fb: bytes,
    *,
    public_pem: bytes | str,
    key_id: str = "",
    dag_id: str = "",
    allow_pass_with_human: bool = False,
    prefer_inprocess: bool = True,
) -> CppEnforceResult:
    if prefer_inprocess and cpp_inprocess_available():
        return enforce_fb_inprocess(
            fb,
            public_pem=public_pem,
            key_id=key_id,
            dag_id=dag_id,
            allow_pass_with_human=allow_pass_with_human,
        )
    return enforce_fb_cli(fb, public_pem=public_pem, key_id=key_id, dag_id=dag_id)


def cpp_canonical_signing_sha256(fb: bytes) -> bytes | None:
    lib = load_cpp_lib()
    if lib is None:
        return None
    buf = (ctypes.c_uint8 * len(fb)).from_buffer_copy(fb)
    out = (ctypes.c_uint8 * 32)()
    rc = int(lib.prismmanifest_canonical_signing_sha256(buf, len(fb), out))
    if rc != 0:
        return None
    return bytes(out)


def python_canonical_signing_sha256(manifest: ParameterManifest) -> bytes:
    return hashlib.sha256(canonical_signing_bytes(manifest)).digest()


def decision_code_from_python(result: GateResult) -> int:
    if result.decision is GateDecision.ACCEPT:
        return int(CppDecisionCode.ACCEPT)
    if result.decision is GateDecision.ACCEPT_PENDING_HUMAN:
        return int(CppDecisionCode.ACCEPT_PENDING_HUMAN)
    return int(CppDecisionCode.REJECT)


def enforce_manifest_cpp(
    manifest: ParameterManifest,
    keyring: KeyRing,
    *,
    allow_pass_with_human: bool = False,
    prefer_inprocess: bool = True,
) -> CppEnforceResult:
    fb = encode_manifest(manifest)
    pem = keyring.export_public_pem()
    return enforce_fb(
        fb,
        public_pem=pem,
        key_id=keyring.key_id,
        dag_id=manifest.dag_id,
        allow_pass_with_human=allow_pass_with_human,
        prefer_inprocess=prefer_inprocess,
    )


def bridge_status() -> dict[str, Any]:
    lib = load_cpp_lib()
    ver = None
    if lib is not None:
        try:
            raw = lib.prismmanifest_c_version()
            ver = raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)
        except Exception:
            ver = "unknown"
    return {
        "inprocess_available": lib is not None,
        "inprocess_version": ver,
        "cli_available": cpp_cli_path() is not None,
        "cli_path": str(cpp_cli_path()) if cpp_cli_path() else None,
        "dll_candidates": [str(p) for p in _candidate_dll_paths() if p.is_file()],
    }
