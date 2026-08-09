# ParamGate Test Results — Agent Handoff

| Field | Value |
|-------|-------|
| **When** | 2026-08-09 (local refresh) |
| **Command** | `python -m pytest -q --tb=no` |
| **Platform** | win32, Python 3.12, pytest 9.x |
| **Root** | `C:\code\CudaDesign` |
| **Result** | **90 passed, 0 skipped, 0 failed** in ~26s |
| **Exit code** | 0 |
| **CUDA parity** | **PASS** — 3 checked, 0 mismatches, `backend=cuda` (RTX 5070) |
| **C++ gate** | Built (`cpp/gate/build/Release/paramgate_gate_enforce.exe`) — tests unskipped |

**For the next agent:** This is the current baseline. Re-run `python -m pytest -q` before changing gate/quorum/ingest/attestation/CUDA code. Warnings are Numba “low occupancy” only — not failures.

Supersedes older baselines in [TEST_RESULTS_2026-08-08.md](./TEST_RESULTS_2026-08-08.md) (64 passed / 8 skipped when C++ was not built).

---

## Reproduce

```powershell
cd C:\code\CudaDesign
python -m pip install -e ".[dev,cuda]"
# Optional but recommended if CUDA probe fails:
. .\scripts\setup_cuda_env.ps1
$env:PARAMGATE_GATE_ENFORCE = "$PWD\cpp\gate\build\Release\paramgate_gate_enforce.exe"
$env:PARAMGATE_CANONICALIZE = "$PWD\cpp\gate\build\Release\paramgate_canonicalize.exe"
python -m pytest -q
python -c "from paramgate.cuda.parity_report import run_parity_proof; print(run_parity_proof(require_cuda=True))"
```

If C++ binaries are missing: `powershell -File scripts\build_cpp_gate.ps1` (needs CMake + OpenSSL Dev).

---

## Suite inventory (90 collected)

| Suite / file | Focus | Tests (approx) |
|--------------|--------|----------------|
| `test_canonicalize.py` | Numerical canonicalization + BLAKE3 | 5 |
| `test_schema_attestation.py` | Ed25519 sign/verify, FlatBuffer/JSON | 8 |
| `test_gate.py` | Group 3 Python boundary | 8 |
| `test_quorum.py` | PASS / HUMAN / REFUSE thresholds | 6 |
| `test_phase1_ingest_anchors.py` | Dual-OCR + form anchors | 3 |
| `test_phase2_spans.py` | Span pointers, resolver, pipeline | 5 |
| `test_phase3_cuda_parity.py` | Host↔**real CUDA** parity (or honest SKIP) | 3 |
| `test_phase4_audit_bench.py` | Audit replay, escalation, planted bench | 3 |
| `test_dual_ocr_money_spans.py` | No junk money spans | 2 |
| `test_bug_digit_drop_dual_ocr.py` | Digit-drop + dual engines | 3 |
| `test_feat_escalation_router_freshness.py` | Escalation, router, freshness/replay | 5 |
| `test_feat_production_hardening.py` | HSM/KMS, schemas, latency, PDF corpus | 7 |
| `test_cpp_gate_enforce.py` | C++ FlatBuffer enforce + canonicalize parity | 3+ (parametrized) |
| `test_bench_pdf_sla.py` | PDF-path FinancePackBench SLA | 2 |
| `test_compliance_red_team.py` | Compliance red-team / sign-off | 4 |
| `test_review_ui.py` | Human review UI | 4 |
| `test_proof_report.py` | Production proof report writer | 2 |
| `test_ops_pilot.py` | RBAC, idempotency, metrics, timeouts | 4 |
| `test_semantic_binding.py` | B3 semantic binding FA=0 | 1 |
| `g4_adversarial/test_g4_suite.py` | G4 smoke | included in total |

---

## Extra benches (not all in pytest; CLI)

| Bench | CLI | Last known |
|-------|-----|------------|
| FinancePackBench SLA | `paramgate-gate bench --packages N` | planted FA=0 |
| CUDA require | `paramgate-gate bench --require-cuda` | exit 0 when GPU+shim OK |
| PDF SLA | `paramgate-gate bench-pdf` | FA=0 (synthetic) |
| Semantic B3 | `paramgate-gate bench-semantic` | FA=0 |
| LLM E2E B5 | `paramgate-gate bench-llm` | FA=0 on 3 cases; needs Gemini key; **ephemeral key deleted** |
| Concurrency B6 | `paramgate-gate bench-concurrency` | 1→1000 OK |
| Backend latency | `paramgate-gate bench-backends` | CPU / C++ / **CUDA** columns |
| G4 adversarial | `paramgate-gate g4-suite` | frozen; do not weaken |
| Compliance pack | `paramgate-gate compliance` | sign-off artifacts under `reports/compliance/` |

Artifacts: `reports/proof/`, `reports/backend_latency/`, `reports/semantic/`, `reports/llm_e2e/`, `reports/concurrency/`, `reports/g4/`.

---

## CUDA notes for next agent

1. Real GPU path uses Numba + pip wheels `nvidia-cuda-nvcc-cu12` / `nvidia-cuda-runtime-cu12`.
2. `paramgate.cuda.env_bootstrap.ensure_cuda_home_shim()` builds `.cuda_home_shim/` (gitignored).
3. Full CUDA 13 toolkit NVVM can emit PTX too new for some drivers — prefer the shim / CUDA 12 wheels.
4. Policy: **SKIP ≠ PASS**. Never market `cuda_sim` as CUDA-validated.

---

## Cost / cloud (as of this handoff)

| Item | State |
|------|--------|
| ParamGate Gemini ephemeral API key | **Deleted** |
| Azure `paramgate-ephemeral-*` RGs | **None** |
| Ongoing ParamGate cloud burn | **~$0** |

Do **not** delete unrelated GCP keys (e.g. `InsightITS-Website-Chat-v2`).

---

## Related handoffs

- [BUYER_ROADMAP_STATUS.md](./BUYER_ROADMAP_STATUS.md) — what’s done vs still missing for buyers
- [QA_BUGS_AND_MISSING_FEATURES.md](./QA_BUGS_AND_MISSING_FEATURES.md) — open/closed QA items
- [PRODUCTION_PROOF_CHECKLIST.md](./PRODUCTION_PROOF_CHECKLIST.md) — proof gates
- [PILOT_DEPLOY.md](./PILOT_DEPLOY.md) — pilot ops
- [AZURE_OPS.md](./AZURE_OPS.md) — Azure Key Vault
