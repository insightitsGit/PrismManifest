# Buyer Roadmap Status — ParamGate

| Field | Value |
|-------|-------|
| **Audience** | Product / next agent — keep this plan; do not weaken acceptance criteria |
| **Pytest baseline** | **84 passed, 1 skipped** (CUDA — no GPU on this host) |
| **Updated** | 2026-08-09 |

This document tracks the engineering-buyer plan. Status meanings:

| Status | Meaning |
|--------|---------|
| **DONE** | Implemented + exercised with evidence |
| **PARTIAL** | Real code path exists; missing scale, env, or buyer-facing report |
| **NOT STARTED** | No honest implementation yet |
| **LATER** | Explicitly deferred until a buyer asks |

---

## Pillar scorecard

| # | Pillar | Status | Where we are |
|---|--------|--------|--------------|
| 1 | Build the C++ gate + Python↔C++ parity | **DONE** | Binaries built (`cpp/gate/build/Release/`); `tests/test_cpp_gate_enforce.py` **9/9**. Suite is **84 pass / 1 skip** — remaining skip is CUDA, not C++. |
| 2 | Real GPU CUDA parity + CPU/C++/CUDA latency | **PARTIAL** | Parity API + `--require-cuda` honest **SKIP** (exit 6). No NVIDIA host here → no PASS. No three-way latency table yet. |
| 3 | Real / ugly documents corpus | **PARTIAL** | Synthetic text + synthetic PDF SLA (`bench-pdf`, FA=0). No faxed/scanned customer packs. |
| 4 | Real LLM in the loop | **NOT STARTED** | Pipeline is still **candidate → ParamGate** (scripted extractors). No Model A/B/C harness. |
| 5 | Production operational layer | **PARTIAL** | Keys (local/HSM/Azure), audit store, replay, escalation UI, multi-tenant G4 case. Missing: full RBAC, metrics/tracing, API versioning, deployment runbooks as product. SOC2 = **LATER**. |

---

## Six benchmark families

| Bench | Intent | Status | Evidence today | Gap |
|-------|--------|--------|----------------|-----|
| **B1 Correctness** | Clean docs → PASS; measure false refusal | **PARTIAL** | FinancePackBench honest packs + SLA (`false_accept_rate=0`, escalation low) | Not yet reported as dedicated “false refusal” family with buyer table |
| **B2 Extraction corruption** | Digit drop/insert/wrong span → FA rate | **DONE** (synthetic) | Planted attacks in bench + G4 digit/wrong-span cases; **planted FA=0** | Needs ugly-PDF + LLM-driven corruption later |
| **B3 Semantic binding** | value ≠ meaning (year/gross/net/taxable) | **PARTIAL** | G4-011 semantic / wrong_field cases exist | Not a first-class “Benchmark 3” report with the 2025/2026 gross-income story; expand cases |
| **B4 Adversarial (G4)** | Frozen adversarial suite | **DONE** | `paramgate-gate g4-suite`; do not weaken | Keep frozen; add cases only |
| **B5 End-to-end LLM** | doc → LLM → candidate → ParamGate → Group 3 | **NOT STARTED** | — | Critical false-accept end-to-end is the headline metric — build this next after GPU if buyer-facing |
| **B6 Performance** | Concurrency + CPU vs CUDA latency | **PARTIAL** | Host p50/p99 ≪ 15 ms; G4 has a concurrency case | No 1/10/100/1k/10k load matrix; no CUDA latency column |

---

## Headline metrics (honest)

| Metric | Current | Marketing-safe? |
|--------|---------|-----------------|
| Pytest | 84 passed, 1 skipped | Yes — cite CUDA skip reason |
| C++ gate | Built + parity tests green | Yes |
| Planted FA (synthetic) | 0 | Yes — say *synthetic* |
| Host gate p99 | ~0.3 ms | Yes — single-request host path |
| CUDA-validated | **No** — SKIP | **Do not claim** |
| Critical FA end-to-end with real LLM | **Unmeasured** | **Do not claim** |
| Ugly customer PDF SLA | **Unmeasured** | **Do not claim** |

---

## Recommended next order (keep the plan)

1. **GPU host** — run real CUDA parity + emit CPU / C++ / CUDA p50/p95/p99 table (closes pillar 2 + B6 CUDA column).
2. **Semantic binding family** — promote G4-011-style cases into an explicit B3 report (buyer story).
3. **Ugly PDF corpus** — drop real packs; measure Extraction → ParamGate → execution (pillar 3).
4. **LLM E2E harness** — Models A/B/C, report Critical FA end-to-end in enormous font (pillar 4 / B5).
5. **Concurrency stress** — 1…10k concurrent verification (B6).
6. **Ops hardening for pilot** — audit immutability proof, RBAC, metrics, timeouts, idempotency docs — only as deep as a pilot needs. SOC2 later.

---

## Reproduce current baseline

```powershell
$env:PARAMGATE_GATE_ENFORCE = "$PWD\cpp\gate\build\Release\paramgate_gate_enforce.exe"
$env:PARAMGATE_CANONICALIZE = "$PWD\cpp\gate\build\Release\paramgate_canonicalize.exe"
python -m pytest -q
paramgate-gate proof --out reports/proof
paramgate-gate g4-suite --out reports/g4
paramgate-gate compliance --out reports/compliance
# On GPU host only:
paramgate-gate bench --require-cuda --packages 50
```
