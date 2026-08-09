# ParamGate Test Results — Agent Handoff

| Field | Value |
|-------|-------|
| **When** | 2026-08-09 ~00:29 PDT |
| **Run ID** | `PARAMGATE-LOCAL-FULL-2026-08-09_002950` |
| **Full report** | [`reports/FULL_LOCAL_RUN_2026-08-09.md`](../../reports/FULL_LOCAL_RUN_2026-08-09.md) |
| **Artifacts** | [`reports/local_full_run_2026-08-09_002950/`](../../reports/local_full_run_2026-08-09_002950/) |
| **Pytest** | **100 passed** (post prod-gaps slice) |
| **Prod gaps** | [`reports/PROD_GAPS_RUN_2026-08-09.md`](../../reports/PROD_GAPS_RUN_2026-08-09.md) — 500-pack parity PASS; C++ in-process ~0.08 ms |
| **CUDA parity** | **PASS** — 3 checked, 0 mismatches |
| **Bench CUDA** | `sla_pass: true`, FA=0, planted FA=0, parity 1.0 (51 checks) |
| **Bench perf** | warm p50 **1.27 ms**; cuda/cpp/batch **PASS** |
| **Pilot pack** | green (`--skip-llm`) |
| **Platform** | win32, Python 3.12, RTX 5070, C++ gate binaries present |

**For the next agent:** This is the saved local baseline. Re-run before changing gate/quorum/ingest/attestation/CUDA code. Warnings are Numba “low occupancy” only.

---

## Reproduce

```powershell
cd C:\code\CudaDesign
. .\scripts\setup_cuda_env.ps1
$env:PARAMGATE_GATE_ENFORCE = "$PWD\cpp\gate\build\Release\paramgate_gate_enforce.exe"
$env:PARAMGATE_CANONICALIZE = "$PWD\cpp\gate\build\Release\paramgate_canonicalize.exe"
python -m pytest -q
paramgate-gate bench --packages 40 --require-cuda --no-latency
paramgate-gate bench-perf --out reports/perf
paramgate-gate pilot-pack --out reports/pilot_pack --skip-llm
```

---

## Related

- [`SUMMARY.json`](../../reports/local_full_run_2026-08-09_002950/SUMMARY.json)
- [QA_BUGS_AND_MISSING_FEATURES.md](./QA_BUGS_AND_MISSING_FEATURES.md)
- [PILOT_PACK_HANDOFF.md](./PILOT_PACK_HANDOFF.md)
- [BUYER_ROADMAP_STATUS.md](./BUYER_ROADMAP_STATUS.md)
