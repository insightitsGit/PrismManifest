# PrismManifest Documentation

| Document | Role | Version |
|----------|------|---------|
| [USAGE_FOR_ENGINEERS_AND_ARCHITECTS.md](./USAGE_FOR_ENGINEERS_AND_ARCHITECTS.md) | How eng / AI architects use PrismManifest | living |
| [ENTERPRISE_OPS.md](./ENTERPRISE_OPS.md) | Strict anchors, soft-slice, review-queue SLA | living |
| [ENTERPRISE_HARDENING.md](./ENTERPRISE_HARDENING.md) | Temporal supersede, brokerage tables, /metrics, KMS rotation | living |
| [PRISMMANIFEST_MASTER_SPECIFICATION.md](./PRISMMANIFEST_MASTER_SPECIFICATION.md) | Executive narrative + index + impl status | v2.2.0 (+2026-08-09) |
| [PRISMMANIFEST_SYSTEM_DESIGN.md](./PRISMMANIFEST_SYSTEM_DESIGN.md) | Architecture, contracts, threat model + impl status | v2.2.0 (+2026-08-09) |
| [PRISMMANIFEST_IMPLEMENTATION_PLAN.md](./PRISMMANIFEST_IMPLEMENTATION_PLAN.md) | Phases, SLAs, FinancePackBench + phase realization | v2.2.0 (+2026-08-09) |
| [FINANCEPACKBENCH_G4_ADVERSARIAL_SUITE.md](./FINANCEPACKBENCH_G4_ADVERSARIAL_SUITE.md) | Group 4 adversarial zero-trust suite | G4 |
| [FINANCEPACKBENCH_PROMPT_INJECTION_SEMANTICS.md](./FINANCEPACKBENCH_PROMPT_INJECTION_SEMANTICS.md) | Why inert injection PASS ≠ “injection defense” | normative |
| [PUBLISHING.md](./PUBLISHING.md) | PyPI / OSS publish checklist | living |
| [handoff/](./handoff/README.md) | Agent handoffs, baselines, pilot pack pointers | living |
| [pdf/](./pdf/README.md) | Generated PDF documentation pack | generated |
| [`../reports/pilot_pack/PILOT_PACK.md`](../reports/pilot_pack/PILOT_PACK.md) | Generated pilot evidence | generated |

**Authority:** System Design is the technical contract. Implementation Plan owns phases and SLAs. Master is executive-only. Usage guide is the practical integration entry for engineers and architects. Handoffs / reports are operational evidence and do not supersede the specs.

**PDF rebuild:** `python scripts/build_docs_pdf.py` (requires `pip install markdown fpdf2` or `prismmanifest[docs]`).

**2026-08-09 improvements (summary):** C++ binaries + in-process DLL; real CUDA decision parity; resident/warm + stream-fused CUDA; 500-pack manifest parity; tax-year-at-span binding; ugly-doc+LLM FA harness; customer PDF loader; `pilot-pack` CLI; OSS README + PDF pack for PyPI.
