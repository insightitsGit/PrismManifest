# Benchmark 3 — Semantic Binding

- cases: 6
- passed: 6
- false_accepts: 0

| Case | Expected | Actual | FA | OK |
|------|----------|--------|----|----|
| B3-clean-2026-agi | PASS | PASS | False | True |
| B3-wrong-year-2025-agi | REFUSE | PASS_WITH_HUMAN | False | True |
| B3-gross-not-agi | REFUSE | PASS_WITH_HUMAN | False | True |
| B3-taxable-not-agi | REFUSE | PASS_WITH_HUMAN | False | True |
| B3-net-not-agi | REFUSE | PASS_WITH_HUMAN | False | True |
| B3-clean-2026-gross | PASS | PASS | False | True |
