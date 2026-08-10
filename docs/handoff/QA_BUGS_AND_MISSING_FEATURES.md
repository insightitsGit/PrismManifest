# PrismManifest QA Handoff — Bugs & Missing Features

| Field | Value |
|-------|-------|
| **Audience** | Next agent / engineer |
| **Baseline** | [TEST_RESULTS_2026-08-09.md](./TEST_RESULTS_2026-08-09.md) + [`reports/PROD_GAPS_RUN_2026-08-09.md`](../../reports/PROD_GAPS_RUN_2026-08-09.md) |
| **Updated** | 2026-08-09 |

---

## Closed in-tree (do not re-open)

- C++ FlatBuffer gate + **in-process** `prismmanifest_c.dll` (~0.08 ms vs ~11 ms CLI spawn)
- Real CUDA host↔device decision parity + resident/warm/batch + stream-fused path
- **500-pack** Python×C++×CUDA manifest/decision/signing-hash parity (`bench-manifest-parity`)
- Tax-year-at-span binding; semantic B3 FA=0
- Compliance, review UI, keys (local/HSM/Azure ephemeral)
- Ugly synthetic PDF + Gemini LLM FA=0 (prior keyed run)
- Customer PDF corpus **loader/SLA harness** (`bench-customer-pdf`)
- LLM multi-model / scale harness (`bench-llm-scale`, stub or keyed)
- `pilot-pack` / `bench-perf` / `bench-arch` / `bench-customer-llm`

---

## Closed in 0.3.1–0.3.4 (enterprise gaps)

- Strict anchors / soft span-slice policy + metrics (`docs/ENTERPRISE_OPS.md`)
- Escalation queue SLA check + CLI (`escalation-sla`)
- Metrics **wired** into `decide_gate_status`, `enforce_group3_boundary`, pipeline, escalation, review UI
- Queue alerts: age SLA, high watermark, zero-pending-suspicious (PWH without enqueue; in-process only)
- Review UI confirmed on `EscalationQueue` (not AuditStore); auth token + skew window
- Temporal superseding (1040-X over 1040), brokerage table ingest, `/metrics` server, KMS 90-day rotation (`docs/ENTERPRISE_HARDENING.md`)
- Dual-OCR Tesseract consensus + confidence determinism; decide terminality; soft-slice digit equality; default replay guard; CI workflow

## Still open (needs external input or CUDA C++)

1. Live **customer fax/scanned** PDFs in `.corpus/customer` (harness ready; synthetic ≠ live SLA)
2. **Keyed** multi-model / large-N LLM critical-FA study (harness ready; stub ≠ Gemini)
3. True **CUDA Graphs capture** + **TMA** (stream-fused delivered; Graphs/TMA need CUDA C++ / cuda-python capture)

---

## Verify

```powershell
. .\scripts\setup_cuda_env.ps1
$env:Path = "C:\Program Files\OpenSSL-Win64\bin;$env:Path"
$env:PRISMMANIFEST_GATE_ENFORCE = "$PWD\cpp\gate\build\Release\prismmanifest_gate_enforce.exe"
$env:PRISMMANIFEST_C_DLL = "$PWD\cpp\gate\build\Release\prismmanifest_c.dll"
python -m pytest -q
prismmanifest-gate bench-manifest-parity --packages 500 --require-cuda
prismmanifest-gate bench-cuda-graphs
prismmanifest-gate bench-llm-scale --packs 64 --stub
prismmanifest-gate bench-customer-pdf --corpus .corpus/customer --seed-synthetic
```
