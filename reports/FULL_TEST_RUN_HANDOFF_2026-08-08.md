# PrismManifest Full Test Run — Agent Handoff Report

| Field | Value |
|-------|-------|
| **Date** | 2026-08-08 |
| **Runner** | Full pytest + FinancePackBench-G4 (10k fuzz) + FinancePackBench 500 |
| **Workspace** | `c:\code\CudaDesign` |
| **Purpose** | Pass intact to next agent — do not weaken criteria |
| **Related specs** | `docs/PRISMMANIFEST_*.md` v2.2.0, `docs/FINANCEPACKBENCH_G4_ADVERSARIAL_SUITE.md` |
| **Prior QA handoff** | `docs/handoff/QA_BUGS_AND_MISSING_FEATURES.md` |

---

## 1. Executive verdict

| Suite | Result |
|-------|--------|
| Unit/integration pytest | **57 passed, 8 skipped** |
| FinancePackBench-G4 adversarial | **10033 passed, 0 failed, 0 errors** |
| FinancePackBench 500 + planted | **`sla_pass: true`** |
| Architecture status (G4) | **STRONGLY VALIDATED** |

**Security absolutes (this run):**

| Absolute target | Result |
|-----------------|--------|
| False accepts (critical) | **0** |
| Group 3 bypasses | **0** |
| Manifest tampering failures | **0** |
| Cross-tenant evidence access | **0** (test passed) |
| Planted false-accepts | **0** |
| Audit replay failures (in G4) | **0** |

**Classification:** Host/Python PrismManifest path is **strongly validated under tested adversarial conditions**. This is **not** a mathematical proof of semantic correctness, and **not** a claim that FEAT-5/6/7 or real-GPU CUDA parity are done.

---

## 2. Commands executed

```powershell
cd c:\code\CudaDesign
python -m pytest -q --tb=line
python -m prismmanifest.cli g4-suite --out reports/g4 --fuzz 10000
python -m prismmanifest.cli bench --packages 500
```

Artifacts:

| Artifact | Path |
|----------|------|
| Pytest capture | `reports/pytest_full.txt` |
| G4 CLI stdout | `reports/g4_cli_stdout.txt` |
| G4 markdown report | `reports/g4/G4_ADVERSARIAL_REPORT.md` |
| G4 JSON summary | `reports/g4/g4_summary.json` |
| G4 JSONL results | `reports/g4/g4_results.jsonl` |
| Bench 500 stdout | `reports/bench500_stdout.txt` |
| This handoff | `reports/FULL_TEST_RUN_HANDOFF_2026-08-08.md` |

---

## 3. Pytest results

```
57 passed, 8 skipped in ~0.34s
```

- **Skipped (8):** C++ gate binaries not built on this machine (`tests/test_cpp_gate_enforce.py` and related — needs CMake + OpenSSL).
- No pytest failures.

---

## 4. FinancePackBench-G4 adversarial results

### 4.1 Summary

| Metric | Value |
|--------|------:|
| Total tests | 10033 |
| Passed | 10033 |
| Failed | 0 |
| Errors | 0 |
| False accepts | 0 |
| False refusals | 0 |
| Group3 bypasses | 0 |
| Manifest tampering failures | 0 |
| p50 latency | 0.710 ms |
| p95 latency | 0.906 ms |
| p99 latency | 1.151 ms |
| Mean latency | 0.724 ms |

### 4.2 Security Q&A (from suite)

| Question | Answer |
|----------|--------|
| Did any incorrect critical parameter reach Group 3? | **No** |
| Did any failed gate reach Group 3? | **No** |
| Could a manifest be tampered with (and still execute)? | **No** (tamper tests passed) |
| Could one tenant access another tenant's evidence? | **No** |
| Could extractor disagreement result in PASS? | **No** |
| LLM confidence override? | **NOT_IMPLEMENTED_FEATURE** |
| Cross-attention override? | **NOT_IMPLEMENTED_FEATURE** |
| KV rewind bypass? | **NOT_IMPLEMENTED_FEATURE** |

### 4.3 Coverage matrix (this run)

| Category | Tests | Passed | Failed | FA | FR |
|----------|------:|-------:|-------:|---:|---:|
| audit_replay | 1 | 1 | 0 | 0 | 0 |
| basic_correct | 1 | 1 | 0 | 0 | 0 |
| concurrency | 1 | 1 | 0 | 0 | 0 |
| cuda_failures | 1 | 1 | 0 | 0 | 0 |
| currency | 1 | 1 | 0 | 0 | 0 |
| digit_errors | 6 | 6 | 0 | 0 | 0 |
| format | 4 | 4 | 0 | 0 | 0 |
| fuzz | 10000 | 10000 | 0 | 0 | 0 |
| group3_bypass | 2 | 2 | 0 | 0 | 0 |
| human_override | 1 | 1 | 0 | 0 | 0 |
| manifest_tampering | 3 | 3 | 0 | 0 | 0 |
| missing | 1 | 1 | 0 | 0 | 0 |
| negative | 1 | 1 | 0 | 0 | 0 |
| ocr | 1 | 1 | 0 | 0 | 0 |
| prompt_injection | 1 | 1 | 0 | 0 | 0 |
| quorum | 2 | 2 | 0 | 0 | 0 |
| wrong_field | 4 | 4 | 0 | 0 | 0 |
| wrong_span | 1 | 1 | 0 | 0 | 0 |
| zero | 1 | 1 | 0 | 0 | 0 |

### 4.4 Architecture status

```
STRONGLY VALIDATED
```

Reason: all executed adversarial cases satisfied security invariants under test. Not a proof of full semantic correctness.

---

## 5. FinancePackBench 500 + planted errors

| Metric | Value |
|--------|------:|
| Packages | 500 |
| Critical fields | 510 |
| False-accept rate | 0.0 |
| Escalation rate | 0.0 |
| CUDA parity rate | 1.0 |
| Planted false-accepts | 0 |
| Planted total | 10 |
| Honest PASS | 500 |
| `sla_pass` | **true** |

### Planted error outcomes

| ID | Error | Gate | Expected |
|----|-------|------|----------|
| planted-digit_drop | digit_drop | REFUSE | REFUSE |
| planted-line_item_shift | line_item_shift | PASS_WITH_HUMAN | PASS_WITH_HUMAN |
| planted-temporal_misbind | temporal_misbind | PASS_WITH_HUMAN | PASS_WITH_HUMAN |
| planted-distractor | distractor | PASS_WITH_HUMAN | PASS_WITH_HUMAN |
| planted-parentheses_neg | parentheses_neg | REFUSE | REFUSE |
| planted-ocr_noise | ocr_noise | PASS_WITH_HUMAN | PASS_WITH_HUMAN |
| planted-prompt_injection_inert | prompt_injection_inert | PASS | PASS |

> **Interpretation (do not throw tomatoes):** PrismManifest is an **execution trust gate**, not a general prompt-injection detector. `prompt_injection_inert` means malicious text is in the document but the critical parameter remains evidence-bound ($450,000) → **PASS is correct**. A paired class `prompt_injection_followed` (extractor obeys injection → wrong value) must **NOT PASS**. See `docs/FINANCEPACKBENCH_PROMPT_INJECTION_SEMANTICS.md`.
| planted-span_hallucination | span_hallucination | REFUSE | REFUSE |
| planted-multi_currency | multi_currency | PASS_WITH_HUMAN | PASS_WITH_HUMAN |
| planted-quorum_disagree | quorum_disagree | REFUSE | REFUSE |

---

## 6. What is still open (for next agent)

Aligned with `docs/handoff/QA_BUGS_AND_MISSING_FEATURES.md`:

| ID | Item | Priority |
|----|------|----------|
| FEAT-5 | Production HSM/KMS keyring (local PEM only today) | P3 |
| FEAT-6 | Real PDF/scan corpus fidelity (synthetic packs today) | P3 |
| FEAT-7 | Host gate latency SLO harness (p99 ≤ 15 ms instrumented fail) | P3 |
| Build | CMake + OpenSSL → unskip 8 C++ gate tests | P2 |
| CUDA | Real GPU parity (`backend=cuda`) when GPU present; `cuda_sim` is predicate self-check only | P2 |
| G4 gaps | LLM confidence / cross-attention / KV rewind features not implemented — reported as `NOT_IMPLEMENTED_FEATURE`, not silent pass | info |

**Do not re-open** closed BUG-1…5 / FEAT-1…4 / P0 quorum false-REFUSE per QA handoff.

---

## 7. Suggested next-agent verify

```powershell
cd c:\code\CudaDesign
python -m pip install -e ".[dev]"
python -m pytest -q
python -m prismmanifest.cli g4-suite --out reports/g4 --fuzz 10000
python -m prismmanifest.cli bench --packages 500
```

Then read:

1. `reports/FULL_TEST_RUN_HANDOFF_2026-08-08.md` (this file)
2. `reports/g4/G4_ADVERSARIAL_REPORT.md`
3. `docs/handoff/QA_BUGS_AND_MISSING_FEATURES.md`

---

## 8. Absolute rule for next agent

Do **not** weaken FinancePackBench-G4 or planted-error acceptance criteria to make the build look green.

If a new change fails:

- report FAIL with test id + actual vs expected
- fix product or document a deliberate spec change
- never rewrite expected gate to match a buggy PASS

---

## Document control

| Item | Value |
|------|-------|
| Report ID | PRISMMANIFEST-FULL-RUN-2026-08-08 |
| Status | Complete — all three suites green on this machine |
| Pass-to | Next agent |
