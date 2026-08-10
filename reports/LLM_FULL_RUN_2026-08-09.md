# Full Gemini LLM Run — 2026-08-09

| Field | Value |
|-------|-------|
| **Artifacts** | [`reports/llm_full_2026-08-09/`](./llm_full_2026-08-09/) |
| **Model** | `gemini-flash-lite-latest` |
| **Key** | Ephemeral GCP API key created for this run, **deleted after** |
| **Hard budget** | $20 (not approached) |

## Results

| Suite | Cases | False PASS | Est. cost | Notes |
|-------|------:|-----------:|----------:|-------|
| `bench-customer-llm` | 8 | **0** | ~$0.00063 | 2 false refusals (not FA) |
| `bench-llm-scale` | 64 | **0** | ~$0.00559 | Scale ugly packs |
| `pilot-pack` (LLM section) | 8 | **0** | ~$0.00072 | CUDA parity PASS |

**Critical FA rate: 0%** across all keyed runs. Combined estimated spend well under $0.01 (hard cap $20).

## Cloud cleanup (verified)

| Resource | State |
|----------|--------|
| Ephemeral key `prismmanifest-gemini-ephemeral-20260809112929` | **Deleted** |
| Remaining GCP API keys | Only `InsightITS-Website-Chat-v2` (untouched) |
| Azure `prismmanifest*` / `*ephemeral*` resource groups | **NONE** |
| Process env `PRISMMANIFEST_GEMINI_API_KEY` | **Cleared** |

The prior chat key from earlier sessions was already gone. A **new** ephemeral key was created for this run and removed afterward.
