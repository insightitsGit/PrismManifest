# ParamGate Handoff Pack

Markdown handoffs for the next agent or engineer.

| Document | Purpose |
|----------|---------|
| [QA_BUGS_AND_MISSING_FEATURES.md](./QA_BUGS_AND_MISSING_FEATURES.md) | Open bugs, missing features, closed items, verify commands, suggested work order |
| [TEST_RESULTS_2026-08-08.md](./TEST_RESULTS_2026-08-08.md) | Latest pytest results + what each suite covers (agent handoff) |
| [PRODUCTION_PROOF_CHECKLIST.md](./PRODUCTION_PROOF_CHECKLIST.md) | Production proof gates, CUDA SKIP≠PASS policy, compliance CLI |
| [FULL_PROOF_STATUS_2026-08-08.md](./FULL_PROOF_STATUS_2026-08-08.md) | All production-proof gaps covered this session |
| [BUYER_ROADMAP_STATUS.md](./BUYER_ROADMAP_STATUS.md) | Living scorecard vs C++/GPU/docs/LLM/ops + 6 bench families |
| [AZURE_OPS.md](./AZURE_OPS.md) | Azure Key Vault keys + CMake/OpenSSL on Azure VM/DevOps |

**Spec authority (do not treat handoff as superseding):**

- [../PARAMGATE_SYSTEM_DESIGN.md](../PARAMGATE_SYSTEM_DESIGN.md)
- [../PARAMGATE_IMPLEMENTATION_PLAN.md](../PARAMGATE_IMPLEMENTATION_PLAN.md)
- [../PARAMGATE_MASTER_SPECIFICATION.md](../PARAMGATE_MASTER_SPECIFICATION.md)

Start with `QA_BUGS_AND_MISSING_FEATURES.md`, then run `python -m pytest -q`.

**Production hardening (2026-08-08):** FEAT-5/6/7 are in-tree. Remaining gaps are environment-bound (CMake/OpenSSL build, AWS KMS credentials, real customer PDFs).

**New CLI:** `paramgate-gate review-ui --queue PATH --keys PATH`, `bench-pdf --packages N --out DIR`, `proof --out reports/proof`.
