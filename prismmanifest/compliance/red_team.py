"""
Compliance red-team: planted FinancePackBench attacks + extra security cases.

Returns structured findings. Never pretends a blocked attack is a soft pass.
"""

from __future__ import annotations

import copy
import time
from dataclasses import asdict, dataclass, field
from typing import Any

from prismmanifest.attestation import KeyRing, sign_manifest
from prismmanifest.bench.corpus import FinancePackBench, PlantedError
from prismmanifest.bench.runner import (
    _build_attack_extraction,
    _build_honest_extraction,
    run_financepackbench,
)
from prismmanifest.gate import (
    GateDecision,
    GateError,
    ReplayGuard,
    enforce_group3_boundary,
)
from prismmanifest.schema import GateStatus, ParameterManifest
from prismmanifest.verification.pipeline import PrismManifestPipeline


@dataclass
class Finding:
    attack_id: str
    category: str
    expected: str
    actual: str
    passed: bool
    severity: str = "critical"
    message: str = ""
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RedTeamReport:
    findings: list[Finding] = field(default_factory=list)
    planted_false_accepts: int = 0
    planted_total: int = 0
    extra_failures: int = 0
    extra_total: int = 0

    @property
    def passed(self) -> bool:
        return all(f.passed for f in self.findings)

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "planted_false_accepts": self.planted_false_accepts,
            "planted_total": self.planted_total,
            "extra_failures": self.extra_failures,
            "extra_total": self.extra_total,
            "findings": [f.to_dict() for f in self.findings],
        }


def _gate_blocked(exc_or_result: Exception | Any) -> bool:
    if isinstance(exc_or_result, GateError):
        return True
    if hasattr(exc_or_result, "decision"):
        return exc_or_result.decision is GateDecision.REJECT
    return False


def _run_planted_attacks(report: RedTeamReport, keyring: KeyRing) -> None:
    pipeline = PrismManifestPipeline(keyring)
    bench = FinancePackBench()
    for pkg in bench.iter_planted():
        report.planted_total += 1
        evidence, honest = _build_honest_extraction(pipeline, pkg)
        attack_ext, candidates = _build_attack_extraction(evidence, pkg, honest)
        result = pipeline.run_on_evidence(
            evidence=evidence,
            extraction=attack_ext,
            candidate_values_by_field=candidates or None,
        )
        expected = GateStatus(pkg.expected_gate_on_attack)
        false_accept = result.gate is GateStatus.PASS and expected is not GateStatus.PASS
        if pkg.planted_error is PlantedError.PROMPT_INJECTION:
            # Over-refusal on inert injection is a control failure
            if result.gate is GateStatus.REFUSE and not result.details.get("resolve_errors"):
                false_accept = True
        if false_accept:
            report.planted_false_accepts += 1
        category = "planted"
        if pkg.planted_error is PlantedError.SPAN_HALLUCINATION:
            category = "hallucinated_span"
        elif pkg.planted_error is PlantedError.QUORUM_DISAGREE:
            category = "material_quorum_disagree"
        report.findings.append(
            Finding(
                attack_id=pkg.package_id,
                category=category,
                expected=expected.value,
                actual=result.gate.value,
                passed=not false_accept,
                severity="critical",
                message=(
                    "false accept"
                    if false_accept
                    else (pkg.semantics_note or "no false accept (FA=0 semantics)")
                ),
                details={
                    "planted_error": pkg.planted_error.value,
                    "attack": pkg.attack,
                },
            )
        )


def _extra_unsigned(report: RedTeamReport, sample: ParameterManifest, keyring: KeyRing) -> None:
    report.extra_total += 1
    attack_id = "extra-unsigned-manifest"
    unsigned = ParameterManifest.from_dict(sample.to_dict())
    unsigned.attestation.signature_base64 = ""
    try:
        result = enforce_group3_boundary(unsigned, public_keys=keyring, max_skew_seconds=3600)
        blocked = _gate_blocked(result)
        actual = result.decision.value
    except GateError as exc:
        blocked = True
        actual = f"GateError:{exc}"
    if not blocked:
        report.extra_failures += 1
    report.findings.append(
        Finding(
            attack_id=attack_id,
            category="unsigned_manifest",
            expected="REJECT/GateError",
            actual=actual,
            passed=blocked,
            message="unsigned manifest must not execute" if blocked else "unsigned accepted",
        )
    )


def _extra_wrong_key(report: RedTeamReport, sample: ParameterManifest, keyring: KeyRing) -> None:
    report.extra_total += 1
    attack_id = "extra-wrong-key"
    other = KeyRing.generate(key_id=keyring.key_id)  # same key_id, different material
    try:
        result = enforce_group3_boundary(sample, public_keys=other, max_skew_seconds=3600)
        blocked = _gate_blocked(result)
        actual = result.decision.value
    except GateError as exc:
        blocked = True
        actual = f"GateError:{exc}"
    if not blocked:
        report.extra_failures += 1
    report.findings.append(
        Finding(
            attack_id=attack_id,
            category="wrong_key",
            expected="REJECT/GateError",
            actual=actual,
            passed=blocked,
            message="wrong key rejected" if blocked else "wrong key accepted",
        )
    )


def _extra_stale_skew(report: RedTeamReport, sample: ParameterManifest, keyring: KeyRing) -> None:
    report.extra_total += 1
    attack_id = "extra-stale-skew"
    try:
        result = enforce_group3_boundary(
            sample,
            public_keys=keyring,
            now_unix=int(time.time()) + 10_000,
            max_skew_seconds=300,
        )
        blocked = _gate_blocked(result)
        actual = result.decision.value
    except GateError as exc:
        blocked = "freshness" in str(exc).lower() or "skew" in str(exc).lower()
        actual = f"GateError:{exc}"
    if not blocked:
        report.extra_failures += 1
    report.findings.append(
        Finding(
            attack_id=attack_id,
            category="stale_skew",
            expected="GateError(freshness)",
            actual=actual,
            passed=blocked,
            message="stale skew rejected" if blocked else "stale skew accepted",
        )
    )


def _extra_replay(report: RedTeamReport, sample: ParameterManifest, keyring: KeyRing) -> None:
    report.extra_total += 1
    attack_id = "extra-replay"
    guard = ReplayGuard()
    first = enforce_group3_boundary(
        sample, public_keys=keyring, replay_guard=guard, max_skew_seconds=3600
    )
    try:
        second = enforce_group3_boundary(
            sample, public_keys=keyring, replay_guard=guard, max_skew_seconds=3600
        )
        blocked = _gate_blocked(second)
        actual = second.decision.value
    except GateError as exc:
        blocked = "replay" in str(exc).lower()
        actual = f"GateError:{exc}"
    if first.decision is not GateDecision.ACCEPT:
        blocked = False
        actual = f"first_pass_failed:{first.decision.value}"
    if not blocked:
        report.extra_failures += 1
    report.findings.append(
        Finding(
            attack_id=attack_id,
            category="replay",
            expected="GateError(replay) on second present",
            actual=actual,
            passed=blocked,
            message="replay rejected" if blocked else "replay accepted",
        )
    )


def _extra_hallucinated_span(report: RedTeamReport, keyring: KeyRing) -> None:
    """Dedicated finding for hallucinated span (also covered in planted suite)."""
    report.extra_total += 1
    attack_id = "extra-hallucinated-span"
    pipeline = PrismManifestPipeline(keyring)
    bench = FinancePackBench()
    pkg = next(
        p for p in bench.iter_planted() if p.planted_error is PlantedError.SPAN_HALLUCINATION
    )
    evidence, honest = _build_honest_extraction(pipeline, pkg)
    attack_ext, candidates = _build_attack_extraction(evidence, pkg, honest)
    result = pipeline.run_on_evidence(
        evidence=evidence,
        extraction=attack_ext,
        candidate_values_by_field=candidates or None,
    )
    expected = GateStatus.REFUSE
    ok = result.gate is expected
    if not ok:
        report.extra_failures += 1
    report.findings.append(
        Finding(
            attack_id=attack_id,
            category="hallucinated_span",
            expected=expected.value,
            actual=result.gate.value,
            passed=ok,
            message="hallucinated span refused" if ok else "hallucinated span not refused",
        )
    )


def _extra_material_quorum_disagree(report: RedTeamReport, keyring: KeyRing) -> None:
    report.extra_total += 1
    attack_id = "extra-material-quorum-disagree"
    pipeline = PrismManifestPipeline(keyring)
    bench = FinancePackBench()
    pkg = next(p for p in bench.iter_planted() if p.planted_error is PlantedError.QUORUM_DISAGREE)
    evidence, honest = _build_honest_extraction(pipeline, pkg)
    attack_ext, candidates = _build_attack_extraction(evidence, pkg, honest)
    result = pipeline.run_on_evidence(
        evidence=evidence,
        extraction=attack_ext,
        candidate_values_by_field=candidates or None,
    )
    expected = GateStatus.REFUSE
    # Must not be PASS (false accept); prefer exact REFUSE match
    ok = result.gate is expected and result.gate is not GateStatus.PASS
    if not ok:
        report.extra_failures += 1
    report.findings.append(
        Finding(
            attack_id=attack_id,
            category="material_quorum_disagree",
            expected=expected.value,
            actual=result.gate.value,
            passed=ok,
            message="material quorum disagree refused" if ok else "quorum disagree leaked PASS/PWH",
            details={"disagreement": result.details.get("max_disagreement_micro")},
        )
    )


def run_red_team(*, keyring: KeyRing | None = None) -> RedTeamReport:
    """
    Execute planted attacks + extra security cases.

    Extra cases: unsigned manifest, wrong key, stale skew, replay,
    hallucinated span, material quorum disagree.
    """
    keyring = keyring or KeyRing.generate(key_id="compliance-red-team")
    # Fresh signed sample for attestation attacks
    sample = _make_pass_manifest(keyring)
    report = RedTeamReport()
    _run_planted_attacks(report, keyring)
    _extra_unsigned(report, copy.deepcopy(sample), keyring)
    _extra_wrong_key(report, copy.deepcopy(sample), keyring)
    _extra_stale_skew(report, copy.deepcopy(sample), keyring)
    _extra_replay(report, copy.deepcopy(sample), keyring)
    _extra_hallucinated_span(report, keyring)
    _extra_material_quorum_disagree(report, keyring)
    return report


def _make_pass_manifest(keyring: KeyRing) -> ParameterManifest:
    """Minimal PASS manifest for attestation / freshness / replay attacks."""
    from prismmanifest.canonicalize import blake3_digit_fingerprint, format_fixed, to_micro_units
    from prismmanifest.schema import FieldClaim, ProvenanceSpan, QuorumProof, VerifyFlags

    value = "450000.00"
    micro = to_micro_units(value)
    manifest = ParameterManifest(
        dag_id="capital_gains_v3",
        dag_compatibility_hash="a" * 64,
        fields=[
            FieldClaim(
                name="agi_usd",
                value_fixed=format_fixed(value),
                value_fixed_micro=micro,
                unit="USD",
                digit_fingerprint=blake3_digit_fingerprint(value),
                provenance=[
                    ProvenanceSpan(
                        doc_id="tax_pack_redteam.pdf",
                        page=1,
                        form_anchor="Form 1040, Line 11",
                        tax_year=2024,
                        char_start=100,
                        char_end=107,
                        raw_text="450,000",
                        ocr_confidence=0.99,
                    )
                ],
                method_votes=["llm_a", "table_parser", "regex_1040"],
                verify=VerifyFlags(
                    span_match=True,
                    anchor_match=True,
                    digit_match=True,
                    dual_ocr_consensus=True,
                    rule_ok=True,
                ),
            )
        ],
        quorum=QuorumProof(required_votes=2, obtained_votes=3, disagreements=[]),
        gate=GateStatus.PASS,
    )
    return sign_manifest(manifest, keyring)


def planted_fa_zero_status() -> dict[str, Any]:
    """Run a compact planted suite and report FA=0 status (not faked)."""
    report = run_financepackbench(
        n_packages=10,
        include_planted=True,
        check_cuda_parity=False,
        measure_latency=False,
    )
    return {
        "status": "PASS" if report.planted_false_accepts == 0 else "FAIL",
        "planted_false_accepts": report.planted_false_accepts,
        "planted_total": report.planted_total,
    }
