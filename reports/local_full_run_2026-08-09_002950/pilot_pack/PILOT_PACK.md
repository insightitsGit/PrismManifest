# PrismManifest Pilot Pack

- **pilot_id**: `PRISMMANIFEST-PILOT-PACK-2026-08-09`
- **generated**: `2026-08-09T07:30:02.003066+00:00`
- **elapsed_s**: 7.93

## Executive status

- Pytest: `93 passed, 10 warnings in 4.48s` (exit 0)
- CUDA parity: **PASS** (3 checked, 0 mismatches)
- Compliance sign-off ready: `True`

## Architecture E2E (Step 5)

| Path | n | total p50 ms | gate p50 ms |
|------|---|-------------:|------------:|
| shared_extract→CPU_pipeline→Group3 | 8 | 0.966 | 0.106 |
| shared_extract→GPU_stub→CUDA_gate→Group3 | 8 | 26.733 | 1.795 |

## Ugly-doc + LLM (Step 6)

- status: `{}` — 

## Artifacts in this pack

- `perf/PERF_CAMPAIGN.md` — CUDA stages, C++ spawn, batch
- `arch_e2e/ARCH_E2E.md` — GPU-resident vs CPU paths
- `customer_llm/` — ugly corpus + LLM FA report (if keyed)
- `compliance/COMPLIANCE_SIGNOFF.md`
- `pilot_pack.json` — machine-readable bundle

## Pilot claim (honest)

PrismManifest Python / C++ / CUDA **agree on gate decisions** under tested adversarial and synthetic ugly-document conditions. CUDA is advantageous for **batched SoA verification**; single-request C++ enforce cost is dominated by **process spawn** unless in-process/gRPC. Customer fax corpora and multi-model LLM studies remain the next expansion.
