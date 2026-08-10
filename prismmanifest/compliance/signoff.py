"""Generate COMPLIANCE_SIGNOFF.md checklist (pass / fail / skip — never faked)."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from prismmanifest.bench.latency import HOST_GATE_P99_SLO_MS, measure_host_gate_latency
from prismmanifest.compliance.red_team import RedTeamReport, planted_fa_zero_status, run_red_team
from prismmanifest.cuda.device import cuda_available
from prismmanifest.cuda.parity_report import run_parity_proof

Status = Literal["PASS", "FAIL", "SKIP"]


@dataclass
class CheckItem:
    id: str
    title: str
    status: Status
    evidence: str
    command: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "status": self.status,
            "evidence": self.evidence,
            "command": self.command,
        }


def _find_cpp_gate_binary() -> Path | None:
    env = os.environ.get("PRISMMANIFEST_GATE_ENFORCE")
    if env and Path(env).exists():
        return Path(env)
    root = Path(__file__).resolve().parents[2]
    cpp = root / "cpp" / "gate"
    candidates = [
        cpp / "build" / "prismmanifest_gate_enforce.exe",
        cpp / "build" / "prismmanifest_gate_enforce",
        cpp / "build" / "Release" / "prismmanifest_gate_enforce.exe",
        cpp / "build" / "Debug" / "prismmanifest_gate_enforce.exe",
    ]
    for c in candidates:
        if c.exists():
            return c
    return None


def _azure_kv_configured() -> tuple[Status, str]:
    key_id = os.environ.get("PRISMMANIFEST_AZURE_KEY_ID") or os.environ.get("PRISMMANIFEST_KMS_KEY_ID")
    mode = (os.environ.get("PRISMMANIFEST_KMS_MODE") or "").lower()
    if key_id and ("vault.azure.net" in key_id or mode == "azure"):
        return "PASS", f"Azure KV key configured: {key_id[:48]}…"
    if key_id and mode == "azure":
        return "PASS", f"PRISMMANIFEST_KMS_MODE=azure with key id set"
    return (
        "SKIP",
        "Azure Key Vault not configured (set PRISMMANIFEST_AZURE_KEY_ID / PRISMMANIFEST_KMS_MODE=azure)",
    )


def _attestation_freshness_replay_status(red: RedTeamReport) -> dict[str, CheckItem]:
    by_cat = {f.category: f for f in red.findings}
    items: dict[str, CheckItem] = {}
    for cat, title, cmd in (
        ("unsigned_manifest", "Attestation (unsigned / wrong-key blocked)", "prismmanifest-gate compliance"),
        ("stale_skew", "Freshness (stale skew rejected)", "prismmanifest-gate compliance"),
        ("replay", "Replay (second present rejected)", "prismmanifest-gate compliance"),
    ):
        # unsigned_manifest covers attestation; also require wrong_key
        f = by_cat.get(cat)
        if cat == "unsigned_manifest":
            wrong = by_cat.get("wrong_key")
            ok = bool(f and f.passed and wrong and wrong.passed)
            evidence = (
                f"unsigned={f.passed if f else False}; wrong_key={wrong.passed if wrong else False}"
            )
            status: Status = "PASS" if ok else "FAIL"
        else:
            ok = bool(f and f.passed)
            evidence = f.actual if f else "missing finding"
            status = "PASS" if ok else "FAIL"
        items[cat if cat != "unsigned_manifest" else "attestation"] = CheckItem(
            id=cat if cat != "unsigned_manifest" else "attestation",
            title=title,
            status=status,
            evidence=evidence,
            command=cmd,
        )
    return items


def generate_signoff(*, red: RedTeamReport | None = None) -> dict[str, Any]:
    """
    Build structured sign-off checklist for production proof.

    Checklist: attestation, freshness, replay, planted FA=0, latency SLO,
    C++ gate binary present, Azure KV configured, CUDA.
    """
    red = red or run_red_team()
    items: list[CheckItem] = []

    sec = _attestation_freshness_replay_status(red)
    items.append(sec["attestation"])
    items.append(sec["stale_skew"])
    items.append(sec["replay"])

    fa = planted_fa_zero_status()
    # Prefer red-team planted counts when available
    fa_ok = red.planted_false_accepts == 0 and fa["status"] == "PASS"
    items.append(
        CheckItem(
            id="planted_fa_zero",
            title="Planted false-accept rate FA=0",
            status="PASS" if fa_ok else "FAIL",
            evidence=(
                f"red_team FA={red.planted_false_accepts}/{red.planted_total}; "
                f"bench FA={fa['planted_false_accepts']}/{fa['planted_total']}"
            ),
            command="prismmanifest-gate bench --packages 30",
        )
    )

    latency = measure_host_gate_latency(iterations=100, warmup=20)
    items.append(
        CheckItem(
            id="latency_slo",
            title=f"Host gate latency SLO (p99 ≤ {HOST_GATE_P99_SLO_MS} ms)",
            status="PASS" if latency.slo_pass else "FAIL",
            evidence=f"p50={latency.p50_ms:.3f}ms p99={latency.p99_ms:.3f}ms",
            command="prismmanifest-gate latency --iterations 500",
        )
    )

    cpp = _find_cpp_gate_binary()
    items.append(
        CheckItem(
            id="cpp_gate_binary",
            title="C++ gate binary present (prismmanifest_gate_enforce)",
            status="PASS" if cpp else "SKIP",
            evidence=str(cpp) if cpp else "not built — run scripts/build_cpp_gate.ps1",
            command="powershell -File scripts/build_cpp_gate.ps1",
        )
    )

    az_status, az_evidence = _azure_kv_configured()
    items.append(
        CheckItem(
            id="azure_kv",
            title="Azure Key Vault configured",
            status=az_status,
            evidence=az_evidence,
            command="prismmanifest-gate gen-kms-key --out .kms --mode azure --kms-key-id $env:PRISMMANIFEST_AZURE_KEY_ID",
        )
    )

    parity = run_parity_proof()
    cuda_status: Status = parity["status"]  # PASS | SKIP | FAIL
    items.append(
        CheckItem(
            id="cuda",
            title="CUDA host↔device parity (real GPU)",
            status=cuda_status,
            evidence=parity.get("message", ""),
            command="prismmanifest-gate bench --require-cuda --packages 50",
        )
    )

    # Extra red-team categories called out in signoff narrative
    for cat in ("hallucinated_span", "material_quorum_disagree"):
        hits = [f for f in red.findings if f.category == cat]
        ok = bool(hits) and all(f.passed for f in hits)
        items.append(
            CheckItem(
                id=cat,
                title=cat.replace("_", " ").title(),
                status="PASS" if ok else "FAIL",
                evidence="; ".join(f"{f.attack_id}:{f.actual}" for f in hits) or "missing",
                command="prismmanifest-gate compliance",
            )
        )

    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "red_team_passed": red.passed,
        "counts": {
            "pass": sum(1 for i in items if i.status == "PASS"),
            "fail": sum(1 for i in items if i.status == "FAIL"),
            "skip": sum(1 for i in items if i.status == "SKIP"),
        },
        "items": [i.to_dict() for i in items],
        "red_team": red.to_dict(),
        "cuda_parity": parity,
        "latency": latency.to_dict(),
    }
    # Production-ready only when no FAILs; SKIP is allowed for env-bound gates
    summary["signoff_ready"] = summary["counts"]["fail"] == 0 and red.passed
    return summary


def render_signoff_markdown(summary: dict[str, Any]) -> str:
    lines = [
        "# PrismManifest Compliance Sign-off",
        "",
        f"Generated (UTC): `{summary['generated_at_utc']}`",
        "",
        f"**Sign-off ready:** `{'YES' if summary['signoff_ready'] else 'NO'}` "
        f"(FAIL must be 0; SKIP is env-bound, not a fake PASS)",
        "",
        f"Counts: PASS={summary['counts']['pass']} "
        f"FAIL={summary['counts']['fail']} SKIP={summary['counts']['skip']}",
        "",
        "| Check | Status | Evidence |",
        "|-------|--------|----------|",
    ]
    for item in summary["items"]:
        ev = item["evidence"].replace("|", "\\|").replace("\n", " ")
        lines.append(f"| {item['title']} | **{item['status']}** | {ev} |")
    lines.extend(
        [
            "",
            "## Commands",
            "",
        ]
    )
    for item in summary["items"]:
        if item.get("command"):
            lines.append(f"- `{item['id']}`: `{item['command']}`")
    lines.extend(
        [
            "",
            "## Policy notes",
            "",
            "- CUDA **SKIP** means no real GPU — do **not** treat as parity proof.",
            "- C++ binary **SKIP** means not built on this machine.",
            "- Azure KV **SKIP** means credentials/env not configured here.",
            "- Planted FA and attestation/freshness/replay must be **PASS** for sign-off.",
            "",
        ]
    )
    return "\n".join(lines) + "\n"


def write_compliance_pack(out_dir: str | Path, *, red: RedTeamReport | None = None) -> dict[str, Any]:
    """Write red-team JSON + COMPLIANCE_SIGNOFF.md under out_dir."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    red = red or run_red_team()
    summary = generate_signoff(red=red)
    (out / "red_team_findings.json").write_text(
        json.dumps(red.to_dict(), indent=2) + "\n", encoding="utf-8"
    )
    (out / "signoff_summary.json").write_text(
        json.dumps(
            {
                k: v
                for k, v in summary.items()
                if k != "red_team"  # already in red_team_findings.json
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    md = render_signoff_markdown(summary)
    (out / "COMPLIANCE_SIGNOFF.md").write_text(md, encoding="utf-8")
    summary["out_dir"] = str(out)
    return summary
