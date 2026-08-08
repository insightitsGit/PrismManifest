# ParamGate Handoff Pack

Markdown handoffs for the next agent or engineer.

| Document | Purpose |
|----------|---------|
| [QA_BUGS_AND_MISSING_FEATURES.md](./QA_BUGS_AND_MISSING_FEATURES.md) | Open bugs, missing features, closed items, verify commands, suggested work order |
| [AZURE_OPS.md](./AZURE_OPS.md) | Azure Key Vault keys + CMake/OpenSSL on Azure VM/DevOps |

**Spec authority (do not treat handoff as superseding):**

- [../PARAMGATE_SYSTEM_DESIGN.md](../PARAMGATE_SYSTEM_DESIGN.md)
- [../PARAMGATE_IMPLEMENTATION_PLAN.md](../PARAMGATE_IMPLEMENTATION_PLAN.md)
- [../PARAMGATE_MASTER_SPECIFICATION.md](../PARAMGATE_MASTER_SPECIFICATION.md)

Start with `QA_BUGS_AND_MISSING_FEATURES.md`, then run `python -m pytest -q`.

**Production hardening (2026-08-08):** FEAT-5/6/7 are in-tree. Remaining gaps are environment-bound (CMake/OpenSSL build, AWS KMS credentials, real customer PDFs).
