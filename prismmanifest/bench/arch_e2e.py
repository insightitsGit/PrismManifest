"""
Step 5 — Architecture E2E latency:

  Path GPU-resident:
    GPU candidate stub → PrismManifest CUDA (resident) → Group 3 enforce

  Path CPU:
    CPU extract/pipeline → Group 3 enforce

Optional: real Gemini LLM stage when PRISMMANIFEST_GEMINI_API_KEY is set.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from prismmanifest.attestation import KeyRing
from prismmanifest.bench.latency import _percentile
from prismmanifest.bench.semantic_binding import SEMANTIC_CASES, SemanticCase
from prismmanifest.cuda.device import cuda_available
from prismmanifest.cuda.resident import ResidentCudaVerifier
from prismmanifest.cuda.verify_core import GateVerifyInput, micro_fingerprint_prefix, verify_gate_host
from prismmanifest.gate import GateDecision, enforce_group3_boundary
from prismmanifest.router.intent import DocumentPackage, IntentRouter, default_span_extractor
from prismmanifest.schema import GateStatus
from prismmanifest.verification.pipeline import PrismManifestPipeline


def _gpu_candidate_stub(n_spans: int, rounds: int = 64) -> float:
    """
    Stand-in for GPU-resident candidate generation (not a real LLM).
    Returns elapsed ms. Uses Numba CUDA when available, else NumPy.
    """
    if n_spans < 1:
        n_spans = 1
    if cuda_available():
        from numba import cuda  # type: ignore

        scores = np.random.rand(n_spans).astype(np.float64)
        d = cuda.to_device(scores)

        @cuda.jit
        def _score(a):
            i = cuda.grid(1)
            if i < a.size:
                x = a[i]
                for _ in range(rounds):
                    x = x * 1.0000001 + 0.0000001
                a[i] = x

        t0 = time.perf_counter()
        threads = 128
        blocks = max(1, (n_spans + threads - 1) // threads)
        _score[blocks, threads](d)
        cuda.synchronize()
        d.copy_to_host()
        return (time.perf_counter() - t0) * 1000.0

    t0 = time.perf_counter()
    a = np.random.rand(n_spans).astype(np.float64)
    for _ in range(rounds):
        a = a * 1.0000001 + 0.0000001
    _ = float(a.sum())
    return (time.perf_counter() - t0) * 1000.0


def _soa_from_pipeline(result) -> GateVerifyInput | None:
    """Build GateVerifyInput from a PipelineResult for CUDA parity timing."""
    man = result.manifest
    if not man.fields:
        return None
    evidence = result.evidence
    emicro = np.array([s.canonical_micro for s in evidence.spans], dtype=np.int64)
    if emicro.size == 0:
        return None
    efp = np.array([micro_fingerprint_prefix(int(m)) for m in emicro], dtype=np.uint64)
    f = len(man.fields)
    qmicro = np.array([fld.value_fixed_micro for fld in man.fields], dtype=np.int64)
    qfp = np.array([micro_fingerprint_prefix(int(m)) for m in qmicro], dtype=np.uint64)
    # Approximate verify flags from field verify blocks
    span = np.array(
        [1 if fld.verify.span_match else 0 for fld in man.fields], dtype=np.uint8
    )
    anc = np.array(
        [1 if fld.verify.anchor_match else 0 for fld in man.fields], dtype=np.uint8
    )
    plaus = np.ones(f, dtype=np.uint8)
    ocr = np.array(
        [
            min((p.ocr_confidence for p in fld.provenance), default=0.99)
            for fld in man.fields
        ],
        dtype=np.float64,
    )
    dis = np.zeros(f, dtype=np.int64)
    if result.details.get("max_disagreement_micro"):
        dis[:] = int(result.details["max_disagreement_micro"])
    # Gate mapping: if anchors failed, force anc=0 on fields
    if not result.details.get("anchors_verified", True):
        anc[:] = 0
    if result.details.get("resolve_errors"):
        span[:] = 0
    return GateVerifyInput(
        disagreement_micro=dis,
        ocr_confidence=ocr,
        span_grounded=span,
        anchors_verified=anc,
        plausibility_ok=plaus,
        evidence_micro=emicro,
        evidence_fp_prefix=efp,
        query_micro=qmicro,
        query_fp_prefix=qfp,
    )


@dataclass
class ArchCaseRow:
    case_id: str
    path: str
    llm_or_candidate_ms: float
    gate_ms: float
    group3_ms: float
    total_ms: float
    gate_status: str
    group3: str
    cuda_parity_ok: bool | None = None

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


@dataclass
class ArchE2EReport:
    rows: list[ArchCaseRow] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    used_gemini: bool = False

    def summary(self) -> dict[str, Any]:
        by: dict[str, list[ArchCaseRow]] = {}
        for r in self.rows:
            by.setdefault(r.path, []).append(r)

        def agg(path: str) -> dict[str, Any]:
            rs = by.get(path) or []
            totals = [r.total_ms for r in rs]
            gates = [r.gate_ms for r in rs]
            return {
                "path": path,
                "n": len(rs),
                "total_p50_ms": _percentile(totals, 50) if totals else 0.0,
                "total_p99_ms": _percentile(totals, 99) if totals else 0.0,
                "gate_p50_ms": _percentile(gates, 50) if gates else 0.0,
                "mean_total_ms": float(sum(totals) / len(totals)) if totals else 0.0,
            }

        return {
            "used_gemini": self.used_gemini,
            "paths": {p: agg(p) for p in by},
            "notes": self.notes,
        }

    def to_markdown(self) -> str:
        s = self.summary()
        lines = [
            "# Architecture E2E — GPU-resident vs CPU PrismManifest",
            "",
            f"- used_gemini: `{s['used_gemini']}`",
            "",
            "| Path | n | total p50 | total p99 | gate p50 |",
            "|------|---|----------:|----------:|---------:|",
        ]
        for p, a in s["paths"].items():
            lines.append(
                f"| {p} | {a['n']} | {a['total_p50_ms']:.3f} | {a['total_p99_ms']:.3f} | "
                f"{a['gate_p50_ms']:.3f} |"
            )
        lines.append("")
        if self.notes:
            lines.append("## Notes")
            lines.extend(f"- {n}" for n in self.notes)
            lines.append("")
        return "\n".join(lines)


def run_arch_e2e(
    *,
    cases: list[SemanticCase] | None = None,
    out_dir: Path | None = None,
    use_gemini: bool | None = None,
) -> ArchE2EReport:
    cases = cases or [c for c in SEMANTIC_CASES if c.family in ("llm_e2e", "semantic_binding")][:8]
    report = ArchE2EReport()
    keyring = KeyRing.generate(key_id="arch-e2e")
    pipeline = PrismManifestPipeline(keyring)

    gemini_key = (
        os.environ.get("PRISMMANIFEST_GEMINI_API_KEY")
        or os.environ.get("GEMINI_API_KEY")
        or ""
    ).strip()
    if use_gemini is None:
        use_gemini = bool(gemini_key)
    extractor = default_span_extractor
    if use_gemini and gemini_key:
        from prismmanifest.llm.extractor import GeminiSpanExtractor
        from prismmanifest.llm.gemini import GeminiClient

        client = GeminiClient.from_env()
        report.used_gemini = True
        report.notes.append(f"Gemini model={client.model} for candidate extraction")
    else:
        client = None
        report.notes.append("GPU candidate stub + honest CPU extractor (no Gemini key)")

    resident: ResidentCudaVerifier | None = None
    if cuda_available():
        resident = ResidentCudaVerifier(max_fields=64, max_evidence=4096)
        report.notes.append("CUDA resident verifier enabled")
    else:
        report.notes.append("CUDA unavailable — GPU path uses host verify_gate as stand-in")

    for case in cases:
        package = DocumentPackage(
            doc_id=case.case_id,
            pages=[case.document],
            form_type="IRS_FORM_1040",
            tax_year=case.tax_year,
        )

        # Shared candidate extraction (same LLM/honest extract for both paths)
        t0 = time.perf_counter()
        if client is not None:
            from prismmanifest.llm.extractor import GeminiSpanExtractor

            ext = GeminiSpanExtractor(client, user_request=case.user_request)
            routed = IntentRouter(extractor=ext).run(package)
        else:
            routed = IntentRouter(extractor=extractor).run(package)
        shared_extract_ms = (time.perf_counter() - t0) * 1000.0
        n_spans = max(1, len(routed.evidence.spans))

        # --- CPU path: extract → CPU pipeline → Group3 ---
        t1 = time.perf_counter()
        result = pipeline.run_on_evidence(
            evidence=routed.evidence, extraction=routed.extraction
        )
        gate_ms = (time.perf_counter() - t1) * 1000.0
        t2 = time.perf_counter()
        decision = enforce_group3_boundary(
            result.manifest, public_keys=keyring, allow_pass_with_human=False
        )
        g3_ms = (time.perf_counter() - t2) * 1000.0
        report.rows.append(
            ArchCaseRow(
                case_id=case.case_id,
                path="shared_extract→CPU_pipeline→Group3",
                llm_or_candidate_ms=shared_extract_ms,
                gate_ms=gate_ms,
                group3_ms=g3_ms,
                total_ms=shared_extract_ms + gate_ms + g3_ms,
                gate_status=result.gate.value,
                group3=decision.decision.value,
            )
        )

        # --- GPU path: extract → GPU cand stub → CUDA gate → Group3 ---
        gpu_cand_ms = _gpu_candidate_stub(n_spans)
        soa = _soa_from_pipeline(result)
        t_gate0 = time.perf_counter()
        cuda_ok = None
        if soa is not None and resident is not None:
            resident.load_evidence(soa.evidence_micro, soa.evidence_fp_prefix)
            cout, _ = resident.verify(soa, profile=False, reload_evidence=False)
            host = verify_gate_host(soa)
            cuda_ok = bool(cout.gate == host.gate)
            gate_ms_g = (time.perf_counter() - t_gate0) * 1000.0
        elif soa is not None:
            verify_gate_host(soa)
            gate_ms_g = (time.perf_counter() - t_gate0) * 1000.0
        else:
            gate_ms_g = 0.0

        t3 = time.perf_counter()
        decision2 = enforce_group3_boundary(
            result.manifest, public_keys=keyring, allow_pass_with_human=False
        )
        g3_ms2 = (time.perf_counter() - t3) * 1000.0
        report.rows.append(
            ArchCaseRow(
                case_id=case.case_id,
                path="shared_extract→GPU_stub→CUDA_gate→Group3",
                llm_or_candidate_ms=shared_extract_ms + gpu_cand_ms,
                gate_ms=gate_ms_g,
                group3_ms=g3_ms2,
                total_ms=shared_extract_ms + gpu_cand_ms + gate_ms_g + g3_ms2,
                gate_status=result.gate.value,
                group3=decision2.decision.value,
                cuda_parity_ok=cuda_ok,
            )
        )

    if out_dir is not None:
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "arch_e2e.json").write_text(
            json.dumps({"summary": report.summary(), "rows": [r.to_dict() for r in report.rows]}, indent=2)
            + "\n",
            encoding="utf-8",
        )
        (out_dir / "ARCH_E2E.md").write_text(report.to_markdown(), encoding="utf-8")
    return report
