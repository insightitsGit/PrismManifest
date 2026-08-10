# Pilot Pack Handoff — Steps 5–7 Complete

| Field | Value |
|-------|-------|
| **Pilot ID** | `PRISMMANIFEST-PILOT-PACK-2026-08-09` |
| **Bundle** | [`reports/pilot_pack/PILOT_PACK.md`](../../reports/pilot_pack/PILOT_PACK.md) |
| **Pytest** | **93 passed** (refreshed 2026-08-09 post-doc sync) |
| **CUDA parity** | **PASS** |
| **Ugly+LLM critical FA** | **0.0%** — full keyed re-run 2026-08-09 (8 + 64 scale + pilot); see [`reports/LLM_FULL_RUN_2026-08-09.md`](../../reports/LLM_FULL_RUN_2026-08-09.md) |
| **LLM cost** | ~$0.007 total est.; ephemeral Gemini key **created then deleted** |
| **Cloud cleanup** | Azure prismmanifest RGs **none**; GCP only `InsightITS-Website-Chat-v2` left |

## Commands

```powershell
. .\scripts\setup_cuda_env.ps1
$env:PRISMMANIFEST_GATE_ENFORCE = "$PWD\cpp\gate\build\Release\prismmanifest_gate_enforce.exe"
prismmanifest-gate bench-arch --out reports/arch_e2e
# With key:
$env:PRISMMANIFEST_GEMINI_API_KEY = "..."
prismmanifest-gate bench-customer-llm --out reports/customer_llm
prismmanifest-gate pilot-pack --out reports/pilot_pack
# Delete key when done
```

## What “complete” means here

| Step | Delivered |
|------|-----------|
| 5 | Shared extract → CPU pipeline vs CUDA resident gate + Group3; report under pilot pack |
| 6 | Synthetic ugly PDF corpus + Gemini FA measurement (not live customer fax yet) |
| 7 | One-shot `pilot-pack` evidence bundle for buyers/agents |

**Still expand later:** real customer fax drops; multi-model LLM matrix at 1000 docs.
