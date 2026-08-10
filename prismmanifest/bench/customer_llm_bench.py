"""
Step 6 — Ugly-document + real LLM critical-FA benchmark.

Uses synthetic ugly corpus (fax/OCR/distractors) + Gemini when keyed.
Hard $20 budget abort inherited from GeminiClient.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from prismmanifest.attestation import KeyRing
from prismmanifest.bench.llm_e2e import LlmCaseResult, LlmE2EReport, _score
from prismmanifest.bench.ugly_corpus import UglyPack, build_ugly_packs, materialize_ugly_corpus
from prismmanifest.gate import GateDecision, enforce_group3_boundary
from prismmanifest.ingest.dual_ocr import DualOcrIngestor
from prismmanifest.llm.extractor import GeminiSpanExtractor
from prismmanifest.llm.gemini import BudgetExceeded, GeminiClient, HARD_BUDGET_USD
from prismmanifest.router.intent import DocumentPackage, IntentRouter
from prismmanifest.verification.pipeline import PrismManifestPipeline
import time


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s or "")


def run_customer_llm_bench(
    *,
    out_dir: Path,
    client: GeminiClient | None = None,
    use_pdf: bool = True,
    seed: int = 42,
) -> dict[str, Any]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    corpus_dir = out_dir / "corpus"
    manifest = materialize_ugly_corpus(corpus_dir, seed=seed)
    packs = build_ugly_packs(seed=seed)

    client = client or GeminiClient.from_env()
    keyring = KeyRing.generate(key_id="customer-llm")
    pipeline = PrismManifestPipeline(keyring)
    ingestor = DualOcrIngestor()
    report = LlmE2EReport(model=client.model)
    report.notes.append(f"ugly packs={len(packs)} use_pdf={use_pdf}")
    report.notes.append(f"hard_budget_usd={HARD_BUDGET_USD}")

    value_mismatches = 0
    for pack, meta in zip(packs, manifest, strict=True):
        t0 = time.perf_counter()
        try:
            extractor = GeminiSpanExtractor(
                client,
                field_names=["agi_usd"],
                user_request=pack.user_request,
            )
            if use_pdf:
                evidence = ingestor.ingest_pdf(
                    meta["pdf"],
                    form_type="IRS_FORM_1040",
                    tax_year=pack.tax_year,
                )
                from prismmanifest.anchors.parser import FormLayoutAnchorParser

                FormLayoutAnchorParser().assign_anchors(evidence)
                package = DocumentPackage(
                    doc_id=pack.pack_id,
                    pages=pack.pages,
                    form_type="IRS_FORM_1040",
                    tax_year=pack.tax_year,
                )
                extraction = extractor(package, evidence)
                result = pipeline.run_on_evidence(evidence=evidence, extraction=extraction)
            else:
                package = DocumentPackage(
                    doc_id=pack.pack_id,
                    pages=pack.pages,
                    form_type="IRS_FORM_1040",
                    tax_year=pack.tax_year,
                )
                routed = IntentRouter(extractor=extractor).run(package)
                result = pipeline.run_on_evidence(
                    evidence=routed.evidence, extraction=routed.extraction
                )

            decision = enforce_group3_boundary(
                result.manifest, public_keys=keyring, allow_pass_with_human=False
            )
            scores = _score(pack.expected_gate, result.gate)
            # Value check on PASS
            if result.gate.value == "PASS" and result.manifest.fields:
                got = _digits(result.manifest.fields[0].value_fixed)
                exp = _digits(pack.ground_truth_agi)
                if exp and got and exp not in got and got not in exp:
                    value_mismatches += 1
                    scores["false_pass"] = True
                    scores["correct_pass"] = False

            bound = None
            # best-effort span id from first field provenance
            if result.manifest.fields and result.manifest.fields[0].provenance:
                # span id not on provenance; leave None
                bound = None
            report.results.append(
                LlmCaseResult(
                    case_id=pack.pack_id,
                    expected_gate=pack.expected_gate,
                    actual_gate=result.gate.value,
                    group3=decision.decision.value,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                    bound_span_id=bound,
                    error=pack.degradation,
                    **scores,
                )
            )
        except BudgetExceeded as e:
            report.aborted_budget = True
            report.notes.append(str(e))
            break
        except Exception as e:  # noqa: BLE001
            report.results.append(
                LlmCaseResult(
                    case_id=pack.pack_id,
                    expected_gate=pack.expected_gate,
                    actual_gate="ERROR",
                    group3=GateDecision.REJECT.value,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                    error=f"{type(e).__name__}: {e}",
                    false_refusal=pack.expected_gate.upper() == "PASS",
                )
            )

    report.usage = client.usage.to_dict()
    summary = report.summary_table()
    summary["value_mismatches"] = value_mismatches
    summary["critical_false_accept_rate"] = report.critical_false_accept_rate
    payload = {
        "summary": summary,
        "results": [r.to_dict() for r in report.results],
        "notes": report.notes,
        "corpus": str(corpus_dir),
    }
    (out_dir / "customer_llm.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    md = report.to_markdown().replace(
        "# LLM End-to-End Benchmark (B5)",
        "# Ugly-document + LLM End-to-End (Step 6)",
    )
    md += f"\n- value_mismatches: {value_mismatches}\n"
    (out_dir / "CUSTOMER_LLM_REPORT.md").write_text(md, encoding="utf-8")
    return payload
