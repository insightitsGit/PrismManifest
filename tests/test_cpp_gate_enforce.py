"""FEAT-1 / BUG-2: C++ FlatBuffer gate + canonicalize parity (when binary built)."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from prismmanifest.attestation import KeyRing, canonical_signing_bytes, sign_manifest
from prismmanifest.binary_codec import encode_manifest
from prismmanifest.canonicalize import to_micro_units
from prismmanifest.schema import GateStatus

ROOT = Path(__file__).resolve().parents[1]
CPP_GATE = ROOT / "cpp" / "gate"


def _find_enforce_binary() -> Path | None:
    env = os.environ.get("PRISMMANIFEST_GATE_ENFORCE")
    if env and Path(env).exists():
        return Path(env)
    candidates = [
        CPP_GATE / "build" / "prismmanifest_gate_enforce.exe",
        CPP_GATE / "build" / "prismmanifest_gate_enforce",
        CPP_GATE / "build" / "Release" / "prismmanifest_gate_enforce.exe",
        CPP_GATE / "build" / "Debug" / "prismmanifest_gate_enforce.exe",
    ]
    for c in candidates:
        if c.exists():
            return c
    return None


def _find_canonicalize_binary() -> Path | None:
    env = os.environ.get("PRISMMANIFEST_CANONICALIZE")
    if env and Path(env).exists():
        return Path(env)
    candidates = [
        CPP_GATE / "build" / "prismmanifest_canonicalize.exe",
        CPP_GATE / "build" / "prismmanifest_canonicalize",
        CPP_GATE / "build" / "Release" / "prismmanifest_canonicalize.exe",
        CPP_GATE / "build" / "Debug" / "prismmanifest_canonicalize.exe",
    ]
    for c in candidates:
        if c.exists():
            return c
    return None


@pytest.fixture
def fixtures(tmp_path, sample_manifest, keyring):
    from prismmanifest.schema import ParameterManifest

    pass_m = ParameterManifest.from_dict(sample_manifest.to_dict())
    fb_path = tmp_path / "pass.fbs"
    fb_path.write_bytes(encode_manifest(pass_m))
    pem_path = tmp_path / "pub.pem"
    pem_path.write_bytes(keyring.export_public_pem())

    refuse = ParameterManifest.from_dict(sample_manifest.to_dict())
    refuse.gate = GateStatus.REFUSE
    sign_manifest(refuse, keyring)
    refuse_path = tmp_path / "refuse.fbs"
    refuse_path.write_bytes(encode_manifest(refuse))

    unsigned = ParameterManifest.from_dict(sample_manifest.to_dict())
    sign_manifest(unsigned, keyring)
    unsigned.attestation.signature_base64 = ""
    unsigned_path = tmp_path / "unsigned.fbs"
    unsigned_path.write_bytes(encode_manifest(unsigned))

    return {
        "pass": fb_path,
        "refuse": refuse_path,
        "unsigned": unsigned_path,
        "pem": pem_path,
        "key_id": keyring.key_id,
    }


def test_python_signing_bytes_stable(sample_manifest):
    a = canonical_signing_bytes(sample_manifest)
    b = canonical_signing_bytes(sample_manifest)
    assert a == b
    assert a.startswith(b"{")


@pytest.mark.skipif(_find_enforce_binary() is None, reason="prismmanifest_gate_enforce not built")
def test_cpp_rejects_unsigned_refuse_accepts_pass(fixtures):
    exe = _find_enforce_binary()
    assert exe is not None

    def run(fb: Path) -> subprocess.CompletedProcess:
        return subprocess.run(
            [str(exe), str(fb), str(fixtures["pem"]), fixtures["key_id"], "capital_gains_v3"],
            capture_output=True,
            text=True,
            check=False,
        )

    ok = run(fixtures["pass"])
    assert ok.returncode == 0, ok.stdout + ok.stderr

    refuse = run(fixtures["refuse"])
    assert refuse.returncode == 1
    assert "REFUSE" in refuse.stdout or "REFUSE" in refuse.stderr

    unsigned = run(fixtures["unsigned"])
    assert unsigned.returncode == 1


@pytest.mark.skipif(_find_canonicalize_binary() is None, reason="prismmanifest_canonicalize not built")
@pytest.mark.parametrize(
    "raw",
    [
        "$450,000.00",
        "450000",
        "(10,500.00)",
        "100.50-",
        "€1,234.56",
        "0.1",
        "1.2345674",  # half-even edge toward even micro
    ],
)
def test_cpp_canonicalize_matches_python(raw):
    exe = _find_canonicalize_binary()
    assert exe is not None
    py = to_micro_units(raw)
    proc = subprocess.run(
        [str(exe), raw],
        capture_output=True,
        text=True,
        check=False,
        encoding="utf-8",
        errors="replace",
    )
    assert proc.returncode == 0, proc.stderr
    # CLI prints: <micro-units>\n<format_fixed>
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    assert lines, proc.stdout
    assert int(lines[0]) == py
