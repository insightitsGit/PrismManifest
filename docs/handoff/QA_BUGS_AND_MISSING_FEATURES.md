# ParamGate QA Handoff — Bugs & Missing Features

| Field | Value |
|-------|-------|
| **Audience** | Next agent / engineer picking up ParamGate |
| **Authority** | `docs/PARAMGATE_SYSTEM_DESIGN.md`, `docs/PARAMGATE_IMPLEMENTATION_PLAN.md` (v2.2.0) |
| **Baseline** | **63 tests pass** (+ 8 skipped C++ binaries when not built) |
| **Updated** | 2026-08-08 — production hardening FEAT-5…7 implemented in-tree |

---

## Closed in this pass (do not re-open)

| ID | Issue | Status |
|----|--------|--------|
| ~~FEAT-5~~ | Production HSM/KMS keyring | **Done** — `paramgate/keys/` (`LocalPemBackend`, `SoftwareHsmBackend`, `KmsEnvelopeBackend` + `KeyRegistry`). CLI: `gen-hsm-key`, `gen-kms-key`. AWS mode needs `pip install -e ".[kms]"` + credentials. |
| ~~FEAT-6~~ | Kind-specific corpus fidelity | **Done** — `paramgate/bench/field_schemas.py` (tax / brokerage / underwriting critical fields); PDF materializer `bench/pdf_corpus.py` + CLI `materialize-pdf-corpus`. |
| ~~FEAT-7~~ | Host gate latency SLO | **Done** — `paramgate/bench/latency.py` (p50/p99, SLO ≤ 15 ms); wired into `run_financepackbench` + CLI `latency` / `bench`. |
| ~~BUG-1…5 / FEAT-1…4~~ | Prior QA items | Still closed (see history below) |

---

## Still environment-bound (not faked)

These need **your machine / cloud**, not more Python stubs:

1. **Build C++ gate** — CMake not on PATH in last QA env. Run `scripts/build_cpp_gate.ps1` after installing CMake + OpenSSL, then `pytest tests/test_cpp_gate_enforce.py` (unskips 8 tests).
2. **Azure Key Vault** (preferred) — See [AZURE_OPS.md](./AZURE_OPS.md). `pip install -e ".[kms-azure]"`, set `PARAMGATE_AZURE_KEY_ID`, `gen-kms-key --mode azure`. AWS remains optional via `[kms-aws]`.
3. **CMake + OpenSSL on Azure** — Install on the build VM/agent (not in Key Vault). Use `azure-pipelines.yml` or `scripts/build_cpp_gate.ps1`.
4. **Real customer PDFs / scans** — Synthetic PDF corpus exercises `ingest_pdf`; production still needs your document store + red-team on live packs.
5. **Human review product UI** — Escalation queue + approval tokens exist; wire to your ops UI / ticketing.

---

## Verify

```powershell
python -m pip install -e ".[dev]"
python -m pytest -q
paramgate-gate latency --iterations 500
paramgate-gate bench --packages 500
paramgate-gate gen-hsm-key --out .hsm --key-id prod-ed25519
paramgate-gate materialize-pdf-corpus --out .corpus/pdf --packages 50
```

C++ (when toolchain available):

```powershell
powershell -File scripts/build_cpp_gate.ps1
python -m pytest -q tests/test_cpp_gate_enforce.py
```

---

## Prior closed items (history)

| ID | Status |
|----|--------|
| P0 cross-field quorum | Fixed |
| BUG-1 junk money spans | Fixed |
| BUG-2 C++ Decimal canonicalize | Fixed (needs binary build to unskip) |
| BUG-3 CUDA sim tautology | Fixed (sim = self-check only) |
| BUG-4 digit_drop | Fixed |
| BUG-5 Engine B clone | Fixed |
| FEAT-1 C++ FlatBuffer gate | Implemented (needs build) |
| FEAT-2 auto-escalation | Fixed |
| FEAT-3 Intent Router | Fixed |
| FEAT-4 freshness / replay | Fixed |

---

## Key paths (new)

| Area | Path |
|------|------|
| Key backends | `paramgate/keys/` |
| Field schemas | `paramgate/bench/field_schemas.py` |
| PDF corpus | `paramgate/bench/pdf_corpus.py` |
| Latency SLO | `paramgate/bench/latency.py` |
| C++ build script | `scripts/build_cpp_gate.ps1` |
| Hardening tests | `tests/test_feat_production_hardening.py` |

---

## Document control

| Item | Value |
|------|-------|
| Handoff ID | PARAMGATE-QA-HANDOFF-2026-08-08 |
| Role | Agent-to-agent bug & missing-feature handoff |
