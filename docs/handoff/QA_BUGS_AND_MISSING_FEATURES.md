# ParamGate QA Handoff — Bugs & Missing Features

| Field | Value |
|-------|-------|
| **Audience** | Next agent / engineer |
| **Baseline** | **90 passed, 0 skipped** — see [TEST_RESULTS_2026-08-09.md](./TEST_RESULTS_2026-08-09.md) |
| **CUDA** | **PASS** (host↔GPU, 3/3) |
| **Updated** | 2026-08-09 |

---

## Closed in-tree

C++ FlatBuffer gate, Azure KV ephemeral proof (RG deleted), PDF synthetic SLA, latency SLO, review UI, compliance pack, semantic B3 FA=0, minimal Gemini LLM E2E (key deleted), real CUDA parity via `.cuda_home_shim`.

---

## Still open (product / env)

1. **Ugly / customer PDF corpus** — not synthetic-only SLA.
2. **Larger LLM E2E** — recreate short-lived Gemini key; keep $20 hard abort.
3. **Pilot ops depth** — RBAC/metrics hooks exist; full SSO/SOC2 deferred.

---

## Verify

```powershell
. .\scripts\setup_cuda_env.ps1   # if needed
$env:PARAMGATE_GATE_ENFORCE = "$PWD\cpp\gate\build\Release\paramgate_gate_enforce.exe"
python -m pytest -q
paramgate-gate bench --require-cuda --packages 40
```
