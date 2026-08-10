"""Pytest entry for FinancePackBench-G4 (related to PrismManifest Group 4 — confirmed)."""

from pathlib import Path

from prismmanifest.bench.g4_suite.cases import build_g4_cases
from prismmanifest.bench.g4_suite.harness import run_g4_suite
from prismmanifest.bench.g4_suite.report import summarize, write_g4_report


def test_g4_suite_related_and_runs(tmp_path: Path):
    cases = build_g4_cases()
    assert any(c.test_id == "G4-001" for c in cases)
    assert any("bypass" in c.test_id or c.failure_category == "group3_bypass" for c in cases)
    # Keep CI bounded: drop heavy fuzz from pytest; CLI runs full fuzz
    cases = [c for c in cases if not c.test_id.startswith("G4-044-fuzz-")]
    results = run_g4_suite(cases)
    report = write_g4_report(results, tmp_path / "g4")
    assert report.exists()
    summary = summarize(results)
    # Absolute: zero false accepts
    assert summary["executive_summary"]["false_accepts"] == 0
    # Absolute: zero group3 bypasses
    assert summary["executive_summary"]["group3_bypasses"] == 0
