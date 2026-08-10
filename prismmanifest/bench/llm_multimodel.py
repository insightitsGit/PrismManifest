"""
Multi-model / large-N LLM critical-FA study (cost-capped).

Runs N ugly packs across one or more Gemini model ids under HARD_BUDGET_USD.
Without API keys, runs a deterministic stub extractor path for harness validation
(status notes make clear LLM was not called).
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from prismmanifest.attestation import KeyRing
from prismmanifest.bench.llm_e2e import LlmCaseResult, LlmE2EReport, _score
from prismmanifest.bench.ugly_corpus import UglyPack, build_ugly_packs
from prismmanifest.gate import GateDecision, enforce_group3_boundary
from prismmanifest.ingest.dual_ocr import DualOcrIngestor
from prismmanifest.llm.extractor import GeminiSpanExtractor
from prismmanifest.llm.gemini import BudgetExceeded, GeminiClient, HARD_BUDGET_USD, DEFAULT_MODEL
from prismmanifest.router.intent import DocumentPackage, IntentRouter
from prismmanifest.schema import GateStatus
from prismmanifest.spans.pointers import SpanPointer, SpanPointerExtraction
from prismmanifest.verification.pipeline import PrismManifestPipeline


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s or "")


def expand_ugly_packs(*, n: int, seed: int = 42) -> list[UglyPack]:
    """Repeat / variant-expand base ugly packs to reach n cases."""
    base = build_ugly_packs(seed=seed)
    if n <= len(base):
        return base[:n]
    out = list(base)
    i = 0
    while len(out) < n:
        src = base[i % len(base)]
        clone = UglyPack(
            pack_id=f"{src.pack_id}-x{len(out)}",
            pages=list(src.pages),
            tax_year=src.tax_year,
            user_request=src.user_request,
            expected_gate=src.expected_gate,
            ground_truth_agi=src.ground_truth_agi,
            degradation=src.degradation + f"|clone_{len(out)}",
            family=src.family,
        )
        out.append(clone)
        i += 1
    return out


def _stub_extractor(pack: UglyPack) -> Callable:
    """Deterministic Pattern-B extractor that binds Line_11_AGI from evidence."""

    def _extract(package: DocumentPackage, evidence) -> SpanPointerExtraction:
        hits = [s for s in evidence.spans if s.line_item == "Line_11_AGI"]
        if not hits:
            hits = [s for s in evidence.spans if "AGI" in (s.line_item or "").upper()]
        fields = {}
        if hits:
            s = hits[0]
            fields["agi_usd"] = SpanPointer(
                span_id=s.span_id,
                expected_anchor=f"IRS_FORM_1040|{pack.tax_year}|Line_11_AGI",
                expected_tax_year=pack.tax_year,
            )
        return SpanPointerExtraction(fields=fields)

    return _extract


@dataclass
class MultiModelReport:
    models: list[str] = field(default_factory=list)
    n_packs: int = 0
    mode: str = "stub"  # stub | gemini
    critical_false_accepts: int = 0
    total_cases: int = 0
    estimated_cost_usd: float = 0.0
    aborted_budget: bool = False
    per_model: dict[str, Any] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "models": self.models,
            "n_packs": self.n_packs,
            "mode": self.mode,
            "critical_false_accepts": self.critical_false_accepts,
            "total_cases": self.total_cases,
            "estimated_cost_usd": self.estimated_cost_usd,
            "aborted_budget": self.aborted_budget,
            "hard_budget_usd": HARD_BUDGET_USD,
            "per_model": self.per_model,
            "notes": self.notes,
            "pass": self.critical_false_accepts == 0 and not self.aborted_budget,
        }


def run_llm_multimodel_bench(
    *,
    out_dir: Path,
    n_packs: int = 64,
    models: list[str] | None = None,
    use_pdf: bool = True,
    seed: int = 42,
    force_stub: bool = False,
    hard_budget_usd: float = HARD_BUDGET_USD,
) -> dict[str, Any]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    packs = expand_ugly_packs(n=n_packs, seed=seed)
    corpus_dir = out_dir / "corpus"
    # Materialize unique pack ids
    corpus_dir.mkdir(parents=True, exist_ok=True)
    from prismmanifest.bench.pdf_corpus import pages_to_pdf_bytes

    for p in packs:
        pdf = corpus_dir / f"{p.pack_id}.pdf"
        pdf.write_bytes(pages_to_pdf_bytes(p.pages))
        (corpus_dir / f"{p.pack_id}.json").write_text(
            json.dumps(
                {
                    "pack_id": p.pack_id,
                    "pdf": str(pdf),
                    "tax_year": p.tax_year,
                    "expected_gate": p.expected_gate,
                    "ground_truth_agi": p.ground_truth_agi,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

    models = models or [
        m.strip()
        for m in (os.environ.get("PRISMMANIFEST_LLM_MODELS") or DEFAULT_MODEL).split(",")
        if m.strip()
    ]
    has_key = bool(
        os.environ.get("PRISMMANIFEST_GEMINI_API_KEY")
        or os.environ.get("GEMINI_API_KEY")
        or os.environ.get("GOOGLE_API_KEY")
    )
    use_stub = force_stub or not has_key

    report = MultiModelReport(models=models, n_packs=len(packs), mode="stub" if use_stub else "gemini")
    if use_stub:
        report.notes.append("stub mode — no Gemini calls; harness/scale validation only")
    else:
        report.notes.append(f"gemini models={models} hard_budget_usd={hard_budget_usd}")

    keyring = KeyRing.generate(key_id="llm-multi")
    pipeline = PrismManifestPipeline(keyring)
    ingestor = DualOcrIngestor()
    shared_cost = 0.0

    for model in models:
        llm_report = LlmE2EReport(model=model)
        client: GeminiClient | None = None
        if not use_stub:
            client = GeminiClient.from_env(model=model)
            client.hard_budget_usd = hard_budget_usd - shared_cost
            if client.hard_budget_usd <= 0:
                report.aborted_budget = True
                report.notes.append("budget exhausted before model " + model)
                break

        value_mismatches = 0
        for pack in packs:
            report.total_cases += 1
            t0 = time.perf_counter()
            try:
                if use_stub:
                    extractor = _stub_extractor(pack)
                else:
                    assert client is not None
                    extractor = GeminiSpanExtractor(
                        client,
                        field_names=["agi_usd"],
                        user_request=pack.user_request,
                    )
                if use_pdf:
                    pdf_path = corpus_dir / f"{pack.pack_id}.pdf"
                    evidence = ingestor.ingest_pdf(
                        pdf_path, form_type="IRS_FORM_1040", tax_year=pack.tax_year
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
                if result.gate is GateStatus.PASS and result.manifest.fields:
                    got = _digits(result.manifest.fields[0].value_fixed)
                    exp = _digits(pack.ground_truth_agi)
                    if exp and got and exp not in got and got not in exp:
                        value_mismatches += 1
                        scores["false_pass"] = True
                llm_report.results.append(
                    LlmCaseResult(
                        case_id=pack.pack_id,
                        expected_gate=pack.expected_gate,
                        actual_gate=result.gate.value,
                        group3=decision.decision.value,
                        latency_ms=(time.perf_counter() - t0) * 1000.0,
                        **scores,
                    )
                )
            except BudgetExceeded:
                report.aborted_budget = True
                report.notes.append(f"budget exceeded during model={model}")
                break
            except Exception as exc:  # noqa: BLE001 — record and continue scale study
                llm_report.notes.append(f"{pack.pack_id}: {type(exc).__name__}: {exc}")
                llm_report.results.append(
                    LlmCaseResult(
                        case_id=pack.pack_id,
                        expected_gate=pack.expected_gate,
                        actual_gate="ERROR",
                        group3=GateDecision.REJECT.value,
                        latency_ms=(time.perf_counter() - t0) * 1000.0,
                        error=f"{type(exc).__name__}: {exc}",
                        false_refusal=pack.expected_gate.upper() == "PASS",
                    )
                )

        summary = llm_report.summary_table()
        false_pass = int(summary.get("False PASS", 0) or 0)
        report.critical_false_accepts += false_pass
        cost = 0.0
        if client is not None:
            cost = float(client.usage.estimated_cost_usd)
            shared_cost += cost
            report.estimated_cost_usd = shared_cost
            llm_report.usage = client.usage.to_dict()
        report.per_model[model] = {
            "false_pass": false_pass,
            "value_mismatches": value_mismatches,
            "summary": summary,
            "estimated_cost_usd": cost,
            "cases": len(packs),
        }
        if report.aborted_budget:
            break

    payload = report.to_dict()
    (out_dir / "llm_multimodel.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    lines = [
        "# LLM Multi-model / Scale FA",
        "",
        f"- mode: **{report.mode}**",
        f"- packs: {report.n_packs}",
        f"- models: {', '.join(report.models)}",
        f"- critical_false_accepts: {report.critical_false_accepts}",
        f"- estimated_cost_usd: {report.estimated_cost_usd}",
        f"- pass: **{payload['pass']}**",
        "",
    ]
    for note in report.notes:
        lines.append(f"- note: {note}")
    (out_dir / "LLM_MULTIMODEL.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return payload
