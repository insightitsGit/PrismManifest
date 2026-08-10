# PrismManifest Production Proof Checklist

| Field | Value |
|-------|-------|
| **Audience** | Release / compliance / next agent |
| **Policy** | SKIP ≠ PASS. Never treat `cuda_sim` or missing env as parity/security success. |
| **Updated** | 2026-08-09 |

---

## Proof gates (all required for honest sign-off)

| Gate | What it proves | Command | Pass criteria |
|------|----------------|---------|---------------|
| **Unit / integration suite** | Core host gate, quorum, ingest, attestation | `python -m pytest -q` | All non-skip tests green |
| **CUDA real parity** | Host ↔ `backend=cuda` (GPU) | `prismmanifest-gate bench --require-cuda --packages 50` | Exit 0 + `cuda_parity_proof.status=PASS`; if no GPU → **SKIP** + exit **6** (not a pass) |
| **CUDA pytest policy** | Same as above in CI | `python -m pytest -q tests/test_phase3_cuda_parity.py::test_cuda_real_parity_or_explicit_skip` | Assert parity **or** `pytest.skip("real CUDA not available…")` |
| **FinancePackBench SLA** | FA≤0.01%, escalation≤5%, planted FA=0, latency | `prismmanifest-gate bench --packages 500` | `sla_pass: true`, exit 0 |
| **Host latency SLO** | Gate p99 ≤ 15 ms | `prismmanifest-gate latency --iterations 500` | Exit 0 |
| **Planted FA=0** | Critical money false-accepts = 0 | Covered by `bench` / `compliance` | `planted_false_accepts == 0` |
| **G4 adversarial suite** | Architecture / bypass / audit | `prismmanifest-gate g4-suite --out reports/g4` | No false accepts; exit 0 |
| **Attestation** | Unsigned + wrong key blocked | `prismmanifest-gate compliance --out reports/compliance` | Sign-off **PASS** |
| **Freshness** | Stale `signed_at` skew rejected | same | **PASS** |
| **Replay** | Second present of signature rejected | same | **PASS** |
| **Hallucinated span** | Non-grounded span → REFUSE | same | **PASS** |
| **Material quorum disagree** | Material disagreement → REFUSE | same | **PASS** |
| **C++ FlatBuffer gate** | Binary enforce path present | `powershell -File scripts/build_cpp_gate.ps1` then `pytest tests/test_cpp_gate_enforce.py` | Binary exists; tests unskip |
| **Azure Key Vault** | Prod key wrap configured | See [AZURE_OPS.md](./AZURE_OPS.md) | `PRISMMANIFEST_AZURE_KEY_ID` set; signoff may **SKIP** until configured |
| **Pilot pack** | Pytest + CUDA + perf (+ optional LLM) | `prismmanifest-gate pilot-pack --out reports/pilot_pack` | `PILOT_PACK.md` green; LLM optional via `--skip-llm` |
| **Warm CUDA / batch** | Resident path not cold-JIT | `prismmanifest-gate bench-perf --out reports/perf` | `cuda_status` / `batch_status` PASS |

---

## One-shot compliance pack

```powershell
prismmanifest-gate compliance --out reports/compliance
```

Writes:

- `reports/compliance/COMPLIANCE_SIGNOFF.md` — checklist PASS/FAIL/SKIP
- `reports/compliance/red_team_findings.json` — structured findings
- `reports/compliance/signoff_summary.json` — machine-readable summary

Exit code **8** if any red-team finding fails or checklist has **FAIL**.

---

## CUDA proof policy (explicit)

| Condition | Result |
|-----------|--------|
| Numba CUDA GPU available | Run host vs `backend=cuda`; mismatches → **FAIL** |
| No GPU / no Numba CUDA | **SKIP** — message must say real CUDA not available; **not** a parity pass |
| `bench --require-cuda` without GPU | Print clear **SKIP** on stderr; exit **6** |
| `cuda_sim` only | Predicate self-check; **never** counted as CUDA parity rate |

API: `prismmanifest.cuda.parity_report.run_parity_proof()` →  
`{cuda_available, backend, checked, mismatches, status: PASS|SKIP|FAIL}`.

---

## Recommended proof order

```powershell
python -m pip install -e ".[dev]"
python -m pytest -q
prismmanifest-gate latency --iterations 500
prismmanifest-gate bench --packages 500
prismmanifest-gate bench --require-cuda --packages 50
prismmanifest-gate g4-suite --out reports/g4
prismmanifest-gate compliance --out reports/compliance
```

Optional (environment-bound):

```powershell
powershell -File scripts/build_cpp_gate.ps1
python -m pytest -q tests/test_cpp_gate_enforce.py
# Azure KV: set PRISMMANIFEST_AZURE_KEY_ID then gen-kms-key --mode azure
```

---

## Sign-off rule

- **FAIL** anywhere in security gates (attestation / freshness / replay / planted FA / latency) → do not ship.
- **SKIP** on CUDA, C++ binary, or Azure KV is honest environment absence — document it; do **not** rewrite as PASS.
- `COMPLIANCE_SIGNOFF.md` `Sign-off ready: YES` requires zero **FAIL** and red-team passed.

---

## Related

- [QA_BUGS_AND_MISSING_FEATURES.md](./QA_BUGS_AND_MISSING_FEATURES.md)
- [TEST_RESULTS_2026-08-08.md](./TEST_RESULTS_2026-08-08.md)
- [AZURE_OPS.md](./AZURE_OPS.md)
