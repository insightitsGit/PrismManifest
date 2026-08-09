# Pilot Pack Handoff — Steps 5–7 Complete

| Field | Value |
|-------|-------|
| **Pilot ID** | `PARAMGATE-PILOT-PACK-2026-08-09` |
| **Bundle** | [`reports/pilot_pack/PILOT_PACK.md`](../../reports/pilot_pack/PILOT_PACK.md) |
| **Pytest** | **93 passed** (refreshed 2026-08-09 post-doc sync) |
| **CUDA parity** | **PASS** |
| **Ugly+LLM critical FA** | **0.0%** on prior keyed run (8 cases; 7 PASS, 1 HUMAN on negative paren — not FA). Latest refresh used `--skip-llm` |
| **LLM cost** | ~$0.0007; ephemeral Gemini key **deleted** |

## Commands

```powershell
. .\scripts\setup_cuda_env.ps1
$env:PARAMGATE_GATE_ENFORCE = "$PWD\cpp\gate\build\Release\paramgate_gate_enforce.exe"
paramgate-gate bench-arch --out reports/arch_e2e
# With key:
$env:PARAMGATE_GEMINI_API_KEY = "..."
paramgate-gate bench-customer-llm --out reports/customer_llm
paramgate-gate pilot-pack --out reports/pilot_pack
# Delete key when done
```

## What “complete” means here

| Step | Delivered |
|------|-----------|
| 5 | Shared extract → CPU pipeline vs CUDA resident gate + Group3; report under pilot pack |
| 6 | Synthetic ugly PDF corpus + Gemini FA measurement (not live customer fax yet) |
| 7 | One-shot `pilot-pack` evidence bundle for buyers/agents |

**Still expand later:** real customer fax drops; multi-model LLM matrix at 1000 docs.
