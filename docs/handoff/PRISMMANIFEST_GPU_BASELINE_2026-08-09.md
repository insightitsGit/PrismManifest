# PRISMMANIFEST-GPU-BASELINE-2026-08-09

| Field | Value |
|-------|-------|
| **Baseline ID** | `PRISMMANIFEST-GPU-BASELINE-2026-08-09` |
| **Frozen artifact** | [`reports/baselines/PRISMMANIFEST-GPU-BASELINE-2026-08-09.json`](../../reports/baselines/PRISMMANIFEST-GPU-BASELINE-2026-08-09.json) |
| **Pytest** | **90 passed / 0 skipped / 0 failed** — **do not optimize against this until re-baselined** |
| **Audience** | Next agent / systems research |

---

## What is proven (keep as list)

### 1. Complete C++ binary & cryptographic integration (0 skips)

**What it proves:** Native C++ binaries (`prismmanifest_gate_enforce`, `prismmanifest_canonicalize`) built via CMake + OpenSSL run in harmony with Python.

**Security & attestation:** FlatBuffer binary payloads, 64-bit micro-unit canonicalization, and Ed25519 signatures are verified on the C++ path; pytest C++ suite is green with **0 skips**.

### 2. Empirical host ↔ GPU parity (3/3 scenarios matched)

**What it proves:** Numba CUDA device verification matches the host predicate engine on gate decisions (**PASS / PASS_WITH_HUMAN / REFUSE**) with **0 mismatches** across the parity cases (`run_parity_proof` → **PASS**, backend=`cuda`).

**Note (precise):** Measured as `verify_gate_host` ↔ `verify_gate_device(cuda)`. C++ FlatBuffer enforce is separately proven in pytest; full “bit-identical ParameterManifest across Python/C++/CUDA” is the next tightening of this claim, not a reason to weaken the decision-parity result.

### 3. Empirical latency proofs (deployment context — not yet pure algorithm time)

Frozen single-request microbench (see JSON; illustrative earlier table in parentheses):

| Version | Backend | p50 | p99 | Role |
|---------|---------|-----|-----|------|
| V1 | Python / CPU host gate | ~0.08–0.09 ms | ~0.10–0.12 ms | In-process reference |
| V2 | C++ enforce binary | ~10.7–11.6 ms | ~14.7–15.2 ms | Service / process boundary |
| V3 | CUDA (Numba) | ~87–115 ms | ~227–264 ms | Device path (cold-ish microbench) |

**How to read this (important):**
- C++ ~15 ms p99 is still negligible vs LLM token generation (1–3 s), **but** current harness likely includes **process spawn / argv / file I/O**, not only OpenSSL + predicates.
- CUDA ~10× slower than C++ on **single tiny requests** is expected under launch/upload/teardown; it does **not** disprove GPU-resident batch architecture.
- Architectural stance confirmed by data so far: **C++ for real-time single tool calls**; **CUDA reserved for massive / GPU-resident pipelines** until warm+batch numbers say otherwise.

### 4. Supporting proofs already in hand

- Synthetic FinancePackBench / G4 planted **critical FA = 0**
- Semantic binding B3 **FA = 0** (wrong field → non-PASS)
- Minimal Gemini LLM E2E **critical FA = 0** (3 cases; key deleted)
- Compliance / review UI / pilot ops hooks present

---

## Research question (do not fake a CUDA win)

> At what workload size and residency model does GPU-resident verification become advantageous?

We do **not** need: “CUDA beats CPU for one tiny request.”  
We **do** need: “Verification can operate efficiently inside a GPU-resident AI execution pipeline at enterprise throughput.”

```
                    PrismManifest
                        │
        ┌───────────────┼────────────────┐
        │               │                │
      Python            C++             CUDA
        │               │                │
        └───────────────┼────────────────┘
                        │
                 SAME DECISION
                        │
              ┌─────────┴─────────┐
              │                   │
           SECURITY           EXECUTION
           INVARIANT            GATE
```

Agreement across implementations is the achievement. CUDA latency is an **optimization** problem, not an architecture failure.

---

## Next priority ranking (ordered)

| # | Item | Status |
|---|------|--------|
| 1 | Profile CUDA latency (stage table) | **DONE** → [`reports/perf/PERF_CAMPAIGN.md`](../../reports/perf/PERF_CAMPAIGN.md) |
| 2 | Profile C++ latency (spawn vs in-process) | **DONE** (same report) |
| 3 | Persistent GPU residency (warm) | **DONE** (`ResidentCudaVerifier`) |
| 4 | Batch 1→1024 throughput | **DONE** |
| 5 | LLM → PrismManifest CUDA vs CPU E2E | **DONE** → `reports/pilot_pack/arch_e2e/` |
| 6 | Ugly-doc + real-LLM critical FA | **DONE** → FA=0 on 8 packs; key deleted (~$0.0007) |
| 7 | Package the pilot | **DONE** → `reports/pilot_pack/PILOT_PACK.md` |

### Post-baseline improvement (do not erase the frozen ~115 ms story)

Root cause of baseline CUDA ~115 ms: **`@cuda.jit` was redefined inside every `verify_gate_device` call**.

After fix (module-level kernel + resident buffers), measured:

| Path | p50 |
|------|-----|
| Cold `verify_gate_device` | **~1.27 ms** |
| Warm resident total | **~1.22 ms** |
| Kernel (CUDA event) | **~0.29 ms** |
| C++ spawn+enforce | **~11.8 ms** (of which binary spawn alone ~8.7 ms) |
| Python in-process enforce | **~0.08 ms** |

At **batch=1024**, CUDA resident ≈ **718k fields/s** vs CPU host ≈ **96k fields/s** — GPU becomes advantageous for large SoA batches.

---

## Environment (frozen with baseline JSON)

Re-read exact fields from the JSON. Typical host for this freeze:
- GPU: NVIDIA GeForce RTX 5070 Laptop (via `nvidia-smi`)
- Numba + CUDA 12 pip NVVM/cudart shim (`.cuda_home_shim`)
- C++: `cpp/gate/build/Release/prismmanifest_gate_enforce.exe`

---

## Rules for next agent

1. Treat **90/0/0** + this baseline ID as frozen; re-baseline before claiming new perf wins.
2. Do **not** weaken G4 / FA acceptance criteria to make CUDA look faster.
3. Prefer measuring **warm + batch** before changing marketing copy about CUDA speed.
4. Keep cloud cost ≈ $0 unless user approves a short-lived Gemini key for step 6.
