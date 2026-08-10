# PrismManifest Test Results — Agent Handoff (superseded)

> **Superseded:** use [TEST_RESULTS_2026-08-09.md](./TEST_RESULTS_2026-08-09.md)  
> Current baseline: **90 passed, 0 skipped**, CUDA **PASS**.

| Field | Value |
|-------|-------|
| **When** | 2026-08-08 (local run) |
| **Command** | `python -m pytest -v --tb=no` |
| **Platform** | win32, Python 3.12.10, pytest 9.1.1 |
| **Root** | `C:\code\CudaDesign` |
| **Result** | **64 passed, 8 skipped, 0 failed** in ~0.76s |
| **Exit code** | 0 |

**For the next agent:** Treat this as the baseline. Re-run `python -m pytest -q` before changing gate/quorum/ingest/attestation code. Skips are expected until C++ binaries are built.

---

## Summary by suite

| Suite / file | Focus | Passed | Skipped | Failed |
|--------------|--------|--------|---------|--------|
| `test_canonicalize.py` | Numerical canonicalization + BLAKE3 fingerprints | 10 | 0 | 0 |
| `test_schema_attestation.py` | Ed25519 sign/verify, FlatBuffer/JSON roundtrip | 8 | 0 | 0 |
| `test_gate.py` | Group 3 Python boundary decisions | 8 | 0 | 0 |
| `test_quorum.py` | PASS / PASS_WITH_HUMAN / REFUSE thresholds | 6 | 0 | 0 |
| `test_phase1_ingest_anchors.py` | Dual-OCR + form anchors | 3 | 0 | 0 |
| `test_phase2_spans.py` | Span pointers, resolver, grammar mask, pipeline | 5 | 0 | 0 |
| `test_phase3_cuda_parity.py` | Host gate predicates + cuda_sim self-check | 2 | 0 | 0 |
| `test_phase4_audit_bench.py` | Audit replay, escalation, FinancePackBench planted | 3 | 0 | 0 |
| `test_dual_ocr_money_spans.py` | No junk FORM/TAX_YEAR/LINE money spans | 2 | 0 | 0 |
| `test_bug_digit_drop_dual_ocr.py` | Digit-drop attack + independent dual engines | 3 | 0 | 0 |
| `test_feat_escalation_router_freshness.py` | Auto-escalation, intent router, freshness/replay | 5 | 0 | 0 |
| `test_feat_production_hardening.py` | HSM/KMS, kind schemas, latency, PDF corpus | 7 | 0 | 0 |
| `test_cpp_gate_enforce.py` | C++ FlatBuffer gate + C++/Python canonicalize parity | 1 | **8** | 0 |
| `g4_adversarial/test_g4_suite.py` | G4 suite smoke (related + runs) | 1 | 0 | 0 |
| **Total** | | **64** | **8** | **0** |

---

## What each area covered (detail)

### Canonicalization (`test_canonicalize.py`) — 10 PASS
- Currency / thousands separators: `$450,000.00`, `€1,234.56`, spaced `$ 1,000`
- Parentheses negatives `(10,500.00)` → negative
- Trailing minus `100.50-` → negative
- Micro-units: `$450,000.00` → `450000 * 1_000_000`
- Stable BLAKE3 digit fingerprint across equivalent forms
- `format_fixed` for negatives
- Invalid input raises `ValueError`

### Schema & attestation (`test_schema_attestation.py`) — 8 PASS
- Sign + verify Ed25519
- Tampered field fails verify
- Wrong key fails
- FlatBuffer encode/decode roundtrip (fields, provenance, quorum, attestation)
- JSON roundtrip
- Signing payload excludes signature bytes
- Missing signature rejected
- KeyRing save/load

### Group 3 gate — Python (`test_gate.py`) — 8 PASS
- Accepts `PASS` (object + FlatBuffer bytes)
- Rejects `REFUSE`
- `PASS_WITH_HUMAN` → pending without clearance; accept with `allow_pass_with_human` + approval path as implemented
- Rejects unsigned, `dag_id` mismatch, `dag_compatibility_hash` mismatch
- `@parameter_gated` DX wrapper refuses `REFUSE`

### Quorum thresholds (`test_quorum.py`) — 6 PASS
- Exact agreement → `PASS`
- Immaterial disagreement ($500) → `PASS_WITH_HUMAN`
- Material disagreement ($2000) → `REFUSE`
- No span grounding → `REFUSE`
- OCR &lt; 0.98 → `PASS_WITH_HUMAN`
- Missing anchors → `PASS_WITH_HUMAN`

### Phase 1 ingest / anchors — 3 PASS
- Dual-OCR consensus + confidence floor on AGI
- OCR noise breaks consensus / drops confidence
- Anchor parser assigns `Line_11_AGI`

### Phase 2 spans — 5 PASS
- Span pointer schema forbids generative `value`/`amount` fields
- Resolver grounds AGI from evidence
- Hallucinated `span_id` raises `SpanResolveError`
- Grammar mask allows only valid IDs
- Pipeline honest extract → `PASS` + signature

### Phase 3 CUDA — 2 PASS
- Host gate cases: PASS / PASS_WITH_HUMAN / REFUSE
- `cuda_sim` parity with host (self-check; not real GPU parity)

### Phase 4 audit / bench — 3 PASS
- Audit store + bit-identical replay highlights
- Escalation queue enqueue / approve
- FinancePackBench planted suite: **0 false accepts** (11 planted classes including inert + followed prompt-injection)

### Bug regressions — 5 PASS
- Digit-drop is real digit drop (not wrong-line)
- Planted suite still zero false accepts after digit-drop fix
- Engines agree on clean text, disagree under noise
- No junk money spans (`FORM`/`TAX_YEAR`/`LINE`)

### Feature regressions — 12 PASS
- Auto-enqueue `PASS_WITH_HUMAN`
- Intent router callable API
- Stale attestation rejected; replay rejected; fresh accept
- Software HSM sign/verify/rotate
- KMS envelope local roundtrip
- Azure mode requires key ID / SDK (fail-closed)
- Kind schemas bind brokerage `USD_TRADE_PROCEEDS` + underwriting `GROSS_REVENUE`
- Bench kind counts + latency harness runs
- PDF corpus materialize + `ingest_pdf` roundtrip
- Pipeline signs with HSM backend

### G4 adversarial — 1 PASS
- Suite is related/wired and runs (smoke)

---

## Skipped (8) — C++ binaries not built

| Test | Reason |
|------|--------|
| `test_cpp_rejects_unsigned_refuse_accepts_pass` | `prismmanifest_gate_enforce` not built |
| `test_cpp_canonicalize_matches_python[...]` × 7 | `prismmanifest_canonicalize` not built |

**Unskip:**

```powershell
powershell -File scripts/build_cpp_gate.ps1
# needs CMake + OpenSSL on PATH (or Azure DevOps job in azure-pipelines.yml)
python -m pytest -q tests/test_cpp_gate_enforce.py
```

---

## Not covered by this pytest run

- Live **Azure Key Vault** wrap/unwrap (needs vault + Managed Identity / `az login`)
- Real **Numba CUDA GPU** parity (`backend="cuda"`)
- Full FinancePackBench **500-pack SLA** CLI (`prismmanifest-gate bench --packages 500`) — covered partially via smaller planted/kind tests
- Full G4 adversarial suite report generation (`prismmanifest-gate g4-suite`)

---

## Re-run commands for next agent

```powershell
cd C:\code\CudaDesign
python -m pip install -e ".[dev]"
python -m pytest -q
python -m pytest -v --tb=short   # detailed
```

Optional production checks:

```powershell
prismmanifest-gate latency --iterations 500
prismmanifest-gate bench --packages 500
```

---

## Related handoffs

- [QA_BUGS_AND_MISSING_FEATURES.md](./QA_BUGS_AND_MISSING_FEATURES.md) — open/closed defects
- [AZURE_OPS.md](./AZURE_OPS.md) — Azure Key Vault + CMake/OpenSSL
- [../FINANCEPACKBENCH_PROMPT_INJECTION_SEMANTICS.md](../FINANCEPACKBENCH_PROMPT_INJECTION_SEMANTICS.md) — why inert injection can still `PASS`
