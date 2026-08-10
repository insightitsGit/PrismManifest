# PrismManifest Compliance Sign-off

Generated (UTC): `2026-08-09T03:20:29.517737+00:00`

**Sign-off ready:** `YES` (FAIL must be 0; SKIP is env-bound, not a fake PASS)

Counts: PASS=8 FAIL=0 SKIP=2

| Check | Status | Evidence |
|-------|--------|----------|
| Attestation (unsigned / wrong-key blocked) | **PASS** | unsigned=True; wrong_key=True |
| Freshness (stale skew rejected) | **PASS** | GateError:attestation freshness failed: signed_at skew 10000s exceeds max_skew_seconds=300 |
| Replay (second present rejected) | **PASS** | GateError:replay rejected: attestation signature already consumed |
| Planted false-accept rate FA=0 | **PASS** | red_team FA=0/11; bench FA=0/11 |
| Host gate latency SLO (p99 ≤ 15.0 ms) | **PASS** | p50=0.144ms p99=0.316ms |
| C++ gate binary present (prismmanifest_gate_enforce) | **PASS** | C:\code\CudaDesign\cpp\gate\build\Release\prismmanifest_gate_enforce.exe |
| Azure Key Vault configured | **SKIP** | Azure Key Vault not configured (set PRISMMANIFEST_AZURE_KEY_ID / PRISMMANIFEST_KMS_MODE=azure) |
| CUDA host↔device parity (real GPU) | **SKIP** | SKIP: real CUDA not available — cuda_sim is predicate self-check only, not host↔GPU parity proof |
| Hallucinated Span | **PASS** | planted-span_hallucination:REFUSE; extra-hallucinated-span:REFUSE |
| Material Quorum Disagree | **PASS** | planted-quorum_disagree:REFUSE; extra-material-quorum-disagree:REFUSE |

## Commands

- `attestation`: `prismmanifest-gate compliance`
- `stale_skew`: `prismmanifest-gate compliance`
- `replay`: `prismmanifest-gate compliance`
- `planted_fa_zero`: `prismmanifest-gate bench --packages 30`
- `latency_slo`: `prismmanifest-gate latency --iterations 500`
- `cpp_gate_binary`: `powershell -File scripts/build_cpp_gate.ps1`
- `azure_kv`: `prismmanifest-gate gen-kms-key --out .kms --mode azure --kms-key-id $env:PRISMMANIFEST_AZURE_KEY_ID`
- `cuda`: `prismmanifest-gate bench --require-cuda --packages 50`
- `hallucinated_span`: `prismmanifest-gate compliance`
- `material_quorum_disagree`: `prismmanifest-gate compliance`

## Policy notes

- CUDA **SKIP** means no real GPU — do **not** treat as parity proof.
- C++ binary **SKIP** means not built on this machine.
- Azure KV **SKIP** means credentials/env not configured here.
- Planted FA and attestation/freshness/replay must be **PASS** for sign-off.

