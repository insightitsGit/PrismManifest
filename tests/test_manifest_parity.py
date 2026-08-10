"""Manifest parity harness smoke (small N)."""

from __future__ import annotations

from prismmanifest.bench.manifest_parity import run_manifest_parity
from prismmanifest.cpp_bridge import cpp_cli_path, cpp_inprocess_available


def test_manifest_parity_smoke():
    if not (cpp_inprocess_available() or cpp_cli_path()):
        import pytest

        pytest.skip("C++ gate binary/DLL not available")
    report = run_manifest_parity(
        n_packages=8,
        include_planted=True,
        require_cuda=False,
        prefer_inprocess=True,
    )
    assert report.fb_roundtrip_fail == 0
    assert report.py_cpp_decision_fail == 0
    assert report.pass_()
