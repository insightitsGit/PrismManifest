"""Smoke tests for steps 5–7 harnesses (no live Gemini required)."""

from __future__ import annotations

from pathlib import Path

from prismmanifest.bench.arch_e2e import run_arch_e2e
from prismmanifest.bench.ugly_corpus import build_ugly_packs, materialize_ugly_corpus


def test_ugly_corpus_materializes(tmp_path: Path):
    packs = build_ugly_packs()
    assert len(packs) >= 6
    manifest = materialize_ugly_corpus(tmp_path)
    assert (tmp_path / "MANIFEST.json").is_file()
    assert len(manifest) == len(packs)
    assert (tmp_path / f"{packs[0].pack_id}.pdf").is_file()


def test_arch_e2e_runs_without_gemini(tmp_path: Path):
    report = run_arch_e2e(out_dir=tmp_path, use_gemini=False)
    assert report.rows
    paths = {r.path for r in report.rows}
    assert any("CPU_pipeline" in p for p in paths)
    assert any("CUDA_gate" in p for p in paths)
    assert (tmp_path / "ARCH_E2E.md").is_file()
