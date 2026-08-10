# PrismManifest Handoff Pack

Markdown handoffs for the next agent or engineer.

| Document | Purpose |
|----------|---------|
| [QA_BUGS_AND_MISSING_FEATURES.md](./QA_BUGS_AND_MISSING_FEATURES.md) | Open bugs, missing features, closed items, verify commands, suggested work order |
| [TEST_RESULTS_2026-08-09.md](./TEST_RESULTS_2026-08-09.md) | **Latest** pytest **100 passed** + prod-gaps / rename |
| [SUMMARY_RENAME_PRISMMANIFEST.md](./SUMMARY_RENAME_PRISMMANIFEST.md) | ParamGate → PrismManifest rename acceptance |
| [RENAME_TO_PRISMMANIFEST.md](./RENAME_TO_PRISMMANIFEST.md) | Rename agent prompt (historical) |
| [`reports/PROD_GAPS_RUN_2026-08-09.md`](../../reports/PROD_GAPS_RUN_2026-08-09.md) | 500-pack parity, in-process C++, graphs/LLM/customer harness |
| [`reports/FULL_LOCAL_RUN_2026-08-09.md`](../../reports/FULL_LOCAL_RUN_2026-08-09.md) | Prior local full-run report |
| [PRISMMANIFEST_GPU_BASELINE_2026-08-09.md](./PRISMMANIFEST_GPU_BASELINE_2026-08-09.md) | Frozen proven list + CUDA/C++ research next steps |
| [`reports/perf/PERF_CAMPAIGN.md`](../../reports/perf/PERF_CAMPAIGN.md) | CUDA stages, C++ spawn breakdown, warm/batch (run: `bench-perf`) |
| [`reports/pilot_pack/PILOT_PACK.md`](../../reports/pilot_pack/PILOT_PACK.md) | **Pilot pack** steps 5–7 (arch E2E, ugly+LLM FA, compliance) |
| [TEST_RESULTS_2026-08-08.md](./TEST_RESULTS_2026-08-08.md) | Prior baseline (64 passed / 8 skipped before C++/CUDA) |
| [PRODUCTION_PROOF_CHECKLIST.md](./PRODUCTION_PROOF_CHECKLIST.md) | Production proof gates, CUDA SKIP≠PASS policy, compliance CLI |
| [FULL_PROOF_STATUS_2026-08-08.md](./FULL_PROOF_STATUS_2026-08-08.md) | All production-proof gaps covered this session |
| [BUYER_ROADMAP_STATUS.md](./BUYER_ROADMAP_STATUS.md) | Living scorecard vs C++/GPU/docs/LLM/ops + 6 bench families |
| [PILOT_DEPLOY.md](./PILOT_DEPLOY.md) | Pilot ops: env, RBAC, idempotency, LLM cost control |
| [AZURE_OPS.md](./AZURE_OPS.md) | Azure Key Vault keys + CMake/OpenSSL on Azure VM/DevOps |

**Spec authority (do not treat handoff as superseding):**

- [../PRISMMANIFEST_SYSTEM_DESIGN.md](../PRISMMANIFEST_SYSTEM_DESIGN.md)
- [../PRISMMANIFEST_IMPLEMENTATION_PLAN.md](../PRISMMANIFEST_IMPLEMENTATION_PLAN.md)
- [../PRISMMANIFEST_MASTER_SPECIFICATION.md](../PRISMMANIFEST_MASTER_SPECIFICATION.md)

Start with `QA_BUGS_AND_MISSING_FEATURES.md`, then run `python -m pytest -q`.

**2026-08-09:** C++ gate green; real CUDA parity + resident/warm/batch; ugly+LLM FA harness; `pilot-pack` / `bench-perf` / `bench-arch`. Remaining buyer gaps: live customer fax PDFs, large-N multi-model FA, 500-pack CUDA×C++ bit-identity, Graphs/TMA.

**Key CLIs:** `pilot-pack`, `bench-perf`, `bench --require-cuda`, `compliance`, `review-ui`, `bench-customer-llm`.
