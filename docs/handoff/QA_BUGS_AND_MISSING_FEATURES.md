# ParamGate QA Handoff — Bugs & Missing Features

| Field | Value |
|-------|-------|
| **Audience** | Next agent / engineer |
| **Baseline** | See [TEST_RESULTS_2026-08-09.md](./TEST_RESULTS_2026-08-09.md) + re-run `pytest -q` |
| **Pilot pack** | [PILOT_PACK_HANDOFF.md](./PILOT_PACK_HANDOFF.md) / `reports/pilot_pack/` |
| **Updated** | 2026-08-09 |

---

## Closed in-tree (do not re-open)

- C++ FlatBuffer gate + canonicalize (0 skips when binaries set)
- Real CUDA host↔device decision parity + resident/warm/batch
- Per-request `@cuda.jit` latency bug fixed
- Tax-year-at-span binding; semantic B3 FA=0
- Compliance, review UI, keys (local/HSM/Azure ephemeral)
- Ugly synthetic PDF + Gemini LLM FA=0 (key deleted)
- `pilot-pack` / `bench-perf` / `bench-arch` / `bench-customer-llm`

---

## Still open

1. Live **customer fax/scanned** PDF corpus SLA  
2. Multi-model / large-N LLM critical-FA study  
3. Full 500-pack C++×CUDA **manifest bit-identity** (decision parity already PASS)  
4. CUDA Graphs / TMA (plan stretch)  
5. In-process/gRPC C++ path (CLI spawn ≠ compute latency)

---

## Verify

```powershell
. .\scripts\setup_cuda_env.ps1
$env:PARAMGATE_GATE_ENFORCE = "$PWD\cpp\gate\build\Release\paramgate_gate_enforce.exe"
python -m pytest -q
paramgate-gate bench --require-cuda --packages 40
paramgate-gate pilot-pack --out reports/pilot_pack --skip-llm
```
