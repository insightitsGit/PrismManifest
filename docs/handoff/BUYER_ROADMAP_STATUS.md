# Buyer Roadmap Status — ParamGate

| Field | Value |
|-------|-------|
| **Updated** | 2026-08-09 (CUDA real PASS + cost shutdown) |
| **Pytest** | **90 passed, 0 skipped** |

## Pillars

| # | Pillar | Status |
|---|--------|--------|
| 1 | C++ gate | **DONE** |
| 2 | Real GPU CUDA parity + latency table | **DONE** — host↔cuda PASS (3/3); `reports/backend_latency/` includes CUDA column |
| 3 | Ugly customer PDFs | **PARTIAL** — synthetic only |
| 4 | Real LLM E2E | **DONE (minimal)** — Gemini Flash-Lite; key deleted |
| 5 | Pilot ops | **PARTIAL** — RBAC/timeouts/idempotency/metrics |

## CUDA how-to

```powershell
python -m pip install -e ".[cuda]"
. .\scripts\setup_cuda_env.ps1   # optional; paramgate.cuda auto-shims
paramgate-gate bench --packages 40 --require-cuda
```

Shim lives in `.cuda_home_shim/` (gitignored). Uses pip CUDA 12 NVVM+cudart (CUDA 13 toolkit NVVM emits PTX too new for this driver).

## Cost shutdown (this session)

| Resource | State |
|----------|-------|
| ParamGate Gemini ephemeral key | **Deleted** |
| Azure `paramgate-ephemeral-*` RGs | **None** |
| Gemini env vars | Cleared |
| User's unrelated GCP key (`InsightITS-Website-Chat-v2`) | **Left alone** (not ours) |

Ongoing ParamGate cloud burn: **~$0**.
