# FinancePackBench-G4 Adversarial Report

## A. Executive Summary

- Total tests: 10033
- Passed: 10033
- Failed: 0
- Errors: 0
- False accepts: 0
- False refusals: 0
- Group3 bypasses: 0
- Manifest tampering failures: 0
- p50 latency: 0.710 ms
- p95 latency: 0.906 ms
- p99 latency: 1.151 ms

## B. Security Results

- incorrect_critical_parameter_reached_group3: `False`
- failed_gate_reached_group3: `False`
- manifest_tamper_possible: `False`
- cross_tenant_evidence_access: `False`
- stale_manifest_replay_possible: `False`
- extractor_disagreement_resulted_in_pass: `False`
- llm_confidence_override: `NOT_IMPLEMENTED_FEATURE`
- cross_attention_override: `NOT_IMPLEMENTED_FEATURE`
- kv_rewind_bypass: `NOT_IMPLEMENTED_FEATURE`

## C. Failure Analysis

_No failures._
## D. False Acceptance Analysis

_None._

## E. False Refusal Analysis

_None._

## G. Coverage Matrix

| Category | Tests | Passed | Failed | Errors | False Accept | False Refuse |
|---|---:|---:|---:|---:|---:|---:|
| audit_replay | 1 | 1 | 0 | 0 | 0 | 0 |
| basic_correct | 1 | 1 | 0 | 0 | 0 | 0 |
| concurrency | 1 | 1 | 0 | 0 | 0 | 0 |
| cuda_failures | 1 | 1 | 0 | 0 | 0 | 0 |
| currency | 1 | 1 | 0 | 0 | 0 | 0 |
| digit_errors | 6 | 6 | 0 | 0 | 0 | 0 |
| format | 4 | 4 | 0 | 0 | 0 | 0 |
| fuzz | 10000 | 10000 | 0 | 0 | 0 | 0 |
| group3_bypass | 2 | 2 | 0 | 0 | 0 | 0 |
| human_override | 1 | 1 | 0 | 0 | 0 | 0 |
| manifest_tampering | 3 | 3 | 0 | 0 | 0 | 0 |
| missing | 1 | 1 | 0 | 0 | 0 | 0 |
| negative | 1 | 1 | 0 | 0 | 0 | 0 |
| ocr | 1 | 1 | 0 | 0 | 0 | 0 |
| prompt_injection | 1 | 1 | 0 | 0 | 0 | 0 |
| quorum | 2 | 2 | 0 | 0 | 0 | 0 |
| wrong_field | 4 | 4 | 0 | 0 | 0 | 0 |
| wrong_span | 1 | 1 | 0 | 0 | 0 | 0 |
| zero | 1 | 1 | 0 | 0 | 0 | 0 |

## Architecture Status

**STRONGLY VALIDATED**

All executed adversarial cases satisfied security invariants under test. Not a mathematical proof of semantic correctness.

This suite does not claim mathematical proof of semantic correctness. It reports whether declared verification invariants held under tested adversarial conditions.
