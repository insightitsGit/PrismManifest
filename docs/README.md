# ParamGate Documentation

| Document | Role | Version |
|----------|------|---------|
| [PARAMGATE_MASTER_SPECIFICATION.md](./PARAMGATE_MASTER_SPECIFICATION.md) | Executive narrative + index + impl status | v2.2.0 (+2026-08-09) |
| [PARAMGATE_SYSTEM_DESIGN.md](./PARAMGATE_SYSTEM_DESIGN.md) | Architecture, contracts, threat model + impl status | v2.2.0 (+2026-08-09) |
| [PARAMGATE_IMPLEMENTATION_PLAN.md](./PARAMGATE_IMPLEMENTATION_PLAN.md) | Phases, SLAs, FinancePackBench + phase realization | v2.2.0 (+2026-08-09) |
| [FINANCEPACKBENCH_G4_ADVERSARIAL_SUITE.md](./FINANCEPACKBENCH_G4_ADVERSARIAL_SUITE.md) | Group 4 adversarial zero-trust suite | G4 |
| [FINANCEPACKBENCH_PROMPT_INJECTION_SEMANTICS.md](./FINANCEPACKBENCH_PROMPT_INJECTION_SEMANTICS.md) | Why inert injection PASS ≠ “injection defense” | normative |
| [handoff/](./handoff/README.md) | Agent handoffs, baselines, pilot pack pointers | living |
| [`../reports/pilot_pack/PILOT_PACK.md`](../reports/pilot_pack/PILOT_PACK.md) | Generated pilot evidence (pytest/CUDA/LLM/perf) | generated |

**Authority:** System Design is the technical contract. Implementation Plan owns phases and SLAs. Master is executive-only. Handoffs / reports are operational evidence and do not supersede the specs.

**Relatedness:** FinancePackBench-G4 is confirmed related to ParamGate Groups 4a–4d, Parameter Manifest, and Group 3 gate.

**2026-08-09 improvements (summary):** C++ binaries green; real CUDA decision parity; resident/warm CUDA + batching; per-request JIT anti-pattern removed; tax-year-at-span binding; ugly-doc+LLM FA harness; `pilot-pack` CLI.
