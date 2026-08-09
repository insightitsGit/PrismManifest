# ParamGate QA Handoff — Bugs & Missing Features

| Field | Value |
|-------|-------|
| **Audience** | Next agent / engineer picking up ParamGate |
| **Baseline** | **84 passed, 1 skipped** (CUDA GPU absent); C++ **9/9** |
| **Updated** | 2026-08-09 — full proof pass (see [FULL_PROOF_STATUS_2026-08-08.md](./FULL_PROOF_STATUS_2026-08-08.md)) |

---

## Closed — do not re-open

All prior BUG-1…5, FEAT-1…7, and the “fully proven” gaps are closed in-tree and exercised:

| Item | Evidence |
|------|----------|
| C++ FlatBuffer gate + OpenSSL | Built under `cpp/gate/build/Release/`; pytest unskipped |
| Azure Key Vault live | Ephemeral proof script succeeded; RG deleted |
| PDF SLA path | `bench-pdf` / proof report |
| Latency SLO | p99 ≪ 15 ms |
| Human review UI | `paramgate-gate review-ui` |
| Compliance red-team + sign-off | `reports/compliance/` |
| CUDA policy | Honest SKIP without GPU (never fake PASS) |

---

## Only remaining (optional / env)

1. **GPU machine** — run `paramgate-gate bench --require-cuda` for CUDA PASS (currently SKIP).
2. **Customer PDF drop** — point corpus at real packs for final customer SLA.
3. **Long-lived Azure vault** — use AZURE_OPS.md for prod vault (ephemeral vault was torn down to avoid cost).

---

## Verify

```powershell
python -m pytest -q
paramgate-gate proof --out reports/proof
paramgate-gate compliance --out reports/compliance
```
