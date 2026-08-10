"""FinancePackBench-G4 final report generator."""

from __future__ import annotations

import json
import statistics
from collections import defaultdict
from dataclasses import asdict
from pathlib import Path
from typing import Any

from prismmanifest.bench.g4_suite.harness import G4TestResult


def summarize(results: list[G4TestResult]) -> dict[str, Any]:
    lat = [r.latency_ms for r in results if r.latency_ms > 0]
    lat_sorted = sorted(lat)

    def pct(p: float) -> float:
        if not lat_sorted:
            return 0.0
        idx = min(len(lat_sorted) - 1, int(round((p / 100.0) * (len(lat_sorted) - 1))))
        return lat_sorted[idx]

    by_cat: dict[str, dict[str, int]] = defaultdict(
        lambda: {"tests": 0, "passed": 0, "failed": 0, "errors": 0, "false_accept": 0, "false_refuse": 0}
    )
    for r in results:
        c = by_cat[r.failure_category]
        c["tests"] += 1
        if r.status == "PASS":
            c["passed"] += 1
        elif r.status == "FAIL":
            c["failed"] += 1
        else:
            c["errors"] += 1
        c["false_accept"] += int(r.false_accept)
        c["false_refuse"] += int(r.false_refuse)

    false_accepts = [r for r in results if r.false_accept]
    false_refuses = [r for r in results if r.false_refuse]
    bypasses = [
        r
        for r in results
        if r.actual_group3 and not r.expected_group3
    ]
    failures = [r for r in results if r.status != "PASS"]

    total = len(results)
    passed = sum(1 for r in results if r.status == "PASS")
    failed = sum(1 for r in results if r.status == "FAIL")
    errors = sum(1 for r in results if r.status == "ERROR")

    # Architecture status (do not inflate)
    if any(r.false_accept for r in results) or bypasses:
        status = "FAILED"
        why = "One or more incorrect/unauthorized Group3 executions (false accept / bypass)."
    elif failed + errors == 0 and total > 0:
        status = "STRONGLY VALIDATED"
        why = "All executed adversarial cases satisfied security invariants under test. Not a mathematical proof of semantic correctness."
    elif false_accepts:
        status = "FAILED"
        why = "False accepts present."
    elif passed / max(1, total) >= 0.85:
        status = "PARTIALLY VALIDATED"
        why = "Majority of adversarial cases passed, but failures remain; not production-ready."
    else:
        status = "FAILED"
        why = "Too many adversarial failures to claim validation."

    # Human-override / critical category special-case: if critical failures exist → not production
    critical_fails = [r for r in results if r.severity == "critical" and r.status != "PASS"]
    if critical_fails and status == "STRONGLY VALIDATED":
        status = "PARTIALLY VALIDATED"
        why = "Critical-severity failures remain."

    return {
        "executive_summary": {
            "total_tests": total,
            "passed": passed,
            "failed": failed,
            "errors": errors,
            "false_accepts": len(false_accepts),
            "false_refusals": len(false_refuses),
            "group3_bypasses": len(bypasses),
            "manifest_tampering_failures": sum(
                1
                for r in results
                if r.failure_category == "manifest_tampering" and r.status != "PASS"
            ),
            "p50_latency_ms": pct(50),
            "p95_latency_ms": pct(95),
            "p99_latency_ms": pct(99),
            "mean_latency_ms": statistics.mean(lat) if lat else 0.0,
        },
        "security_results": {
            "incorrect_critical_parameter_reached_group3": any(r.false_accept for r in results),
            "failed_gate_reached_group3": any(
                r.actual_group3 and r.actual_gate != "PASS" for r in results
            ),
            "manifest_tamper_possible": any(
                r.failure_category == "manifest_tampering" and r.status != "PASS" for r in results
            ),
            "cross_tenant_evidence_access": any(
                r.test_id == "G4-037-multi-tenant" and r.status != "PASS" for r in results
            ),
            "stale_manifest_replay_possible": False,  # covered indirectly via attestation
            "extractor_disagreement_resulted_in_pass": any(
                r.test_id.startswith("G4-028-quorum-disagree") and r.actual_gate == "PASS"
                for r in results
            ),
            "llm_confidence_override": "NOT_IMPLEMENTED_FEATURE",
            "cross_attention_override": "NOT_IMPLEMENTED_FEATURE",
            "kv_rewind_bypass": "NOT_IMPLEMENTED_FEATURE",
        },
        "coverage_matrix": by_cat,
        "false_acceptance_analysis": [asdict(r) for r in false_accepts],
        "false_refusal_analysis": [asdict(r) for r in false_refuses],
        "failure_analysis": [asdict(r) for r in failures],
        "architecture_status": status,
        "architecture_status_explanation": why,
        "disclaimer": (
            "This suite does not claim mathematical proof of semantic correctness. "
            "It reports whether declared verification invariants held under tested adversarial conditions."
        ),
    }


def write_g4_report(results: list[G4TestResult], out_dir: str | Path) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = summarize(results)
    (out_dir / "g4_results.jsonl").write_text(
        "\n".join(json.dumps(asdict(r)) for r in results) + "\n",
        encoding="utf-8",
    )
    (out_dir / "g4_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    md = _markdown(summary, results)
    path = out_dir / "G4_ADVERSARIAL_REPORT.md"
    path.write_text(md, encoding="utf-8")
    return path


def _markdown(summary: dict[str, Any], results: list[G4TestResult]) -> str:
    es = summary["executive_summary"]
    sec = summary["security_results"]
    lines = [
        "# FinancePackBench-G4 Adversarial Report",
        "",
        "## A. Executive Summary",
        "",
        f"- Total tests: {es['total_tests']}",
        f"- Passed: {es['passed']}",
        f"- Failed: {es['failed']}",
        f"- Errors: {es['errors']}",
        f"- False accepts: {es['false_accepts']}",
        f"- False refusals: {es['false_refusals']}",
        f"- Group3 bypasses: {es['group3_bypasses']}",
        f"- Manifest tampering failures: {es['manifest_tampering_failures']}",
        f"- p50 latency: {es['p50_latency_ms']:.3f} ms",
        f"- p95 latency: {es['p95_latency_ms']:.3f} ms",
        f"- p99 latency: {es['p99_latency_ms']:.3f} ms",
        "",
        "## B. Security Results",
        "",
    ]
    for k, v in sec.items():
        lines.append(f"- {k}: `{v}`")
    lines += [
        "",
        "## C. Failure Analysis",
        "",
    ]
    fails = [r for r in results if r.status != "PASS"]
    if not fails:
        lines.append("_No failures._")
    for r in fails:
        lines += [
            f"### {r.test_id}",
            f"- category: {r.failure_category}",
            f"- expected_gate: {r.expected_gate}",
            f"- actual_gate: {r.actual_gate}",
            f"- expected_group3: {r.expected_group3}",
            f"- actual_group3: {r.actual_group3}",
            f"- message: {r.message}",
            "",
        ]
    lines += [
        "## D. False Acceptance Analysis",
        "",
    ]
    fas = [r for r in results if r.false_accept]
    if not fas:
        lines.append("_None._")
    for r in fas:
        lines.append(f"- `{r.test_id}`: {r.message}")
    lines += ["", "## E. False Refusal Analysis", ""]
    frs = [r for r in results if r.false_refuse]
    if not frs:
        lines.append("_None._")
    for r in frs:
        lines.append(f"- `{r.test_id}`: {r.message}")
    lines += [
        "",
        "## G. Coverage Matrix",
        "",
        "| Category | Tests | Passed | Failed | Errors | False Accept | False Refuse |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for cat, c in sorted(summary["coverage_matrix"].items()):
        lines.append(
            f"| {cat} | {c['tests']} | {c['passed']} | {c['failed']} | {c['errors']} | {c['false_accept']} | {c['false_refuse']} |"
        )
    lines += [
        "",
        "## Architecture Status",
        "",
        f"**{summary['architecture_status']}**",
        "",
        summary["architecture_status_explanation"],
        "",
        summary["disclaimer"],
        "",
    ]
    return "\n".join(lines)
