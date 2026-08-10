"""B3 semantic binding — wrong field must not PASS."""

from __future__ import annotations

from prismmanifest.bench.semantic_binding import run_semantic_binding_bench


def test_semantic_binding_no_false_accepts():
    summary = run_semantic_binding_bench()
    assert summary["false_accepts"] == 0
    assert summary["passed"] == summary["cases"]
