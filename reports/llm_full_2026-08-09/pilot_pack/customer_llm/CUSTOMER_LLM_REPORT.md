# Ugly-document + LLM End-to-End (Step 6)

- model: `gemini-flash-lite-latest`
- cases: 8
- **critical false-accept rate: 0.0000%**
- estimated API cost (paid rates): **$0.000719** (hard cap $20.0)

| Metric | Result |
|--------|--------|
| Correct PASS | 7 |
| False PASS | 0 |
| Correct HUMAN | 0 |
| Correct REFUSE | 0 |
| False refusal | 0 |
| End-to-end p50 | 546.82 ms |
| End-to-end p95 | 744.75 ms |
| End-to-end p99 | 814.75 ms |

## Notes
- ugly packs=8 use_pdf=True
- hard_budget_usd=20.0

- value_mismatches: 0
