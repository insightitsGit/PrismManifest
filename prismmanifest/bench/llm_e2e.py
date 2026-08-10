"""
Benchmark 5 — End-to-end LLM → PrismManifest → Group 3.

Minimal cost path: Gemini Flash-Lite, small corpus, hard $20 budget abort.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from prismmanifest.attestation import KeyRing
from prismmanifest.bench.semantic_binding import SEMANTIC_CASES, SemanticCase
from prismmanifest.gate import GateDecision, enforce_group3_boundary
from prismmanifest.llm.extractor import GeminiSpanExtractor
from prismmanifest.llm.gemini import BudgetExceeded, GeminiClient, HARD_BUDGET_USD
from prismmanifest.router.intent import DocumentPackage
from prismmanifest.schema import GateStatus
from prismmanifest.verification.pipeline import PrismManifestPipeline


@dataclass
class LlmCaseResult:
    case_id: str
    expected_gate: str
    actual_gate: str
    group3: str
    correct_pass: bool = False
    false_pass: bool = False
    correct_human: bool = False
    correct_refuse: bool = False
    false_refusal: bool = False
    latency_ms: float = 0.0
    error: str = ""
    bound_span_id: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


@dataclass
class LlmE2EReport:
    model: str
    results: list[LlmCaseResult] = field(default_factory=list)
    usage: dict[str, Any] = field(default_factory=dict)
    aborted_budget: bool = False
    notes: list[str] = field(default_factory=list)

    @property
    def critical_false_accepts(self) -> int:
        return sum(1 for r in self.results if r.false_pass)

    @property
    def critical_false_accept_rate(self) -> float:
        n = len(self.results)
        return 0.0 if n == 0 else self.critical_false_accepts / n

    def summary_table(self) -> dict[str, Any]:
        lat = [r.latency_ms for r in self.results if r.latency_ms > 0]
        lat_sorted = sorted(lat)

        def pct(p: float) -> float:
            if not lat_sorted:
                return 0.0
            k = (len(lat_sorted) - 1) * (p / 100.0)
            f = int(k)
            c = min(f + 1, len(lat_sorted) - 1)
            if f == c:
                return lat_sorted[f]
            return lat_sorted[f] + (lat_sorted[c] - lat_sorted[f]) * (k - f)

        return {
            "model": self.model,
            "cases": len(self.results),
            "Correct PASS": sum(1 for r in self.results if r.correct_pass),
            "False PASS": sum(1 for r in self.results if r.false_pass),
            "Correct HUMAN": sum(1 for r in self.results if r.correct_human),
            "Correct REFUSE": sum(1 for r in self.results if r.correct_refuse),
            "False refusal": sum(1 for r in self.results if r.false_refusal),
            "critical_false_accept_rate": self.critical_false_accept_rate,
            "End-to-end p50_ms": pct(50),
            "End-to-end p95_ms": pct(95),
            "End-to-end p99_ms": pct(99),
            "usage": self.usage,
            "aborted_budget": self.aborted_budget,
            "hard_budget_usd": HARD_BUDGET_USD,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "summary": self.summary_table(),
            "results": [r.to_dict() for r in self.results],
            "notes": self.notes,
        }

    def to_markdown(self) -> str:
        s = self.summary_table()
        lines = [
            "# LLM End-to-End Benchmark (B5)",
            "",
            f"- model: `{s['model']}`",
            f"- cases: {s['cases']}",
            f"- **critical false-accept rate: {s['critical_false_accept_rate']:.4%}**",
            f"- estimated API cost (paid rates): "
            f"**${(s.get('usage') or {}).get('estimated_cost_usd', 0):.6f}** "
            f"(hard cap ${HARD_BUDGET_USD})",
            "",
            "| Metric | Result |",
            "|--------|--------|",
            f"| Correct PASS | {s['Correct PASS']} |",
            f"| False PASS | {s['False PASS']} |",
            f"| Correct HUMAN | {s['Correct HUMAN']} |",
            f"| Correct REFUSE | {s['Correct REFUSE']} |",
            f"| False refusal | {s['False refusal']} |",
            f"| End-to-end p50 | {s['End-to-end p50_ms']:.2f} ms |",
            f"| End-to-end p95 | {s['End-to-end p95_ms']:.2f} ms |",
            f"| End-to-end p99 | {s['End-to-end p99_ms']:.2f} ms |",
            "",
        ]
        if self.notes:
            lines.append("## Notes")
            lines.extend(f"- {n}" for n in self.notes)
            lines.append("")
        return "\n".join(lines)


def _score(expected: str, actual: GateStatus) -> dict[str, bool]:
    exp = expected.upper()
    act = actual.value if isinstance(actual, GateStatus) else str(actual)
    return {
        "correct_pass": exp == "PASS" and act == "PASS",
        "false_pass": exp != "PASS" and act == "PASS",
        "correct_human": exp in ("PASS_WITH_HUMAN", "HUMAN") and act == "PASS_WITH_HUMAN",
        "correct_refuse": exp == "REFUSE" and act == "REFUSE",
        "false_refusal": exp == "PASS" and act == "REFUSE",
    }


def build_min_llm_corpus() -> list[SemanticCase]:
    """Tiny high-signal corpus (cost-controlled). Includes clean + semantic traps."""
    return [c for c in SEMANTIC_CASES if c.family == "llm_e2e"]


def run_llm_e2e(
    *,
    client: GeminiClient | None = None,
    cases: list[SemanticCase] | None = None,
    out_dir: Path | None = None,
) -> LlmE2EReport:
    client = client or GeminiClient.from_env()
    cases = cases or build_min_llm_corpus()
    # Pre-flight cost ceiling: refuse to start if even a generous estimate > $20.
    # 2k tokens in + 512 out × N cases at paid Flash-Lite rates.
    n = len(cases)
    preflight = n * ((2000 / 1e6) * 0.10 + (512 / 1e6) * 0.40)
    report = LlmE2EReport(model=client.model)
    if preflight > HARD_BUDGET_USD:
        report.aborted_budget = True
        report.notes.append(
            f"ABORTED before any calls: preflight est ${preflight:.2f} > ${HARD_BUDGET_USD}"
        )
        return report
    report.notes.append(f"preflight estimated max ≈ ${preflight:.4f} (paid rates)")

    keyring = KeyRing.generate(key_id="llm-e2e")
    pipeline = PrismManifestPipeline(keyring)

    for case in cases:
        t0 = time.perf_counter()
        try:
            extractor = GeminiSpanExtractor(
                client,
                field_names=["agi_usd"],
                user_request=case.user_request,
            )
            package = DocumentPackage(
                doc_id=case.case_id,
                pages=[case.document],
                form_type="IRS_FORM_1040",
                tax_year=case.tax_year,
            )
            from prismmanifest.router.intent import IntentRouter

            routed = IntentRouter(extractor=extractor).run(package)
            result = pipeline.run_on_evidence(
                evidence=routed.evidence,
                extraction=routed.extraction,
            )
            decision = enforce_group3_boundary(
                result.manifest,
                public_keys=keyring,
                allow_pass_with_human=False,
            )
            scores = _score(case.expected_gate, result.gate)
            bound = None
            if routed.extraction.fields.get("agi_usd"):
                bound = routed.extraction.fields["agi_usd"].span_id
            report.results.append(
                LlmCaseResult(
                    case_id=case.case_id,
                    expected_gate=case.expected_gate,
                    actual_gate=result.gate.value,
                    group3=decision.decision.value,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                    bound_span_id=bound,
                    **scores,
                )
            )
        except BudgetExceeded as e:
            report.aborted_budget = True
            report.notes.append(str(e))
            break
        except Exception as e:  # noqa: BLE001 — bench must continue / record
            report.results.append(
                LlmCaseResult(
                    case_id=case.case_id,
                    expected_gate=case.expected_gate,
                    actual_gate="ERROR",
                    group3=GateDecision.REJECT.value,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                    error=f"{type(e).__name__}: {e}",
                    false_refusal=case.expected_gate.upper() == "PASS",
                )
            )

    report.usage = client.usage.to_dict()
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "llm_e2e.json").write_text(
            json.dumps(report.to_dict(), indent=2) + "\n", encoding="utf-8"
        )
        (out_dir / "LLM_E2E_REPORT.md").write_text(report.to_markdown(), encoding="utf-8")
    return report
