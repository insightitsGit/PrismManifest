# Changelog

## Unreleased

## 0.3.4 — 2026-08-09

### Bug fixes / production gaps
- **Tesseract confidence fold**: stop ``min(layout, tesseract)`` on agreeing micros; Tesseract off by default on text packages; corroborate-only when enabled.
- **Escalation decide terminality**: cannot flip approved/rejected items.
- **Soft corpus-slice**: digit soft-match requires **equal** digit strings (blocks `45000` ⊂ `450000`).
- **Replay guard default on** for Group 3 (`replay_guard=False` to disable; optional `PRISMMANIFEST_REPLAY_STORE` file guard).
- **Review UI auth**: mutating routes require token; enforce uses review skew window (not unlimited `None`); non-localhost refuses start without token.
- **SLA zero_pending_suspicious**: only when gate activity counters exist in-process (no cold-CLI false alert).
- **Dual-OCR micro fallback**: unique `(page, micro)` only for **unlabeled** Engine B spans.
- Docs: OCR vendor-collusion threat row honesty; GitHub Actions CI pytest.

## 0.3.3 — 2026-08-09

### Bug fixes
- **Dual-OCR consensus with Tesseract**: Engine B no longer replaces the layout retokenizer with unlabeled Tesseract tokens (which forced `consensus=False` / OCR 0.5 and demoted clean docs to `PASS_WITH_HUMAN`). Tesseract now folds confidence into layout keys; merge also falls back to unique `(page, micro)` matches.

### Docs honesty
- Clarified that span resolve (`spans/resolver.py`) and plausibility (`verification/plausibility.py`) are **Python**; C++ sits at Group 3 FlatBuffer enforce — not at verbatim copy or plausibility arithmetic.

## 0.3.2 — 2026-08-09

### Enterprise production hardening
- **Temporal superseding**: `DocumentVersionTree` + amended 1040-X wins over original for same tax year/line (`anchors/temporal.py`).
- **Brokerage tables**: layout-aware bbox column reconstructor + fused-line defuse (`ingest/brokerage_table.py`); optional `pdfplumber` extra.
- **SRE metrics**: `metrics --sre`, `metrics-server` `/metrics` with verifications_total, escalation_rate_percent, p99_latency_seconds, OCR buckets; optional OTEL extra.
- **KMS rotation**: `rotate-kms-key` with 90-day policy, Azure/AWS/GCP/local adapters, public-key cache invalidation.
- **Escalation queue concurrency**: exclusive file lock + thread RLock on enqueue/decide; `escalation.time_to_decision` p50/p99; day-bucket + reason-fragment counters for PWH trends.

## 0.3.1 — 2026-08-09

### Enterprise hardening
- **Strict anchors** (`PRISMMANIFEST_STRICT_ANCHORS=1` / `strict_anchors=True`): `anchors_verified=False` → `REFUSE` (default remains demote to `PASS_WITH_HUMAN`).
- **Soft corpus-slice telemetry**: resolver logs + metrics when digit-only fallback is used; soft match demotes to `PASS_WITH_HUMAN`; `PRISMMANIFEST_STRICT_SPAN_SLICE=1` refuses soft matches.
- **Per-field anchor-fail metrics**: `anchors_unverified`, `anchors_unverified_field:*`, `anchors_unverified_type:{form}:{line}`.
- **Escalation SLA**: `EscalationQueue.sla_status` / `refresh_metrics`; CLI `prismmanifest-gate escalation-sla` (exit 1 on breach); env `PRISMMANIFEST_ESCALATION_SLA_SECONDS` (default 3600).
- CUDA host/device kernel honors `GateVerifyInput.strict_anchors` for parity.

### Metrics wiring (ops visibility)
- `decide_gate_status` emits `gate.pass` / `gate.pass_with_human` / `gate.refuse` + reason/facet/DAG labels.
- `enforce_group3_boundary` emits `enforce.*` decision counters.
- Queue alerts: age SLA, **high watermark** (`PRISMMANIFEST_ESCALATION_MAX_PENDING`), **zero_pending_suspicious** (PWH without enqueue).
- Review UI reads `EscalationQueue`, shows alerts, emits `review.*` counters; empty-queue copy explains attach requirement.
- Prometheus export sanitizes dotted metric names.

## 0.3.0 — 2026-08-09

### Packaging / OSS
- PyPI-ready metadata (classifiers, URLs, extras `docs`)
- Engineer & AI architect usage guide + PDF documentation pack
- Version aligned across `pyproject.toml` / package `__version__`

### Proven in-tree (pilot)
- In-process C++ FlatBuffer enforce (`prismmanifest_c` + `prismmanifest.cpp_bridge`)
- 500-pack Python × C++ × CUDA decision / signing-hash parity CLI
- Stream-fused CUDA path; Graphs/TMA honestly reported as stretch
- Customer PDF corpus loader + LLM scale harness
- Keyed Gemini ugly-doc FA=0 evidence (ephemeral keys deleted after runs)

## 0.2.3 — 2026-08-09

- CUDA resident/warm verifier; per-request JIT anti-pattern removed
- Pilot pack / perf / arch / customer-llm CLIs
- Tax-year-at-span binding; semantic B3 harness

## 0.2.2 — earlier

- Core gate, attestation, FinancePackBench, G4 suite, gRPC, C++ CLI path (formerly ParamGate)
