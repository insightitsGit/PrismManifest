"""In-process C++ FlatBuffer enforce (ctypes) — skip if DLL missing."""

from __future__ import annotations

import pytest

from prismmanifest.attestation import KeyRing, sign_manifest
from prismmanifest.bench.latency import _sample_signed_manifest
from prismmanifest.binary_codec import encode_manifest
from prismmanifest.cpp_bridge import (
    bridge_status,
    cpp_canonical_signing_sha256,
    cpp_inprocess_available,
    decision_code_from_python,
    enforce_fb_inprocess,
    python_canonical_signing_sha256,
)
from prismmanifest.gate import enforce_group3_boundary
@pytest.mark.skipif(not cpp_inprocess_available(), reason="prismmanifest_c.dll not built")
def test_inprocess_accept_matches_python():
    keyring = KeyRing.generate(key_id="ip-test")
    m, fb = _sample_signed_manifest(keyring)
    raw = fb if fb else encode_manifest(m)
    py = enforce_group3_boundary(m, public_keys=keyring, allow_pass_with_human=False)
    cpp = enforce_fb_inprocess(raw, public_pem=keyring.export_public_pem(), key_id=keyring.key_id)
    assert cpp.path == "inprocess"
    assert cpp.code == decision_code_from_python(py)


@pytest.mark.skipif(not cpp_inprocess_available(), reason="prismmanifest_c.dll not built")
def test_signing_hash_parity():
    keyring = KeyRing.generate(key_id="ip-hash")
    m, fb = _sample_signed_manifest(keyring)
    raw = fb if fb else encode_manifest(m)
    py_h = python_canonical_signing_sha256(m)
    cpp_h = cpp_canonical_signing_sha256(raw)
    assert cpp_h is not None
    assert py_h == cpp_h


def test_bridge_status_reports_candidates():
    st = bridge_status()
    assert "inprocess_available" in st
    assert "cli_available" in st
