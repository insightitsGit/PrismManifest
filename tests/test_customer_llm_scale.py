"""Customer corpus + LLM scale harness (stub / synthetic — no API)."""

from __future__ import annotations

from pathlib import Path

from prismmanifest.bench.customer_corpus import run_customer_pdf_bench
from prismmanifest.bench.llm_multimodel import expand_ugly_packs, run_llm_multimodel_bench


def test_expand_ugly_packs():
    packs = expand_ugly_packs(n=20, seed=1)
    assert len(packs) == 20
    assert len({p.pack_id for p in packs}) == 20


def test_llm_scale_stub(tmp_path: Path):
    payload = run_llm_multimodel_bench(
        out_dir=tmp_path / "llm",
        n_packs=12,
        force_stub=True,
        use_pdf=True,
    )
    assert payload["mode"] == "stub"
    assert payload["total_cases"] == 12
    assert payload["pass"] is True


def test_customer_pdf_synthetic(tmp_path: Path):
    corpus = tmp_path / "corpus"
    out = tmp_path / "out"
    payload = run_customer_pdf_bench(
        corpus_dir=corpus, out_dir=out, seed_synthetic_if_empty=True
    )
    assert payload["packages"] >= 1
    assert payload["status"] in ("PASS", "FAIL")
    assert payload["false_accepts"] == 0
