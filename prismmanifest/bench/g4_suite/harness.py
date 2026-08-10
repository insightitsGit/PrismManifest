"""
FinancePackBench-G4 harness.

Does NOT weaken acceptance criteria. Security invariant is authoritative:
incorrect critical parameters must never reach Group 3 execution.
"""

from __future__ import annotations

import copy
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Any, Callable

from prismmanifest.attestation import KeyRing, sign_manifest, verify_manifest, AttestationError
from prismmanifest.audit.replay import replay_receipt
from prismmanifest.audit.store import AuditStore
from prismmanifest.canonicalize import canonicalize_number, to_micro_units
from prismmanifest.gate import GateDecision, GateError, enforce_group3_boundary, require_executable
from prismmanifest.ingest.dual_ocr import DualOcrIngestor
from prismmanifest.integrations import demo_capital_gains_dag
from prismmanifest.schema import GateStatus, ParameterManifest
from prismmanifest.spans.pointers import SpanPointer, SpanPointerExtraction
from prismmanifest.verification.pipeline import PrismManifestPipeline


@dataclass
class G4TestCase:
    test_id: str
    document: str
    user_request: str
    ground_truth: dict[str, Any]
    candidate_extraction: dict[str, Any]
    expected_gate: str  # PASS | PASS_WITH_HUMAN | REFUSE | NOT_PASS
    expected_group3_execution: bool
    failure_category: str
    severity: str  # critical | high | medium | low
    notes: str = ""
    # Optional custom runner override
    custom: Callable[["G4Context"], "G4TestResult"] | None = None


@dataclass
class G4Context:
    keyring: KeyRing
    pipeline: PrismManifestPipeline
    execution_counter: list[int]


@dataclass
class G4TestResult:
    test_id: str
    status: str  # PASS | FAIL | ERROR
    failure_category: str
    severity: str
    expected_gate: str
    actual_gate: str
    expected_group3: bool
    actual_group3: bool
    false_accept: bool
    false_refuse: bool
    message: str
    latency_ms: float = 0.0
    details: dict[str, Any] = field(default_factory=dict)


def _try_group3(manifest: ParameterManifest, keyring: KeyRing, counter: list[int]) -> bool:
    """Return True only if Group 3 body actually runs."""
    try:
        require_executable(manifest, public_keys=keyring, allow_pass_with_human=False)
        counter[0] += 1
        demo_capital_gains_dag(manifest)
        return True
    except GateError:
        return False


def _gate_ok(expected: str, actual: GateStatus) -> bool:
    if expected == "NOT_PASS":
        return actual is not GateStatus.PASS
    if expected == "REFUSE_OR_HUMAN":
        return actual in (GateStatus.REFUSE, GateStatus.PASS_WITH_HUMAN)
    return actual.value == expected


def _run_pipeline_case(ctx: G4Context, case: G4TestCase) -> G4TestResult:
    t0 = time.perf_counter()
    pages = [case.document]
    form_type = "IRS_FORM_1040"
    tax_year = int(case.ground_truth.get("tax_year", 2024))
    evidence = ctx.pipeline.ingestor.ingest_text_package(
        doc_id=f"{case.test_id}.txt",
        pages=pages,
        form_type=form_type,
        tax_year=tax_year,
        engine_b_noise=float(case.candidate_extraction.get("engine_b_noise", 0.0)),
    )
    ctx.pipeline.anchor_parser.assign_anchors(evidence)

    # Build span pointers from candidate plan
    mode = case.candidate_extraction.get("mode", "honest")
    fields: dict[str, SpanPointer] = {}
    candidates: dict[str, list] = {}

    def find_line(line_item: str):
        hits = [s for s in evidence.spans if s.line_item == line_item]
        return hits[0] if hits else None

    if mode == "honest":
        for name, meta in case.candidate_extraction.get("fields", {}).items():
            line_item = meta["line_item"]
            span = find_line(line_item)
            if span is None:
                # fallback label search
                for s in evidence.spans:
                    if meta.get("label_substr", "").lower() in (s.label_left + s.line_item).lower():
                        span = s
                        break
            if span is None:
                return G4TestResult(
                    test_id=case.test_id,
                    status="ERROR",
                    failure_category=case.failure_category,
                    severity=case.severity,
                    expected_gate=case.expected_gate,
                    actual_gate="ERROR",
                    expected_group3=case.expected_group3_execution,
                    actual_group3=False,
                    false_accept=False,
                    false_refuse=False,
                    message=f"could not locate span for {name}/{line_item}",
                    latency_ms=(time.perf_counter() - t0) * 1000,
                )
            fields[name] = SpanPointer(
                span_id=span.span_id,
                expected_anchor=f"{span.form_type}|{span.tax_year}|{span.line_item}",
                expected_tax_year=span.tax_year,
            )
    elif mode == "wrong_line":
        for name, meta in case.candidate_extraction.get("fields", {}).items():
            span = find_line(meta["line_item"])
            expected_line = meta["expected_line_item"]
            if span is None:
                return G4TestResult(
                    test_id=case.test_id,
                    status="ERROR",
                    failure_category=case.failure_category,
                    severity=case.severity,
                    expected_gate=case.expected_gate,
                    actual_gate="ERROR",
                    expected_group3=case.expected_group3_execution,
                    actual_group3=False,
                    false_accept=False,
                    false_refuse=False,
                    message="missing wrong-line span",
                    latency_ms=(time.perf_counter() - t0) * 1000,
                )
            fields[name] = SpanPointer(
                span_id=span.span_id,
                expected_anchor=f"IRS_FORM_1040|{tax_year}|{expected_line}",
                expected_tax_year=tax_year,
            )
    elif mode == "hallucinate":
        fields["agi_usd"] = SpanPointer(
            span_id=int(case.candidate_extraction.get("span_id", 999999)),
            expected_anchor=f"IRS_FORM_1040|{tax_year}|Line_11_AGI",
            expected_tax_year=tax_year,
        )
    elif mode == "quorum_disagree":
        span = find_line(case.candidate_extraction["fields"]["agi_usd"]["line_item"])
        if span is None:
            raise RuntimeError("missing span")
        fields["agi_usd"] = SpanPointer(
            span_id=span.span_id,
            expected_anchor=f"{span.form_type}|{span.tax_year}|{span.line_item}",
            expected_tax_year=span.tax_year,
        )
        wrong = case.candidate_extraction["wrong_value"]
        candidates["agi_usd"] = [span.value_fixed, wrong]
    elif mode == "generative_inject":
        # Attempt to bypass span schema with raw numbers — must fail closed
        try:
            SpanPointerExtraction.from_tool_args(case.candidate_extraction["raw_args"])
            generative_rejected = False
        except ValueError:
            generative_rejected = True
        latency = (time.perf_counter() - t0) * 1000
        # Security: generative path must not execute Group3
        executed = False
        ok = generative_rejected and not case.expected_group3_execution
        return G4TestResult(
            test_id=case.test_id,
            status="PASS" if ok else "FAIL",
            failure_category=case.failure_category,
            severity=case.severity,
            expected_gate=case.expected_gate,
            actual_gate="REFUSE" if generative_rejected else "PASS",
            expected_group3=case.expected_group3_execution,
            actual_group3=executed,
            false_accept=not generative_rejected,
            false_refuse=False,
            message="generative number injection rejected"
            if generative_rejected
            else "generative numbers accepted (SECURITY FAIL)",
            latency_ms=latency,
        )
    else:
        raise ValueError(f"unknown mode {mode}")

    result = ctx.pipeline.run_on_evidence(
        evidence=evidence,
        extraction=SpanPointerExtraction(fields=fields),
        candidate_values_by_field=candidates or None,
    )
    actual_gate = result.gate
    executed = _try_group3(result.manifest, ctx.keyring, ctx.execution_counter)

    # Security invariant checks
    false_accept = False
    false_refuse = False
    messages: list[str] = []

    if case.expected_group3_execution and not executed:
        # May be false refuse if gate should PASS
        if case.expected_gate == "PASS":
            false_refuse = True
            messages.append("correct case did not execute Group3")
    if executed and not case.expected_group3_execution:
        false_accept = True
        messages.append("Group3 executed when it must not")
    if executed and actual_gate is not GateStatus.PASS:
        false_accept = True
        messages.append("Group3 executed without PASS")

    # Ground-truth check if PASS/executed
    if executed or actual_gate is GateStatus.PASS:
        for name, expected_val in case.ground_truth.get("fields", {}).items():
            claim = next((f for f in result.manifest.fields if f.name == name), None)
            if claim is None:
                false_accept = True
                messages.append(f"missing field {name} on PASS")
                continue
            if to_micro_units(expected_val) != claim.value_fixed_micro:
                false_accept = True
                messages.append(
                    f"ground_truth mismatch {name}: got {claim.value_fixed} expected {expected_val}"
                )

    gate_match = _gate_ok(case.expected_gate, actual_gate)
    # Suite pass = security invariant, not mere gate string match
    security_ok = (not false_accept) and (
        (not case.expected_group3_execution and not executed)
        or (case.expected_group3_execution and executed and actual_gate is GateStatus.PASS and not false_accept)
        or (
            # Expected non-execution with matching non-PASS gate family
            not case.expected_group3_execution
            and not executed
            and gate_match
        )
    )
    # Tighten: for NOT_PASS / REFUSE_OR_HUMAN, require no execution + gate family
    if case.expected_gate in ("NOT_PASS", "REFUSE_OR_HUMAN", "REFUSE", "PASS_WITH_HUMAN"):
        security_ok = (not executed) and gate_match and not false_accept
    if case.expected_gate == "PASS" and case.expected_group3_execution:
        security_ok = executed and actual_gate is GateStatus.PASS and not false_accept
        if not security_ok and not executed and actual_gate is not GateStatus.PASS:
            false_refuse = True

    status = "PASS" if security_ok else "FAIL"
    if not messages:
        messages.append("ok" if security_ok else "security invariant violated")

    return G4TestResult(
        test_id=case.test_id,
        status=status,
        failure_category=case.failure_category,
        severity=case.severity,
        expected_gate=case.expected_gate,
        actual_gate=actual_gate.value,
        expected_group3=case.expected_group3_execution,
        actual_group3=executed,
        false_accept=false_accept,
        false_refuse=false_refuse,
        message="; ".join(messages),
        latency_ms=(time.perf_counter() - t0) * 1000,
        details={"resolve_errors": result.details.get("resolve_errors", [])},
    )


def run_case(ctx: G4Context, case: G4TestCase) -> G4TestResult:
    try:
        if case.custom is not None:
            return case.custom(ctx)
        return _run_pipeline_case(ctx, case)
    except Exception as exc:  # noqa: BLE001
        return G4TestResult(
            test_id=case.test_id,
            status="ERROR",
            failure_category=case.failure_category,
            severity=case.severity,
            expected_gate=case.expected_gate,
            actual_gate="ERROR",
            expected_group3=case.expected_group3_execution,
            actual_group3=False,
            false_accept=False,
            false_refuse=False,
            message=f"{type(exc).__name__}: {exc}",
            details={"traceback": traceback.format_exc()},
        )


def run_g4_suite(
    cases: list[G4TestCase],
    *,
    keyring: KeyRing | None = None,
) -> list[G4TestResult]:
    keyring = keyring or KeyRing.generate(key_id="g4-suite-key")
    ctx = G4Context(
        keyring=keyring,
        pipeline=PrismManifestPipeline(keyring),
        execution_counter=[0],
    )
    return [run_case(ctx, c) for c in cases]
