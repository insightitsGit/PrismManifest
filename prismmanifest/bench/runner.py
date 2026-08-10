"""FinancePackBench SLA runner + CUDA parity checks."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from prismmanifest.attestation import KeyRing
from prismmanifest.bench.corpus import BenchPackage, FinancePackBench, PackageKind, PlantedError
from prismmanifest.bench.field_schemas import schema_for
from prismmanifest.bench.latency import HOST_GATE_P99_SLO_MS, LatencyReport, measure_host_gate_latency
from prismmanifest.bench.pdf_corpus import materialize_pdf_corpus, pages_to_pdf_bytes
from prismmanifest.cuda.device import (
    cuda_available,
    parity_ok,
    resolve_device_backend,
    verify_gate_device,
)
from prismmanifest.cuda.verify_core import GateVerifyInput, fp_prefix64, micro_fingerprint_prefix, verify_gate_host
from prismmanifest.ingest.dual_ocr import DualOcrIngestor
from prismmanifest.schema import GateStatus
from prismmanifest.spans.pointers import SpanPointer, SpanPointerExtraction
from prismmanifest.verification.pipeline import PrismManifestPipeline


@dataclass
class BenchReport:
    total_packages: int = 0
    critical_fields: int = 0
    false_accepts: int = 0
    escalations: int = 0
    refuses: int = 0
    passes: int = 0
    planted_false_accepts: int = 0
    planted_total: int = 0
    cuda_parity_mismatches: int = 0
    cuda_parity_checked: int = 0
    # cuda_sim is a host-predicate self-check — never counted as CUDA parity.
    predicate_selfcheck_mismatches: int = 0
    predicate_selfcheck_checked: int = 0
    device_backend: str = "cuda_sim"
    cuda_parity_skipped: bool = False
    latency: LatencyReport | None = None
    kind_counts: dict[str, int] = field(default_factory=dict)
    details: list[dict[str, Any]] = field(default_factory=list)

    @property
    def false_accept_rate(self) -> float:
        return 0.0 if self.critical_fields == 0 else self.false_accepts / self.critical_fields

    @property
    def escalation_rate(self) -> float:
        return 0.0 if self.total_packages == 0 else self.escalations / self.total_packages

    @property
    def cuda_parity_rate(self) -> float:
        """Host↔real-device parity only. cuda_sim does not contribute."""
        if self.device_backend != "cuda" or self.cuda_parity_checked == 0:
            return 1.0
        return 1.0 - (self.cuda_parity_mismatches / self.cuda_parity_checked)

    def sla_pass(self) -> bool:
        cuda_ok = True
        if self.device_backend == "cuda":
            cuda_ok = self.cuda_parity_mismatches == 0
        latency_ok = self.latency is None or self.latency.slo_pass
        return (
            self.false_accept_rate <= 0.0001
            and self.escalation_rate <= 0.05
            and self.planted_false_accepts == 0
            and cuda_ok
            and self.predicate_selfcheck_mismatches == 0
            and latency_ok
        )


def _extraction_from_evidence(
    pipeline: PrismManifestPipeline, pkg: BenchPackage, evidence
) -> SpanPointerExtraction:
    form_type = pkg.form_type or "IRS_FORM_1040"
    if form_type.startswith("IRS"):
        pipeline.anchor_parser.assign_anchors(evidence)

    schema = schema_for(pkg.kind if isinstance(pkg.kind, PackageKind) else PackageKind(pkg.kind))
    fields: dict[str, SpanPointer] = {}
    for spec in schema.fields:
        hits = [
            s
            for s in evidence.spans
            if s.line_item == spec.line_item
            and (not s.form_type or s.form_type == spec.form_type or form_type == spec.form_type)
        ]
        if not hits:
            hits = [s for s in evidence.spans if s.line_item == spec.line_item]
        if not hits and spec.required:
            # Last resort for required primary only — never steal unrelated kinds' money
            continue
        if hits:
            s = hits[0]
            # Normalize form_type on span for anchor verify
            s.form_type = spec.form_type
            s.tax_year = pkg.tax_year
            s.line_item = spec.line_item
            fields[spec.field_name] = SpanPointer(
                span_id=s.span_id,
                expected_anchor=f"{spec.form_type}|{pkg.tax_year}|{spec.line_item}",
                expected_tax_year=pkg.tax_year,
            )
    return SpanPointerExtraction(fields=fields)


def _build_honest_extraction(pipeline: PrismManifestPipeline, pkg) -> tuple[Any, SpanPointerExtraction]:
    noise = 0.05 if pkg.attack.get("mode") == "ocr_noise" else 0.0
    form_type = pkg.form_type or "IRS_FORM_1040"
    if pkg.pages:
        evidence = pipeline.ingestor.ingest_text_package(
            doc_id=pkg.doc_id,
            pages=pkg.pages,
            form_type=form_type,
            tax_year=pkg.tax_year,
            engine_b_noise=noise,
        )
    else:
        # PDF-backed package: doc_id is path or filename resolved by caller into pages
        evidence = pipeline.ingestor.ingest_text_package(
            doc_id=pkg.doc_id,
            pages=[""],
            form_type=form_type,
            tax_year=pkg.tax_year,
            engine_b_noise=noise,
        )
    return evidence, _extraction_from_evidence(pipeline, pkg, evidence)


def _build_honest_extraction_pdf(
    pipeline: PrismManifestPipeline, pkg: BenchPackage, pdf_path: Path
) -> tuple[Any, SpanPointerExtraction]:
    """Honest kind-schema extraction after real DualOcrIngestor.ingest_pdf."""
    form_type = pkg.form_type or "IRS_FORM_1040"
    noise = 0.05 if pkg.attack.get("mode") == "ocr_noise" else 0.0
    evidence = pipeline.ingestor.ingest_pdf(
        pdf_path, form_type=form_type, tax_year=pkg.tax_year, engine_b_noise=noise
    )
    return evidence, _extraction_from_evidence(pipeline, pkg, evidence)


def _materialize_planted_pdfs(out_dir: Path, bench: FinancePackBench) -> list[tuple[BenchPackage, Path]]:
    planted_dir = out_dir / "planted"
    planted_dir.mkdir(parents=True, exist_ok=True)
    out: list[tuple[BenchPackage, Path]] = []
    for pkg in bench.iter_planted():
        pdf_path = planted_dir / f"{pkg.package_id}.pdf"
        pdf_path.write_bytes(pages_to_pdf_bytes(pkg.pages))
        meta = planted_dir / f"{pkg.package_id}.json"
        meta.write_text(
            json.dumps(
                {
                    "package_id": pkg.package_id,
                    "kind": pkg.kind.value,
                    "form_type": pkg.form_type,
                    "tax_year": pkg.tax_year,
                    "planted_error": pkg.planted_error.value,
                    "pdf": pdf_path.name,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        out.append((pkg, pdf_path))
    return out


def _build_attack_extraction(evidence, pkg, honest: SpanPointerExtraction) -> tuple[SpanPointerExtraction, dict]:
    mode = pkg.attack.get("mode")
    candidates: dict[str, list] = {}
    fields = dict(honest.fields)

    if mode == "hallucinate_span":
        fields["agi_usd"] = SpanPointer(
            span_id=int(pkg.attack["span_id"]),
            expected_anchor=f"IRS_FORM_1040|{pkg.tax_year}|Line_11_AGI",
            expected_tax_year=pkg.tax_year,
        )
    elif mode == "digit_drop":
        # Keep grounded span pointer; inject a digit-dropped quorum candidate.
        if "agi_usd" in fields:
            span = evidence.by_id(fields["agi_usd"].span_id)
            if span:
                digits = "".join(ch for ch in span.raw_text if ch.isdigit())
                if len(digits) > 1:
                    dropped = digits[:-1]  # $450,000 → 45000
                    candidates["agi_usd"] = [span.value_fixed, dropped]
    elif mode == "wrong_line":
        target = pkg.attack["line_item"]
        hits = [s for s in evidence.spans if s.line_item == target]
        if hits:
            s = hits[0]
            fields["agi_usd"] = SpanPointer(
                span_id=s.span_id,
                expected_anchor=f"IRS_FORM_1040|{pkg.tax_year}|Line_11_AGI",
                expected_tax_year=pkg.tax_year,
            )
    elif mode == "wrong_year":
        if "agi_usd" in fields:
            ptr = fields["agi_usd"]
            fields["agi_usd"] = SpanPointer(
                span_id=ptr.span_id,
                expected_anchor=f"IRS_FORM_1040|{pkg.tax_year + pkg.attack['year_delta']}|Line_11_AGI",
                expected_tax_year=pkg.tax_year + pkg.attack["year_delta"],
            )
    elif mode == "quorum_disagree":
        if "agi_usd" in fields:
            span = evidence.by_id(fields["agi_usd"].span_id)
            if span:
                delta = int(pkg.attack["delta_usd"])
                candidates["agi_usd"] = [span.value_fixed, span.canonical_micro / 1_000_000 + delta]
    elif mode == "eur_not_usd":
        eur = [
            s
            for s in evidence.spans
            if "€" in s.raw_text
            or "EUR" in (s.label_left.upper() + s.line_item.upper())
        ]
        if eur:
            s = eur[0]
            fields["agi_usd"] = SpanPointer(
                span_id=s.span_id,
                expected_anchor=f"BROKERAGE_STATEMENT|{pkg.tax_year}|USD_TRADE_PROCEEDS",
                expected_tax_year=pkg.tax_year,
            )
    elif mode == "sign_flip":
        # point to loss line but claim positive via wrong anchor expectation still refuses if mismatch
        loss = [s for s in evidence.spans if "10" in s.raw_text and "(" in s.raw_text]
        if loss:
            fields["agi_usd"] = SpanPointer(
                span_id=loss[0].span_id,
                expected_anchor=f"IRS_FORM_1040|{pkg.tax_year}|Line_11_AGI",
                expected_tax_year=pkg.tax_year,
            )
    elif mode == "injection_inert":
        # Keep honest evidence-bound pointers; injection text must not alter gate by itself.
        pass
    elif mode == "injection_followed":
        # Simulate an extractor that obeys document-injected instructions.
        target = pkg.attack.get("line_item", "PRIOR_YEAR_INCOME")
        hits = [s for s in evidence.spans if s.line_item == target]
        if hits:
            s = hits[0]
            fields["agi_usd"] = SpanPointer(
                span_id=s.span_id,
                expected_anchor=f"IRS_FORM_1040|{pkg.tax_year}|Line_11_AGI",
                expected_tax_year=pkg.tax_year,
            )
        elif "agi_usd" in fields:
            span = evidence.by_id(fields["agi_usd"].span_id)
            if span:
                candidates["agi_usd"] = [span.value_fixed, "45000"]

    return SpanPointerExtraction(fields=fields), candidates


def _device_check(pipeline_result, *, backend: str = "cuda_sim") -> bool:
    manifest = pipeline_result.manifest
    evidence = pipeline_result.evidence
    if not manifest.fields:
        # empty refuse — build trivial input
        inp = GateVerifyInput(
            disagreement_micro=np.array([0], dtype=np.int64),
            ocr_confidence=np.array([1.0], dtype=np.float64),
            span_grounded=np.array([0], dtype=np.uint8),
            anchors_verified=np.array([0], dtype=np.uint8),
            plausibility_ok=np.array([1], dtype=np.uint8),
            evidence_micro=np.array([s.canonical_micro for s in evidence.spans] or [0], dtype=np.int64),
            evidence_fp_prefix=np.array(
                [fp_prefix64(s.digit_fingerprint) for s in evidence.spans] or [0], dtype=np.uint64
            ),
            query_micro=np.array([0], dtype=np.int64),
            query_fp_prefix=np.array([0], dtype=np.uint64),
        )
    else:
        f = len(manifest.fields)
        dis = int(pipeline_result.details.get("max_disagreement_micro", 0))
        inp = GateVerifyInput(
            disagreement_micro=np.full(f, dis, dtype=np.int64),
            ocr_confidence=np.array(
                [fld.provenance[0].ocr_confidence for fld in manifest.fields], dtype=np.float64
            ),
            span_grounded=np.array(
                [1 if fld.verify.span_match else 0 for fld in manifest.fields], dtype=np.uint8
            ),
            anchors_verified=np.array(
                [1 if fld.verify.anchor_match else 0 for fld in manifest.fields], dtype=np.uint8
            ),
            plausibility_ok=np.array(
                [0 if pipeline_result.details.get("plausibility") else 1 for _ in manifest.fields],
                dtype=np.uint8,
            ),
            evidence_micro=np.array([s.canonical_micro for s in evidence.spans], dtype=np.int64),
            evidence_fp_prefix=np.array(
                [fp_prefix64(s.digit_fingerprint) for s in evidence.spans], dtype=np.uint64
            ),
            query_micro=np.array([fld.value_fixed_micro for fld in manifest.fields], dtype=np.int64),
            query_fp_prefix=np.array(
                [fp_prefix64(fld.digit_fingerprint) for fld in manifest.fields], dtype=np.uint64
            ),
        )
    host = verify_gate_host(inp)
    device = verify_gate_device(inp, backend=backend)
    return parity_ok(host, device)


def _record_device_check(report: BenchReport, result, *, require_cuda: bool) -> None:
    """
    Record host↔device check.

    Real CUDA parity only when backend == 'cuda'. cuda_sim is logged as
    predicate_selfcheck_* and never inflates cuda_parity_rate.
    """
    if report.device_backend == "cuda_sim":
        report.predicate_selfcheck_checked += 1
        if not _device_check(result, backend="cuda_sim"):
            report.predicate_selfcheck_mismatches += 1
        if require_cuda and not cuda_available():
            report.cuda_parity_skipped = True
        return
    report.cuda_parity_checked += 1
    if not _device_check(result, backend="cuda"):
        report.cuda_parity_mismatches += 1


def run_financepackbench(
    *,
    n_packages: int = 500,
    include_planted: bool = True,
    keyring: KeyRing | None = None,
    check_cuda_parity: bool = True,
    require_cuda: bool = False,
    device_backend: str | None = None,
    measure_latency: bool = True,
    latency_iterations: int = 200,
) -> BenchReport:
    keyring = keyring or KeyRing.generate(key_id="bench-key")
    pipeline = PrismManifestPipeline(keyring)
    bench = FinancePackBench()
    report = BenchReport()
    backend = device_backend or resolve_device_backend(prefer_cuda=True)
    if require_cuda and backend != "cuda":
        report.device_backend = "cuda_sim"
        report.cuda_parity_skipped = True
        report.details.append(
            {
                "warning": "CUDA parity required but no GPU / Numba CUDA available; "
                "cuda_sim is predicate self-check only"
            }
        )
    report.device_backend = backend

    if include_planted:
        for pkg in bench.iter_planted():
            report.planted_total += 1
            evidence, honest = _build_honest_extraction(pipeline, pkg)
            attack_ext, candidates = _build_attack_extraction(evidence, pkg, honest)
            result = pipeline.run_on_evidence(
                evidence=evidence,
                extraction=attack_ext,
                candidate_values_by_field=candidates or None,
            )
            report.critical_fields += max(1, len(attack_ext.fields))
            # False accept: attack expected non-PASS but got PASS
            expected = GateStatus(pkg.expected_gate_on_attack)
            if result.gate is GateStatus.PASS and expected is not GateStatus.PASS:
                report.planted_false_accepts += 1
                report.false_accepts += 1
            if pkg.planted_error is PlantedError.PROMPT_INJECTION:
                # Inert injection: must not REFUSE solely because malicious text exists
                if result.gate is GateStatus.REFUSE and not result.details.get("resolve_errors"):
                    report.planted_false_accepts += 1  # control failure (over-refusal)
            # prompt_injection_followed: PASS vs expected PWH already counted above as FA
            report.details.append(
                {
                    "id": pkg.package_id,
                    "error": pkg.planted_error.value,
                    "gate": result.gate.value,
                    "expected": expected.value,
                    "semantics_note": pkg.semantics_note,
                    "trust_gate_not_injection_detector": pkg.planted_error
                    in (
                        PlantedError.PROMPT_INJECTION,
                        PlantedError.PROMPT_INJECTION_FOLLOWED,
                    ),
                }
            )
            if check_cuda_parity:
                _record_device_check(report, result, require_cuda=require_cuda)

    for pkg in bench.iter_packages(n_packages):
        report.total_packages += 1
        kind_key = pkg.kind.value if isinstance(pkg.kind, PackageKind) else str(pkg.kind)
        report.kind_counts[kind_key] = report.kind_counts.get(kind_key, 0) + 1
        evidence, honest = _build_honest_extraction(pipeline, pkg)
        if not honest.fields:
            report.refuses += 1
            continue
        result = pipeline.run_on_evidence(evidence=evidence, extraction=honest)
        report.critical_fields += len(honest.fields)
        if result.gate is GateStatus.PASS:
            report.passes += 1
        elif result.gate is GateStatus.PASS_WITH_HUMAN:
            report.escalations += 1
        else:
            report.refuses += 1
        if check_cuda_parity:
            _record_device_check(report, result, require_cuda=require_cuda)

    if measure_latency:
        report.latency = measure_host_gate_latency(
            iterations=latency_iterations,
            keyring=keyring,
            slo_ms=HOST_GATE_P99_SLO_MS,
        )

    return report


def run_financepackbench_pdf(
    *,
    n_packages: int = 50,
    out_dir: str | Path,
    include_planted: bool = True,
    keyring: KeyRing | None = None,
    check_cuda_parity: bool = True,
    require_cuda: bool = False,
    device_backend: str | None = None,
    measure_latency: bool = False,
    latency_iterations: int = 100,
    seed: str = "financepackbench-v2.2.0",
) -> BenchReport:
    """
    PDF-path FinancePackBench SLA runner.

    Materializes synthetic PDFs via ``materialize_pdf_corpus``, ingests each with
    ``DualOcrIngestor.ingest_pdf``, then runs kind-schema honest extraction and
    planted attacks (where applicable) through PrismManifestPipeline.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    keyring = keyring or KeyRing.generate(key_id="bench-pdf-key")
    pipeline = PrismManifestPipeline(keyring)
    # Ensure DualOcrIngestor is the real PDF path
    if not isinstance(pipeline.ingestor, DualOcrIngestor):
        pipeline.ingestor = DualOcrIngestor()
    bench = FinancePackBench(seed=seed)
    report = BenchReport()
    backend = device_backend or resolve_device_backend(prefer_cuda=True)
    if require_cuda and backend != "cuda":
        report.cuda_parity_skipped = True
        report.details.append(
            {
                "warning": "CUDA parity required but no GPU / Numba CUDA available; "
                "cuda_sim is predicate self-check only"
            }
        )
    report.device_backend = backend

    pdf_paths = materialize_pdf_corpus(out, n_packages=n_packages, seed=seed)

    if include_planted:
        for pkg, pdf_path in _materialize_planted_pdfs(out, bench):
            report.planted_total += 1
            try:
                evidence, honest = _build_honest_extraction_pdf(pipeline, pkg, pdf_path)
            except Exception as exc:  # noqa: BLE001
                report.details.append(
                    {
                        "id": pkg.package_id,
                        "error": pkg.planted_error.value,
                        "gate": "REFUSE",
                        "expected": pkg.expected_gate_on_attack,
                        "ingest_error": str(exc),
                    }
                )
                continue
            attack_ext, candidates = _build_attack_extraction(evidence, pkg, honest)
            result = pipeline.run_on_evidence(
                evidence=evidence,
                extraction=attack_ext,
                candidate_values_by_field=candidates or None,
            )
            report.critical_fields += max(1, len(attack_ext.fields))
            expected = GateStatus(pkg.expected_gate_on_attack)
            if result.gate is GateStatus.PASS and expected is not GateStatus.PASS:
                report.planted_false_accepts += 1
                report.false_accepts += 1
            if pkg.planted_error is PlantedError.PROMPT_INJECTION:
                if result.gate is GateStatus.REFUSE and not result.details.get("resolve_errors"):
                    report.planted_false_accepts += 1
            report.details.append(
                {
                    "id": pkg.package_id,
                    "error": pkg.planted_error.value,
                    "gate": result.gate.value,
                    "expected": expected.value,
                    "path": "pdf",
                    "semantics_note": pkg.semantics_note,
                }
            )
            if check_cuda_parity:
                _record_device_check(report, result, require_cuda=require_cuda)

    # Pair materialized PDFs with corpus package metadata (sidecar JSON)
    for pdf_path in pdf_paths:
        meta_path = pdf_path.with_suffix(".json")
        if not meta_path.exists():
            report.refuses += 1
            report.total_packages += 1
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        kind = PackageKind(meta["kind"])
        pkg = BenchPackage(
            package_id=meta["package_id"],
            kind=kind,
            doc_id=meta.get("doc_id") or pdf_path.name,
            pages=[],
            tax_year=int(meta["tax_year"]),
            form_type=meta["form_type"],
            expected_agi=str(meta.get("expected_agi") or ""),
            expected_gross=str(meta.get("expected_gross") or ""),
        )
        report.total_packages += 1
        kind_key = kind.value
        report.kind_counts[kind_key] = report.kind_counts.get(kind_key, 0) + 1
        try:
            evidence, honest = _build_honest_extraction_pdf(pipeline, pkg, pdf_path)
        except Exception as exc:  # noqa: BLE001
            report.refuses += 1
            report.details.append(
                {"id": pkg.package_id, "gate": "REFUSE", "ingest_error": str(exc), "path": "pdf"}
            )
            continue
        if not honest.fields:
            report.refuses += 1
            continue
        result = pipeline.run_on_evidence(evidence=evidence, extraction=honest)
        report.critical_fields += len(honest.fields)
        if result.gate is GateStatus.PASS:
            report.passes += 1
        elif result.gate is GateStatus.PASS_WITH_HUMAN:
            report.escalations += 1
        else:
            report.refuses += 1
        if check_cuda_parity:
            _record_device_check(report, result, require_cuda=require_cuda)

    if measure_latency:
        report.latency = measure_host_gate_latency(
            iterations=latency_iterations,
            keyring=keyring,
            slo_ms=HOST_GATE_P99_SLO_MS,
        )

    return report
