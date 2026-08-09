# ParamGate Handoff Pack

Markdown handoffs for the next agent or engineer.

| Document | Purpose |
|----------|---------|
| [QA_BUGS_AND_MISSING_FEATURES.md](./QA_BUGS_AND_MISSING_FEATURES.md) | Open bugs, missing features, closed items, verify commands, suggested work order |
| [TEST_RESULTS_2026-08-09.md](./TEST_RESULTS_2026-08-09.md) | **Latest** local full run: **93 passed** + CUDA/perf/pilot (`PARAMGATE-LOCAL-FULL-2026-08-09_002950`) |
| [`reports/FULL_LOCAL_RUN_2026-08-09.md`](../../reports/FULL_LOCAL_RUN_2026-08-09.md) | Saved local full-run report + artifact index |
| [PARAMGATE_GPU_BASELINE_2026-08-09.md](./PARAMGATE_GPU_BASELINE_2026-08-09.md) | Frozen proven list + CUDA/C++ research next steps |
| [`reports/perf/PERF_CAMPAIGN.md`](../../reports/perf/PERF_CAMPAIGN.md) | CUDA stages, C++ spawn breakdown, warm/batch (run: `bench-perf`) |
| [`reports/pilot_pack/PILOT_PACK.md`](../../reports/pilot_pack/PILOT_PACK.md) | **Pilot pack** steps 5–7 (arch E2E, ugly+LLM FA, compliance) |
| [TEST_RESULTS_2026-08-08.md](./TEST_RESULTS_2026-08-08.md) | Prior baseline (64 passed / 8 skipped before C++/CUDA) |
| [PRODUCTION_PROOF_CHECKLIST.md](./PRODUCTION_PROOF_CHECKLIST.md) | Production proof gates, CUDA SKIP≠PASS policy, compliance CLI |
| [FULL_PROOF_STATUS_2026-08-08.md](./FULL_PROOF_STATUS_2026-08-08.md) | All production-proof gaps covered this session |
| [BUYER_ROADMAP_STATUS.md](./BUYER_ROADMAP_STATUS.md) | Living scorecard vs C++/GPU/docs/LLM/ops + 6 bench families |
| [PILOT_DEPLOY.md](./PILOT_DEPLOY.md) | Pilot ops: env, RBAC, idempotency, LLM cost control |
| [AZURE_OPS.md](./AZURE_OPS.md) | Azure Key Vault keys + CMake/OpenSSL on Azure VM/DevOps |

**Spec authority (do not treat handoff as superseding):**

- [../PARAMGATE_SYSTEM_DESIGN.md](../PARAMGATE_SYSTEM_DESIGN.md)
- [../PARAMGATE_IMPLEMENTATION_PLAN.md](../PARAMGATE_IMPLEMENTATION_PLAN.md)
- [../PARAMGATE_MASTER_SPECIFICATION.md](../PARAMGATE_MASTER_SPECIFICATION.md)

Start with `QA_BUGS_AND_MISSING_FEATURES.md`, then run `python -m pytest -q`.

**2026-08-09:** C++ gate green; real CUDA parity + resident/warm/batch; ugly+LLM FA harness; `pilot-pack` / `bench-perf` / `bench-arch`. Remaining buyer gaps: live customer fax PDFs, large-N multi-model FA, 500-pack CUDA×C++ bit-identity, Graphs/TMA.

**Key CLIs:** `pilot-pack`, `bench-perf`, `bench --require-cuda`, `compliance`, `review-ui`, `bench-customer-llm`.
