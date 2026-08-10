# PrismManifest Full Local Run — 2026-08-09

| Field | Value |
|-------|-------|
| **Run ID** | `PRISMMANIFEST-LOCAL-FULL-2026-08-09_002950` |
| **When** | 2026-08-09 ~00:29 PDT |
| **Workspace** | `C:\code\CudaDesign` |
| **LLM** | Skipped (`--skip-llm`; no Gemini key / $0) |
| **Artifacts** | [`reports/local_full_run_2026-08-09_002950/`](./local_full_run_2026-08-09_002950/) |
| **Machine summary** | [`SUMMARY.json`](./local_full_run_2026-08-09_002950/SUMMARY.json) |

---

## Verdict

| Suite | Result |
|-------|--------|
| Pytest | **93 passed**, 0 skipped, 0 failed (~4.35s) |
| CUDA parity | **PASS** — 3 checked, 0 mismatches, `backend=cuda` |
| FinancePackBench (40, `--require-cuda`) | **`sla_pass: true`**, FA=0, planted FA=0, parity rate **1.0** (51 checks) |
| Perf campaign | cold p50 **1.19 ms**, warm p50 **1.27 ms**; cuda/cpp/batch **PASS** |
| Pilot pack | **PASS** (pytest + CUDA + compliance; LLM null) |

Warnings: Numba low-occupancy only — not failures.

---

## Commands

```powershell
cd C:\code\CudaDesign
. .\scripts\setup_cuda_env.ps1
$env:PRISMMANIFEST_GATE_ENFORCE = "$PWD\cpp\gate\build\Release\prismmanifest_gate_enforce.exe"
$env:PRISMMANIFEST_CANONICALIZE = "$PWD\cpp\gate\build\Release\prismmanifest_canonicalize.exe"

python -m pytest -q
python -c "from prismmanifest.cuda.parity_report import run_parity_proof; print(run_parity_proof(require_cuda=True))"
prismmanifest-gate bench --packages 40 --require-cuda --no-latency --json-out reports/local_full_run_2026-08-09_002950/bench_cuda.json
prismmanifest-gate bench-perf --out reports/local_full_run_2026-08-09_002950/perf --iterations 25
prismmanifest-gate pilot-pack --out reports/local_full_run_2026-08-09_002950/pilot_pack --skip-llm
```

---

## Key numbers

| Metric | Value |
|--------|------:|
| Pytest | 93 passed |
| CUDA parity mismatches | 0 |
| Bench packages PASS | 40/40 |
| False-accept rate | 0.0 |
| Planted false-accepts | 0 |
| CUDA parity rate (bench) | 1.0 |
| Warm CUDA p50 | 1.27 ms |
| Batch 1024 CUDA fields/s | ~639k |

---

## Artifact index

| Path | Contents |
|------|----------|
| `FULL_LOCAL_RUN.log` | Combined console log |
| `pytest.txt` | Full pytest output |
| `cuda_parity.json` | Host↔CUDA parity proof |
| `bench_cuda.json` | SLA + planted + CUDA parity rates |
| `perf/PERF_CAMPAIGN.md` | Stages, C++ spawn, batch table |
| `pilot_pack/PILOT_PACK.md` | Pilot executive summary |
| `pilot_pack/compliance/` | Sign-off + red-team |
| `SUMMARY.json` | One-file machine summary |

Canonical copies also refreshed:

- `reports/pilot_pack/`
- `reports/perf/`

Agent handoff mirror: [`docs/handoff/TEST_RESULTS_2026-08-09.md`](../docs/handoff/TEST_RESULTS_2026-08-09.md)
