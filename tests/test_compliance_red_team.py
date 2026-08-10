"""Security/compliance red-team pack — real checks, no stubbed PASS."""

from __future__ import annotations

from pathlib import Path

from prismmanifest.compliance.red_team import run_red_team
from prismmanifest.compliance.signoff import generate_signoff, write_compliance_pack
from prismmanifest.cuda.parity_report import run_parity_proof


def test_red_team_blocks_security_cases():
    report = run_red_team()
    assert report.planted_total >= 11
    assert report.planted_false_accepts == 0
    by_cat = {}
    for f in report.findings:
        by_cat.setdefault(f.category, []).append(f)

    for cat in (
        "unsigned_manifest",
        "wrong_key",
        "stale_skew",
        "replay",
        "hallucinated_span",
        "material_quorum_disagree",
    ):
        assert cat in by_cat, f"missing red-team category {cat}"
        assert all(x.passed for x in by_cat[cat]), f"{cat} findings failed: {by_cat[cat]}"

    assert report.passed
    assert report.extra_failures == 0


def test_parity_proof_skip_or_pass_never_fake():
    proof = run_parity_proof()
    assert proof["status"] in ("PASS", "SKIP", "FAIL")
    assert "cuda_available" in proof
    assert "backend" in proof
    assert "checked" in proof
    assert "mismatches" in proof
    if not proof["cuda_available"]:
        assert proof["status"] == "SKIP"
        assert "not available" in proof["message"].lower() or "SKIP" in proof["message"]
        assert proof["checked"] == 0
    else:
        assert proof["backend"] == "cuda"
        assert proof["status"] in ("PASS", "FAIL")
        assert proof["checked"] > 0


def test_compliance_signoff_writes_artifacts(tmp_path: Path):
    summary = write_compliance_pack(tmp_path)
    assert (tmp_path / "COMPLIANCE_SIGNOFF.md").exists()
    assert (tmp_path / "red_team_findings.json").exists()
    assert (tmp_path / "signoff_summary.json").exists()
    md = (tmp_path / "COMPLIANCE_SIGNOFF.md").read_text(encoding="utf-8")
    for label in (
        "Attestation",
        "Freshness",
        "Replay",
        "Planted false-accept",
        "latency SLO",
        "C++ gate binary",
        "Azure Key Vault",
        "CUDA",
    ):
        assert label.lower() in md.lower() or label in md

    ids = {i["id"] for i in summary["items"]}
    for required in (
        "attestation",
        "stale_skew",
        "replay",
        "planted_fa_zero",
        "latency_slo",
        "cpp_gate_binary",
        "azure_kv",
        "cuda",
    ):
        assert required in ids

    # Environment-bound gates may SKIP; security gates must not FAIL
    by_id = {i["id"]: i for i in summary["items"]}
    assert by_id["attestation"]["status"] == "PASS"
    assert by_id["stale_skew"]["status"] == "PASS"
    assert by_id["replay"]["status"] == "PASS"
    assert by_id["planted_fa_zero"]["status"] == "PASS"
    assert by_id["latency_slo"]["status"] == "PASS"
    assert by_id["cuda"]["status"] in ("PASS", "SKIP", "FAIL")
    if by_id["cuda"]["status"] == "SKIP":
        assert "not" in by_id["cuda"]["evidence"].lower() or "SKIP" in by_id["cuda"]["evidence"]


def test_generate_signoff_structure():
    summary = generate_signoff()
    assert "counts" in summary
    assert summary["counts"]["fail"] == 0 or not summary["signoff_ready"]
    assert summary["red_team_passed"] is True
