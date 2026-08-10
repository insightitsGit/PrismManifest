# Production Gaps Implementation Run — 2026-08-09

| Field | Value |
|-------|-------|
| **Artifacts** | [`reports/prod_gaps_2026-08-09/`](./prod_gaps_2026-08-09/) |
| **Pytest** | **100 passed** |

## Results

| Gap | Delivered | Status |
|-----|-----------|--------|
| **500-pack Python×C++×CUDA parity** | `bench-manifest-parity` | **PASS** — 511 checks (500+11 planted): FB roundtrip, Py↔C++ decision, signing SHA-256, CUDA SoA; `cpp_path=inprocess` |
| **In-process C++** | `prismmanifest_c.dll` + `prismmanifest.cpp_bridge` | **PASS** — p50 **~0.08 ms** vs CLI spawn **~10.7 ms** |
| **CUDA Graphs / TMA** | `bench-cuda-graphs` | **Partial** — stream-fused **PASS** (parity OK, ~1.2 ms); real CUDA Graphs **SKIP** (Numba); TMA **SKIP** (needs CUDA C++) |
| **Multi-model / large-N LLM** | `bench-llm-scale` | **Harness PASS (stub)** — 64 packs, FA=0, $0. Live Gemini multi-model needs your API key |
| **Customer fax PDF SLA** | `bench-customer-pdf` | **Harness PASS (synthetic)** — loader + scaffold ready; **live customer PDFs still required** for real SLA claim |

## Commands

```powershell
. .\scripts\setup_cuda_env.ps1
$env:Path = "C:\Program Files\OpenSSL-Win64\bin;$env:Path"
$env:PRISMMANIFEST_GATE_ENFORCE = "$PWD\cpp\gate\build\Release\prismmanifest_gate_enforce.exe"
$env:PRISMMANIFEST_C_DLL = "$PWD\cpp\gate\build\Release\prismmanifest_c.dll"

prismmanifest-gate bench-manifest-parity --packages 500 --require-cuda --out reports/manifest_parity
prismmanifest-gate bench-cuda-graphs --out reports/cuda_graphs
prismmanifest-gate bench-llm-scale --packs 64 --stub --out reports/llm_multimodel
# With key: prismmanifest-gate bench-llm-scale --packs 64 --models gemini-flash-lite-latest
prismmanifest-gate bench-customer-pdf --corpus .corpus/customer --seed-synthetic --out reports/customer_pdf
# Live: drop redacted PDF+JSON into .corpus/customer, omit --seed-synthetic
```

## Still needs you

1. Real customer fax/scanned PDFs + sidecars in `.corpus/customer`
2. Gemini (or multi-model) API key + budget approval for live LLM scale study
3. Optional: native CUDA C++ for true Graphs/TMA
